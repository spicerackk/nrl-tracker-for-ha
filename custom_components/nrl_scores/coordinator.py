"""Fetches one team's games from nrl.com and turns them into the sensor's data."""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urljoin, urlsplit

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    COMPETITION_ID,
    COMPETITIONS,
    CONF_TEAM,
    CONF_TEAM_ID,
    DOMAIN,
    MATCH_MODE_LIVE,
    MATCH_MODE_POST,
    MATCH_MODE_PRE,
    NRL_BASE_URL,
)

_LOGGER = logging.getLogger(__name__)

TIMEOUT = 20  # seconds, for everything one update asks for

# nrl.com isn't an official service, so ask often only while there's something to see
LIVE = timedelta(seconds=30)
SOON = timedelta(minutes=1)
QUIET = timedelta(minutes=30)
KICK_OFF_LEAD = timedelta(minutes=15)
KICK_OFF_LATE = timedelta(hours=3)

LADDER_AGE = timedelta(minutes=30)
RESULT_STAYS = timedelta(hours=24)  # after kick-off
SEASON_OVER = timedelta(days=7)

type NRLConfigEntry = ConfigEntry[NRLDataUpdateCoordinator]


def kick_off(match: dict[str, Any]) -> datetime | None:
    """Return when a match starts."""
    return dt_util.parse_datetime(str((match.get("clock") or {}).get("kickOffTimeLong") or ""))


def choose_match(matches: list[dict[str, Any]], now: datetime) -> dict[str, Any] | None:
    """Pick the live match, then a fresh result, then the next match, then the last one."""
    live = next((m for m in matches if m.get("matchMode") == MATCH_MODE_LIVE), None)
    if live:
        return live
    upcoming = next((m for m in matches if m.get("matchMode") == MATCH_MODE_PRE), None)
    last = next((m for m in reversed(matches) if m.get("matchMode") == MATCH_MODE_POST), None)
    if last and upcoming:
        played, starts = kick_off(last), kick_off(upcoming)
        fresh = played is not None and now - played < RESULT_STAYS
        close = starts is not None and starts - now < KICK_OFF_LEAD
        return last if fresh and not close else upcoming
    return upcoming or last


def choose_interval(matches: list[dict[str, Any]], now: datetime) -> timedelta:
    """Work out how long to wait before asking nrl.com again."""
    wait = QUIET
    for match in matches:
        if match.get("matchMode") == MATCH_MODE_LIVE:
            return LIVE
        starts = kick_off(match)
        if match.get("matchMode") != MATCH_MODE_PRE or starts is None:
            continue
        until = starts - now
        if -KICK_OFF_LATE < until <= KICK_OFF_LEAD:
            wait = min(wait, SOON)
        elif until > KICK_OFF_LEAD:
            wait = min(wait, max(SOON, until - KICK_OFF_LEAD))
    return wait


class NRLDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Keeps one team's match, round and ladder up to date."""

    config_entry: NRLConfigEntry

    def __init__(self, hass: HomeAssistant, entry: NRLConfigEntry) -> None:
        """Initialise."""
        self.team_name: str = entry.data[CONF_TEAM]
        self.team_id = int(entry.data[CONF_TEAM_ID])
        self.competition = int(entry.data.get("comp_id", COMPETITION_ID))
        self._ladder: list[dict[str, Any]] = []
        self._ladder_for: tuple[int, bool] | None = None  # season, and whether the match was over
        self._ladder_at: datetime | None = None
        self._detail: dict[str, Any] = {}
        self._detail_for: str | None = None
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{self.team_name}",
            update_interval=QUIET,
        )

    @property
    def competition_name(self) -> str:
        """Return a short name for the competition."""
        if self.competition == COMPETITION_ID:
            return "NRL"
        return COMPETITIONS.get(str(self.competition), "NRL")

    async def _get(self, path: str) -> dict[str, Any] | None:
        """Fetch one of nrl.com's data pages. A season that isn't out yet is a 404."""
        session = async_get_clientsession(self.hass)
        async with session.get(NRL_BASE_URL + path) as response:
            if response.status == 404:
                return None
            response.raise_for_status()
            data = await response.json(content_type=None)
            if not isinstance(data, dict):
                raise ValueError("nrl.com sent something unexpected")
            return data

    async def _draw(self, season: int, extra: str = "") -> list[dict[str, Any]]:
        """Fetch fixtures for a season."""
        data = await self._get(
            f"/draw/data?competition={self.competition}&season={season}{extra}"
        )
        return [
            m
            for m in (data or {}).get("fixtures") or []
            if isinstance(m, dict) and m.get("type", "Match") == "Match"
        ]

    async def _own(self, season: int) -> list[dict[str, Any]]:
        """Fetch this team's matches. nrl.com ignores the team in competitions it isn't playing in."""
        return [
            m
            for m in await self._draw(season, f"&team={self.team_id}")
            if self.team_id
            in ((m.get("homeTeam") or {}).get("teamId"), (m.get("awayTeam") or {}).get("teamId"))
        ]

    async def _current_season(self, now: datetime) -> tuple[int, list[dict[str, Any]]]:
        """Return this year's fixtures, or next year's once this season is over."""
        year = dt_util.as_local(now).year
        matches = await self._own(year)

        def finished(match: dict[str, Any]) -> bool:
            if match.get("matchMode") != MATCH_MODE_POST:
                return False
            played = kick_off(match)
            return played is None or now - played > SEASON_OVER

        if all(finished(match) for match in matches):
            try:
                following = await self._own(year + 1)
            except (aiohttp.ClientError, OSError, ValueError):
                following = []
            if following:
                return year + 1, following
        if not matches:
            # Early in the year the new draw may not be out, so keep last season
            return year - 1, await self._own(year - 1)
        return year, matches

    async def _update_ladder(self, season: int, over: bool, now: datetime) -> None:
        """Refresh the ladder now and then, and as soon as the match ends."""
        fresh = self._ladder_at is not None and now - self._ladder_at < LADDER_AGE
        if fresh and self._ladder_for == (season, over):
            return
        try:
            data = await self._get(f"/ladder/data?competition={self.competition}&season={season}")
        except (aiohttp.ClientError, OSError, ValueError) as err:
            _LOGGER.debug("The ladder isn't available right now: %s", err)
            return
        self._ladder = (data or {}).get("positions") or []
        self._ladder_for, self._ladder_at = (season, over), now

    async def _update_detail(self, match: dict[str, Any]) -> None:
        """Fetch plays and stats while a match is on, and once more when it's over."""
        mode = match.get("matchMode")
        link = str(match.get("matchCentreUrl") or "")
        address = urlsplit(urljoin(NRL_BASE_URL, link))
        if (
            mode not in (MATCH_MODE_LIVE, MATCH_MODE_POST)
            or not link
            or f"{address.scheme}://{address.netloc}" != NRL_BASE_URL
        ):
            self._detail, self._detail_for = {}, None
            return
        key = f"{address.path}|{mode}"
        if key == self._detail_for and mode == MATCH_MODE_POST:
            return
        if (self._detail_for or "").split("|")[0] != address.path:
            self._detail = {}  # never show another match's plays
        try:
            data = await self._get(f"{address.path.rstrip('/')}/data")
        except (aiohttp.ClientError, OSError, ValueError) as err:
            _LOGGER.debug("Match details aren't available right now: %s", err)
            return
        self._detail, self._detail_for = data or {}, key

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch everything the sensor shows."""
        now = dt_util.utcnow()
        try:
            async with asyncio.timeout(TIMEOUT):
                season, matches = await self._current_season(now)
                match = choose_match(matches, now)
                if match is None:
                    self.update_interval = QUIET
                    return {}
                number = re.fullmatch(r"Round (\d+)", str(match.get("roundTitle") or ""))
                fixtures = await self._draw(
                    season, f"&round={number.group(1)}" if number else ""
                )
                if not number and match.get("roundTitle"):
                    fixtures = [f for f in fixtures if f.get("roundTitle") == match.get("roundTitle")]
                await self._update_detail(match)
                await self._update_ladder(
                    season, match.get("matchMode") == MATCH_MODE_POST, now
                )
        except TimeoutError as err:
            raise UpdateFailed("nrl.com took too long to answer") from err
        except (aiohttp.ClientError, OSError, ValueError) as err:
            raise UpdateFailed(f"Couldn't read nrl.com: {err}") from err

        self.update_interval = choose_interval([*matches, *fixtures], now)
        return parse(match, fixtures, self._detail, self._ladder, self.team_id)


def _theme(item: dict[str, Any]) -> str:
    key = str((item.get("theme") or {}).get("key") or "")
    return key if re.fullmatch(r"[A-Za-z0-9-]+", key) else "nrl"


def badge(theme: str | None) -> str:
    """Return the address of a team's badge."""
    return f"{NRL_BASE_URL}/.theme/{theme or 'nrl'}/badge.svg"


def _play(event: dict[str, Any]) -> tuple[str, str, str, str] | None:
    """Return (icon, class, type, note) for a moment worth showing."""
    kind, title = str(event.get("type") or ""), str(event.get("title") or "")
    if "Missed" in kind or "Missed" in title:
        return None
    if kind in ("Try", "PenaltyTry"):
        return "T", "icon-try", kind, ""
    if kind == "Goal":
        if "Penalty" in title:
            return "P", "icon-penalty", kind, "Penalty Goal"
        return "G", "icon-goal", kind, "Conversion"
    if "FieldGoal" in kind:
        return "FG", "icon-goal", kind, "Field Goal"
    if kind == "SendOff" or "Sent Off" in title:
        return "SO", "icon-sinbin", "SendOff", "Sent Off"
    if kind == "SinBin" or "Sin Bin" in title:
        return "SB", "icon-sinbin", kind, "Sin Bin Return" if "Return" in title else ""
    if "Penalty" in title or "Penalties" in title:
        return "P", "icon-penalty", kind, ""
    return None


def _parse_plays(match: dict[str, Any], detail: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the key moments, latest first."""
    people = {
        player.get("playerId"): f"{player.get('firstName') or ''} {player.get('lastName') or ''}".strip()
        for side in ("homeTeam", "awayTeam")
        for player in (detail.get(side) or {}).get("players") or []
    }
    teams = {
        (match.get(side) or {}).get("teamId"): (match.get(side) or {}).get("nickName")
        for side in ("homeTeam", "awayTeam")
    }
    plays = []
    for event in detail.get("timeline") or []:
        found = _play(event)
        if not found:
            continue
        icon, css, kind, note = found
        player = people.get(event.get("playerId")) or "Unknown Player"
        plays.append(
            {
                "time": f"{int(event.get('gameSeconds') or 0) // 60}'",
                "icon": icon,
                "class": css,
                "player": f"{player} ({note})" if note else player,
                "team": teams.get(event.get("teamId")) or "",
                "play_type": kind,
                "title": event.get("title") or "",
            }
        )
    plays.reverse()
    return plays


def _parse_stats(detail: dict[str, Any], is_home: bool) -> dict[str, Any]:
    """Return possession for our team, and both teams' completion rates."""
    stats = {
        stat.get("title"): stat
        for group in (detail.get("stats") or {}).get("groups") or []
        for stat in group.get("stats") or []
    }

    def value(title: str, side: str) -> Any:
        return ((stats.get(title) or {}).get(side) or {}).get("value")

    return {
        "possession": value("Possession %", "homeValue" if is_home else "awayValue"),
        "completion_rate_home": value("Completion Rate", "homeValue"),
        "completion_rate_away": value("Completion Rate", "awayValue"),
    }


def parse(
    match: dict[str, Any],
    fixtures: list[dict[str, Any]],
    detail: dict[str, Any],
    ladder: list[dict[str, Any]],
    team_id: int,
) -> dict[str, Any]:
    """Turn nrl.com's answers into the sensor's data."""
    home, away = match.get("homeTeam") or {}, match.get("awayTeam") or {}
    is_home = home.get("teamId") == team_id
    ours, theirs = (home, away) if is_home else (away, home)
    clock = match.get("clock") or {}

    rows = []
    for index, row in enumerate(ladder):
        stats = row.get("stats") or {}
        rows.append(
            {
                "position": index + 1,
                "team": row.get("teamNickname") or "Unknown",
                "points": stats.get("points"),
                "played": stats.get("played"),
                "wins": stats.get("wins"),
                "drawn": stats.get("drawn"),
                "lost": stats.get("lost"),
                "diff": stats.get("points difference"),
                "logo": badge(_theme(row)),
                "form": stats.get("form"),
            }
        )
    own = next((row for row in rows if row["team"] == ours.get("nickName")), {})

    return {
        "match_id": match.get("matchCentreUrl") or clock.get("kickOffTimeLong"),
        "match_mode": match.get("matchMode") or "Unknown",
        "match_state": match.get("matchState") or "Unknown",
        "is_home": is_home,
        "home_team": home.get("nickName") or "Unknown",
        "away_team": away.get("nickName") or "Unknown",
        "home_theme": _theme(home),
        "away_theme": _theme(away),
        "home_score": home.get("score") or 0,
        "away_score": away.get("score") or 0,
        "my_team_score": ours.get("score") or 0,
        "opponent_score": theirs.get("score") or 0,
        "venue": match.get("venue"),
        "venue_city": match.get("venueCity"),
        "round": match.get("roundTitle"),
        "kick_off_time": clock.get("kickOffTimeLong"),
        "game_time": clock.get("gameTime"),
        "round_fixtures": [
            {
                "home_team": (f.get("homeTeam") or {}).get("nickName") or "Unknown",
                "home_theme": _theme(f.get("homeTeam") or {}),
                "home_score": (f.get("homeTeam") or {}).get("score") or 0,
                "away_team": (f.get("awayTeam") or {}).get("nickName") or "Unknown",
                "away_theme": _theme(f.get("awayTeam") or {}),
                "away_score": (f.get("awayTeam") or {}).get("score") or 0,
                "match_state": f.get("matchState") or "Unknown",
                "match_mode": f.get("matchMode") or "Unknown",
                "game_time": (f.get("clock") or {}).get("gameTime"),
                "kick_off_time": (f.get("clock") or {}).get("kickOffTimeLong"),
            }
            for f in fixtures
        ],
        "plays": _parse_plays(match, detail),
        **_parse_stats(detail, is_home),
        "ladder_position": own.get("position"),
        "team_form": own.get("form"),
        "ladder": rows,
    }
