"""Common entity helpers for Stout Plus."""

from __future__ import annotations

from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import StoutPlusCoordinator


class StoutPlusEntity(CoordinatorEntity[StoutPlusCoordinator]):
    """Base class for entities belonging to one boiler."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: StoutPlusCoordinator) -> None:
        """Initialize a boiler entity."""
        super().__init__(coordinator)
        self._attr_device_info = coordinator.device_info
