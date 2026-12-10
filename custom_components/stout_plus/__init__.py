"""Set up the local Stout Plus boiler integration."""

import re

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceInfo

from .api import StoutPlusApi
from .const import DOMAIN, PLATFORMS, POLL_INTERVALS, REQUEST_TIMEOUT
from .coordinator import StoutPlusCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Stout Plus integration from a config entry."""
    api = StoutPlusApi(
        async_get_clientsession(hass), entry.data["host"], REQUEST_TIMEOUT
    )
    coordinators = {
        endpoint: StoutPlusCoordinator(hass, entry, api, endpoint, interval)
        for endpoint, interval in POLL_INTERVALS.items()
    }
    for coordinator in coordinators.values():
        await coordinator.async_refresh()
    if not any(item.last_update_success for item in coordinators.values()):
        error = coordinators["main"].last_exception
        raise ConfigEntryNotReady(
            f"Cannot read boiler at {api.host}: {error}"
        ) from error

    main = coordinators["main"].data
    additional = coordinators["additional"].data
    model = "Stout Plus"
    try:
        model = f"Stout Plus {float(main['FullPwr_str']):g} kW"
    except (KeyError, TypeError, ValueError):
        pass
    firmware = re.search(
        r"\d+(?:\.\d+)+", str(additional.get("boilerControllerSoft", ""))
    )
    info = DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name="Stout Plus boiler",
        manufacturer="Stout",
        model=model,
        sw_version=firmware.group() if firmware else None,
        configuration_url=f"http://{api.host}",
    )
    for coordinator in coordinators.values():
        coordinator.device_info = info
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinators
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)

    return unload_ok


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the integration after its configuration changes."""
    await hass.config_entries.async_reload(entry.entry_id)
