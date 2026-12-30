"""Config flow for the NRL Tracker integration."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import COMPETITIONS, CONF_TEAM, CONF_TEAM_ID, DOMAIN, TEAMS


class NRLConfigFlow(ConfigFlow, domain=DOMAIN):
    """Choose a competition, then a team."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialise."""
        self._competition = ""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose the competition."""
        if user_input is not None:
            self._competition = next(
                number for number, name in COMPETITIONS.items() if name == user_input["competition"]
            )
            return await self.async_step_team()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required("competition"): vol.In(list(COMPETITIONS.values()))}),
        )

    async def async_step_team(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose the team."""
        teams = TEAMS[self._competition]
        if user_input is not None:
            team = user_input[CONF_TEAM]
            # The same team can be followed in several competitions
            await self.async_set_unique_id(f"{teams[team]}_{self._competition}")
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=team,
                data={CONF_TEAM: team, CONF_TEAM_ID: teams[team], "comp_id": int(self._competition)},
            )
        return self.async_show_form(
            step_id="team",
            data_schema=vol.Schema({vol.Required(CONF_TEAM): vol.In(sorted(teams))}),
        )
