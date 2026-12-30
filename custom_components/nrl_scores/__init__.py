"""The NRL Tracker integration."""
from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import DOMAIN, FRONTEND_URL
from .coordinator import NRLConfigEntry, NRLDataUpdateCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]
CARDS = ("nrl-score-card.js", "nrl-ladder-card.js")

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve and load the dashboard cards. This runs once, however many teams are set up."""
    await hass.http.async_register_static_paths(
        [StaticPathConfig(FRONTEND_URL, str(Path(__file__).parent / "frontend"), False)]
    )
    version = (await async_get_integration(hass, DOMAIN)).version
    for card in CARDS:
        add_extra_js_url(hass, f"{FRONTEND_URL}/{card}?v={version}")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: NRLConfigEntry) -> bool:
    """Set up one team."""
    coordinator = NRLDataUpdateCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: NRLConfigEntry) -> bool:
    """Unload one team."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
