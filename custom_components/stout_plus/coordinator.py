"""Independently refresh each boiler endpoint through the shared HTTP client."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import StoutPlusApi, StoutPlusApiError
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


class StoutPlusCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Poll one endpoint so a control's readback does not refresh other pages."""

    device_info: DeviceInfo

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        api: StoutPlusApi,
        endpoint: str,
        interval: timedelta,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {endpoint}",
            update_interval=interval,
            always_update=False,
        )
        self.api = api
        self.endpoint = endpoint
        self.data = {}

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self.api.async_get(f"{self.endpoint}_params")
        except StoutPlusApiError as err:
            raise UpdateFailed(str(err)) from err
