"""Seasons, matches, events, polling, setup and the config flow."""
from datetime import timedelta

import pytest
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.nrl_scores.const import COMPETITIONS, TEAMS
from custom_components.nrl_scores.coordinator import LIVE, QUIET, SOON, choose_interval

from .conftest import EELS, STORM, TITANS, at, match

EELS_SENSOR = "sensor.nrl_parramatta_eels"
OLD = match("Post", "2026-09-06T04:00:00Z", STORM, EELS, (24, 10), 27)
NEW = match("Pre", "2027-02-28T02:15:00Z", EELS, TITANS)


async def refresh(hass, entry):
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("now", "draws", "state", "date"),
    [
        (at(2026, 12, 30), {2026: [OLD], 2027: [NEW]}, "PRE", "2027-02-28"),
        (at(2026, 9, 9), {2026: [OLD], 2027: [NEW]}, "POST", "2026-09-06"),
        (at(2026, 12, 30), {2026: [OLD]}, "POST", "2026-09-06"),
        (at(2027, 1, 5), {2026: [OLD]}, "POST", "2026-09-06"),
        (at(2027, 1, 5), {2026: [OLD], 2027: [NEW]}, "PRE", "2027-02-28"),
        (at(2026, 12, 30), {2027: [NEW]}, "PRE", "2027-02-28"),
        (at(2027, 1, 5), {}, "NOT_FOUND", None),
    ],
)
async def test_season(hass, freezer, nrl, add_team, now, draws, state, date):
    """The season rolls over by itself."""
    freezer.move_to(now)
    nrl.draws = draws
    await add_team()
    got = hass.states.get(EELS_SENSOR)
    assert got.state == state
    assert (got.attributes.get("date") or "")[:10] == (date or "")


async def test_other_teams_matches(hass, freezer, nrl, add_team):
    """nrl.com sends every match when the team isn't in the competition that year."""
    freezer.move_to(at(2026, 12, 30))
    nrl.draws = {2026: [match("Post", "2026-10-03T04:05:00Z", STORM, TITANS, (6, 60))], 2025: [match("Post", "2025-11-08T04:05:00Z", EELS, TITANS, (20, 4))]}
    await add_team()
    got = hass.states.get(EELS_SENSOR)
    assert got.attributes["date"][:4] == "2025" and got.attributes["team_score"] == 20


async def test_new_year_in_sydney(hass, freezer, nrl, add_team):
    """The year is the house's, not UTC's."""
    await hass.config.async_set_time_zone("Australia/Sydney")
    freezer.move_to(at(2026, 12, 31, 14))
    nrl.draws = {2027: [NEW]}
    await add_team()
    assert "season=2027" in nrl.calls[0]


async def test_result_stays_for_a_day(hass, freezer, nrl, add_team):
    """A result shows for a day before the next match replaces it."""
    nrl.draws = {2027: [match("Post", "2027-03-05T09:00:00Z", EELS, TITANS, (20, 12), 1), match("Pre", "2027-03-12T09:00:00Z", STORM, EELS, number=2)]}
    freezer.move_to(at(2027, 3, 5, 12))
    entry = await add_team()
    assert hass.states.get(EELS_SENSOR).state == "POST"
    scores = async_capture_events(hass, "nrl_score_update")
    states = async_capture_events(hass, "nrl_match_state_change")
    freezer.move_to(at(2027, 3, 6, 10))
    await refresh(hass, entry)
    assert hass.states.get(EELS_SENSOR).state == "PRE"
    assert not scores and not states  # a new match, not 20 points lost


async def test_events(hass, freezer, nrl, add_team):
    """Kick-off, each side's points, a correction and full time."""
    freezer.move_to(at(2027, 2, 28, 2, 10))
    nrl.draws = {2027: [NEW]}
    entry = await add_team()
    scores = async_capture_events(hass, "nrl_score_update")
    states = async_capture_events(hass, "nrl_match_state_change")

    async def play(mode, score, state=None):
        nrl.draws = {2027: [match(mode, "2027-02-28T02:15:00Z", EELS, TITANS, score, state=state)]}
        await refresh(hass, entry)

    await play("Live", (0, 0))
    await play("Live", (6, 0))
    await play("Live", (6, 0))
    await play("Live", (6, 4), "SecondHalf")
    await play("Live", (2, 4), "SecondHalf")
    nrl.status = 503
    await refresh(hass, entry)
    assert hass.states.get(EELS_SENSOR).state == "unavailable"
    nrl.status = 200
    await play("Post", (2, 4))
    assert [e.data["scored_by"] for e in scores] == ["team", "opponent", None]
    assert scores[0].data["previous_team_score"] == 0 and scores[0].data["team"] == "Parramatta Eels"
    assert [(e.data["old_state"], e.data["new_state"]) for e in states] == [("Pre", "Live"), ("Live", "Live"), ("Live", "Post")]


async def test_plays_and_stats(hass, freezer, nrl, add_team):
    """The key moments, and which team is home, come from team numbers."""
    freezer.move_to(at(2027, 2, 28, 3))
    nrl.draws = {2027: [match("Live", "2027-02-28T02:15:00Z", TITANS, EELS, (6, 5))]}
    event = lambda kind, title, seconds, player=1, team=500031: {"type": kind, "title": title, "gameSeconds": seconds, "playerId": player, "teamId": team}  # noqa: E731
    stat = lambda title, home, away: {"title": title, "homeValue": {"value": home}, "awayValue": {"value": away}}  # noqa: E731
    nrl.detail = {
        "homeTeam": {"players": [{"playerId": 2, "firstName": "Lee", "lastName": "Sample"}]},
        "awayTeam": {"players": [{"playerId": 1, "firstName": "Sam", "lastName": "Example"}]},
        "timeline": [
            event("GameTime", "KICK OFF", 0), event("Try", "Try", 65), event("GoalMissed", "Conversion-Missed", 70), event("Goal", "Conversion-Made", 80, 2, 500004),
            event("OnePointFieldGoal", "1 Point Field Goal-Made", 90), event("TwoPointFieldGoalMissed", "2 Point Field Goal-Missed", 95),
            event("Penalty", "Sent Off", 100), event("Penalty", "On Report", 101), event("Interchange", "Sin Bin Return", 700, None), event("Goal", "Penalty Shot-Made", 800),
        ],
        "stats": {"groups": [{"stats": [stat("Possession %", 60, 40), stat("Completion Rate", 74, 78)]}]},
    }
    await add_team()
    a = hass.states.get(EELS_SENSOR).attributes
    assert a["team_homeaway"] == "away" and a["team_name"] == "Eels" and a["team_score"] == 5 and a["opponent_name"] == "Titans"
    assert a["possession"] == 40 and a["completion_rate_home"] == 74
    assert [p["icon"] for p in a["plays"]] == ["P", "SB", "SO", "FG", "G", "T"]
    assert a["plays"][-1] == {"time": "1'", "icon": "T", "class": "icon-try", "player": "Sam Example", "team": "Eels", "play_type": "Try", "title": "Try"}
    assert a["plays"][4]["team"] == "Titans" and a["plays"][1]["player"].startswith("Unknown Player")
    assert a["ladder_position"] == 1


async def test_womens_origin_side(hass, freezer, nrl, add_team):
    """nrl.com's short name isn't part of the team's full name here."""
    freezer.move_to(at(2027, 4, 1))
    nrl.draws = {2027: [match("Pre", "2027-04-29T09:45:00Z", (500315, "Blues Women", "nsw-sky-blues"), (500314, "Maroons", "qld-women"))]}
    await add_team("New South Wales Sky Blues", 500315, 156)
    a = hass.states.get("sensor.nrl_new_south_wales_sky_blues").attributes
    assert a["team_homeaway"] == "home" and a["league"] == "State of Origin (Women)"


async def test_asks_gently(hass, freezer, nrl, add_team):
    """Few requests between matches, and none for plays before kick-off."""
    freezer.move_to(at(2026, 12, 30))
    nrl.draws = {2026: [OLD], 2027: [NEW]}
    entry = await add_team()
    assert entry.runtime_data.update_interval == QUIET
    assert not any("titans/data" in x for x in nrl.calls)
    before = len(nrl.calls)
    freezer.tick(timedelta(minutes=1))
    await refresh(hass, entry)
    assert not any("/ladder/" in x for x in nrl.calls[before:])


def test_interval():
    """Live, about to start, later today, late, and long over."""
    now = at(2027, 2, 28, 2)
    pre = lambda date: match("Pre", date, EELS, TITANS)  # noqa: E731
    assert choose_interval([match("Live", "2027-02-28T01:00:00Z", EELS, TITANS)], now) == LIVE
    assert choose_interval([pre("2027-02-28T02:10:00Z")], now) == SOON
    assert choose_interval([pre("2027-02-28T02:25:00Z")], now) == timedelta(minutes=10)
    assert choose_interval([pre("2027-02-28T01:30:00Z")], now) == SOON
    assert choose_interval([pre("2027-02-27T01:30:00Z")], now) == QUIET
    assert choose_interval([], now) == QUIET


@pytest.mark.parametrize("link", ["https://www.nswrl.com.au/draw/x/", "//example.com/draw/", "http://www.nrl.com.example.com/x/"])
async def test_only_asks_nrl_com(hass, freezer, nrl, add_team, link):
    """Match links to other sites aren't followed."""
    freezer.move_to(at(2027, 2, 28, 3))
    live = match("Live", "2027-02-28T02:15:00Z", EELS, TITANS, (6, 0))
    nrl.draws = {2027: [{**live, "matchCentreUrl": link}]}
    await add_team()
    assert hass.states.get(EELS_SENSOR).state == "IN"
    assert all(x.startswith("https://www.nrl.com/") for x in nrl.calls) and not any("draw/x" in x for x in nrl.calls)


async def test_nrl_com_down(hass, freezer, nrl, add_team):
    """Setup is tried again later."""
    nrl.status = 503
    entry = await add_team()
    assert entry.state.value == "setup_retry"


async def test_two_teams_reload_and_remove(hass, freezer, nrl, add_team):
    """The cards are served once, and a team can be reloaded and removed."""
    freezer.move_to(at(2026, 12, 30))
    nrl.draws = {2027: [NEW]}
    first = await add_team()
    await add_team("Gold Coast Titans", 500004)
    assert len(hass.http.paths) == 1 and hass.http.extra.call_count == 2
    assert await hass.config_entries.async_reload(first.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(EELS_SENSOR).state == "PRE"
    assert await hass.config_entries.async_remove(first.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(EELS_SENSOR) is None
    assert hass.states.get("sensor.nrl_gold_coast_titans").state == "PRE"


async def test_config_flow(hass, freezer, nrl):
    """Choose a competition and a team, and only once."""
    freezer.move_to(at(2026, 12, 30))
    nrl.draws = {2027: [NEW]}

    async def follow():
        flow = await hass.config_entries.flow.async_init("nrl_scores", context={"source": "user"})
        flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"competition": "NRL Telstra Premiership"})
        assert flow["step_id"] == "team"
        return await hass.config_entries.flow.async_configure(flow["flow_id"], {"team": "Perth Bears"})

    done = await follow()
    await hass.async_block_till_done()
    assert done["type"] == "create_entry" and done["data"] == {"team": "Perth Bears", "team_id": 500947, "comp_id": 111}
    assert (await follow())["reason"] == "already_configured"


def test_every_competition_has_teams():
    """Each choice in the config flow leads somewhere."""
    assert set(COMPETITIONS) == set(TEAMS)
    assert all(len(set(t.values())) == len(t) for t in TEAMS.values())
    assert len(TEAMS["111"]) == 18


async def test_finals_round_fixtures(hass, freezer, nrl, add_team):
    """Non-numbered rounds like Finals only include that round's fixtures."""
    freezer.move_to(at(2027, 9, 10))
    r1 = match("Post", "2027-02-28T02:15:00Z", EELS, TITANS, (20, 10), 1)
    finals = {**match("Pre", "2027-09-12T06:00:00Z", EELS, STORM, number=28), "roundTitle": "Finals Week 1"}
    nrl.draws = {2027: [r1, finals]}
    await add_team()
    fixtures = hass.states.get(EELS_SENSOR).attributes["round_fixtures"]
    assert len(fixtures) == 1
    assert fixtures[0]["away_team"] == "Storm"


async def test_oserror_handled_cleanly(hass, freezer, aioclient_mock, add_team, caplog):
    """An OSError (e.g. no network interface) retries cleanly without Unexpected error."""
    import re

    freezer.move_to(at(2026, 12, 30))
    aioclient_mock.get(re.compile(r"https://www\.nrl\.com/.*"), exc=OSError(19, "No such device"))
    entry = await add_team()
    assert entry.state.value == "setup_retry"
    assert "Unexpected error" not in caplog.text
