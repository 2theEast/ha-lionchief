"""Throttle."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import LionChiefConfigEntry
from .const import MAX_SPEED
from .entity import LionChiefEntity
from .train import LionChiefTrain


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LionChiefConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the throttle."""
    async_add_entities([SpeedNumber(entry.runtime_data)])


class SpeedNumber(LionChiefEntity, NumberEntity):
    """Throttle in the engine's own steps, 0 (stopped) to 31 (full)."""

    _attr_native_min_value = 0
    _attr_native_max_value = MAX_SPEED
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, train: LionChiefTrain) -> None:
        """Set up the throttle."""
        super().__init__(train, "speed")

    @property
    def native_value(self) -> float:
        """Return the last speed sent."""
        return self.train.speed

    async def async_set_native_value(self, value: float) -> None:
        """Send a new speed."""
        await self.train.async_set_speed(int(value))
