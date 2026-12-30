"""A stand-in for nrl.com, with made-up games in the shape it sends."""
from datetime import UTC, datetime
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMockResponse,
)

EELS = (500031, "Eels", "eels")
TITANS = (500004, "Titans", "titans")
STORM = (500021, "Storm", "storm")


def match(mode, date, home, away, score=(None, None), number=1, state=None):
    """Build one match."""

    def side(team, points):
        return {"teamId": team[0], "nickName": team[1], "theme": {"key": team[2]}, "score": points}

    return {
        "type": "Match",
        "roundTitle": f"Round {number}",
        "matchMode": mode,
        "matchState": state or {"Pre": "Upcoming", "Live": "FirstHalf", "Post": "FullTime"}[mode],
        "matchCentreUrl": f"/draw/nrl-premiership/{date[:4]}/round-{number}/{home[1].lower()}-v-{away[1].lower()}/",
        "venue": "CommBank Stadium",
        "venueCity": "Sydney",
        "clock": {"kickOffTimeLong": date, "gameTime": "10:00" if mode == "Live" else None},
        "homeTeam": side(home, score[0]),
        "awayTeam": side(away, score[1]),
    }


class FakeNRL:
    """Answers like nrl.com."""

    def __init__(self):
        self.draws = {}  # season -> matches
        self.detail = {}
        self.ladder = {"positions": [{"teamNickname": "Eels", "theme": {"key": "eels"}, "stats": {"played": 1, "wins": 1, "points": 2, "points difference": 6, "form": "1 - 0"}}]}
        self.status = 200
        self.calls = []

    async def answer(self, method, url, data):
        url = str(url)
        self.calls.append(url)
        parts, body = urlsplit(url), None
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if self.status != 200:
            return AiohttpClientMockResponse(method, url, status=self.status, text="<html>no</html>")
        if parts.path == "/draw/data":
            matches = self.draws.get(int(query["season"]))
            if matches is not None:
                body = {"fixtures": [m for m in matches if "round" not in query or m["roundTitle"] == f"Round {query['round']}"]}
        elif parts.path == "/ladder/data":
            body = self.ladder
        elif parts.path.endswith("/data"):
            body = self.detail
        if body is None:
            return AiohttpClientMockResponse(method, url, status=404, text="")
        return AiohttpClientMockResponse(method, url, json=body)


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    """Let Home Assistant load this integration."""


@pytest.fixture(autouse=True)
async def _web(hass):
    """Stand in for the frontend and web server."""
    hass.config.components.update({"http", "frontend"})
    hass.http = type("Http", (), {"paths": []})()

    async def register(paths):
        hass.http.paths.extend(paths)

    hass.http.async_register_static_paths = register
    with patch("custom_components.nrl_scores.add_extra_js_url") as extra:
        hass.http.extra = extra
        yield


@pytest.fixture
def nrl(aioclient_mock):
    """Return the pretend nrl.com."""
    fake = FakeNRL()
    import re

    aioclient_mock.get(re.compile(r"https://www\.nrl\.com/.*"), side_effect=fake.answer)
    return fake


@pytest.fixture
def add_team(hass):
    """Set up a team and return its entry."""

    async def add(team="Parramatta Eels", team_id=500031, comp=111):
        entry = MockConfigEntry(domain="nrl_scores", title=team, unique_id=f"{team_id}_{comp}", data={"team": team, "team_id": team_id, "comp_id": comp})
        entry.add_to_hass(hass)
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return entry

    return add


def at(*parts):
    """Return a UTC time."""
    return datetime(*parts, tzinfo=UTC)
