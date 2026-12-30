"""Sensor for one team's current match."""
from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    EVENT_SCORE,
    EVENT_STATE,
    MATCH_MODE_LIVE,
    MATCH_MODE_POST,
    MATCH_MODE_PRE,
)
from .coordinator import NRLConfigEntry, NRLDataUpdateCoordinator, badge

STATES = {MATCH_MODE_PRE: "PRE", MATCH_MODE_LIVE: "IN", MATCH_MODE_POST: "POST"}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NRLConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensor."""
    async_add_entities([NRLScoreSensor(entry.runtime_data, entry)])


class NRLScoreSensor(CoordinatorEntity[NRLDataUpdateCoordinator], SensorEntity):
    """A team's match, with attributes that ha-teamtracker cards understand."""

    _attr_icon = "mdi:rugby"
    _attr_attribution = "Data from nrl.com"
    # Too big, and changing too often, to keep in the history database
    _unrecorded_attributes = frozenset({"round_fixtures", "plays", "ladder"})

    def __init__(self, coordinator: NRLDataUpdateCoordinator, entry: NRLConfigEntry) -> None:
        """Initialise."""
        super().__init__(coordinator)
        self._attr_name = f"NRL {coordinator.team_name}"
        self._attr_unique_id = f"{entry.entry_id}_score"
        self._last = coordinator.data or {}

    @property
    def native_value(self) -> str:
        """Return PRE, IN, POST or NOT_FOUND."""
        return STATES.get((self.coordinator.data or {}).get("match_mode"), "NOT_FOUND")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return ha-teamtracker compatible attributes."""
        data = self.coordinator.data
        if not data:
            return {}
        is_home = data["is_home"]
        ours, theirs = ("home", "away") if is_home else ("away", "home")
        return {
            "league": self.coordinator.competition_name,
            "team_name": data[f"{ours}_team"],
            "team_abbr": data[f"{ours}_team"][:3].upper(),
            "team_score": data["my_team_score"],
            "team_homeaway": ours,
            "team_logo": badge(data[f"{ours}_theme"]),
            "opponent_name": data[f"{theirs}_team"],
            "opponent_abbr": data[f"{theirs}_team"][:3].upper(),
            "opponent_score": data["opponent_score"],
            "opponent_homeaway": theirs,
            "opponent_logo": badge(data[f"{theirs}_theme"]),
            "date": data["kick_off_time"],
            "kickoff_in": data["kick_off_time"],
            "venue": data["venue"],
            "location": data["venue_city"],
            "quarter": data["match_state"],
            "clock": data["game_time"],
            **{
                key: data[key]
                for key in (
                    "home_team",
                    "away_team",
                    "home_score",
                    "away_score",
                    "home_theme",
                    "away_theme",
                    "round",
                    "round_fixtures",
                    "plays",
                    "possession",
                    "completion_rate_home",
                    "completion_rate_away",
                    "ladder_position",
                    "team_form",
                    "ladder",
                )
            },
        }

    @callback
    def _handle_coordinator_update(self) -> None:
        """Save the new state, then tell automations what changed."""
        super()._handle_coordinator_update()
        new, old = self.coordinator.data or {}, self._last
        if not self.coordinator.last_update_success or not new:
            return
        self._last = new
        # Moving on to the next match isn't a score or a change of state
        if not old or old["match_id"] != new["match_id"]:
            return

        about = {
            "entity_id": self.entity_id,
            "team": self.coordinator.team_name,
            "home_team": new["home_team"],
            "away_team": new["away_team"],
        }
        scores = (new["my_team_score"], new["opponent_score"])
        before = (old["my_team_score"], old["opponent_score"])
        if scores != before:
            up = [now > then for now, then in zip(scores, before, strict=True)]
            self.hass.bus.async_fire(
                EVENT_SCORE,
                {
                    **about,
                    "team_score": scores[0],
                    "opponent_score": scores[1],
                    "previous_team_score": before[0],
                    "previous_opponent_score": before[1],
                    # None is a correction, such as a try taken away
                    "scored_by": "both" if all(up) else "team" if up[0] else "opponent" if up[1] else None,
                },
            )
        if (old["match_mode"], old["match_state"]) != (new["match_mode"], new["match_state"]):
            self.hass.bus.async_fire(
                EVENT_STATE,
                {
                    **about,
                    "old_state": old["match_mode"],
                    "new_state": new["match_mode"],
                    "old_period": old["match_state"],
                    "new_period": new["match_state"],
                },
            )
