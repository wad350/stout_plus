"""Test independent polling, partial startup and recovery in Home Assistant."""

from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.stout_plus.api import StoutPlusApi, StoutPlusApiError
from custom_components.stout_plus.const import DOMAIN


async def test_independent_endpoint_availability(hass, enable_custom_integrations):
    """Diagnostics failing must leave heating available and recover independently."""
    entry = MockConfigEntry(domain=DOMAIN, data={"host": "boiler.example"})
    entry.add_to_hass(hass)
    calls = []
    diagnostics_available = False

    async def fake_get(_api, endpoint):
        calls.append(endpoint)
        if endpoint == "main_params":
            return {"TempInRoom": "23.5", "ActValTempCarrier": "30", "setMode": "0"}
        if endpoint == "additional_params":
            if not diagnostics_available:
                raise StoutPlusApiError("test disconnect")
            return {"boilerControllerSoft": "00.01.006"}
        return {}

    with patch.object(StoutPlusApi, "async_get", fake_get):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert calls == ["main_params", "other_params", "additional_params"]
        assert entry.state is ConfigEntryState.LOADED
        coordinators = hass.data[DOMAIN][entry.entry_id]
        assert {
            name: coordinator.update_interval.total_seconds()
            for name, coordinator in coordinators.items()
        } == {"main": 45, "other": 60, "additional": 120}

        registry = er.async_get(hass)

        def state(domain, key):
            entity_id = registry.async_get_entity_id(
                domain, DOMAIN, f"{DOMAIN}_{entry.entry_id}_{key}"
            )
            return hass.states.get(entity_id).state

        assert state("climate", "boiler_climate") == "heat"
        assert state("sensor", "room_temp") == "23.5"
        assert state("sensor", "controller_firmware") == STATE_UNAVAILABLE
        calls.clear()
        diagnostics_available = True
        await coordinators["additional"].async_refresh()
        assert calls == ["additional_params"]
        assert state("sensor", "controller_firmware") == "00.01.006"

        calls.clear()
        with patch.object(StoutPlusApi, "async_post_text", autospec=True) as post:
            await hass.services.async_call(
                "climate",
                "set_temperature",
                {
                    "entity_id": registry.async_get_entity_id(
                        "climate", DOMAIN, f"{DOMAIN}_{entry.entry_id}_boiler_climate"
                    ),
                    "temperature": 31,
                },
                blocking=True,
            )
        post.assert_awaited_once_with(
            coordinators["main"].api, "change_crrtrg", "[31.0]"
        )
        assert calls == ["main_params"]
