"""Direction."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import LionChiefConfigEntry
from .const import DIRECTIONS
from .entity import LionChiefEntity
from .train import LionChiefTrain


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LionChiefConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the direction selector."""
    async_add_entities([DirectionSelect(entry.runtime_data)])


class DirectionSelect(LionChiefEntity, SelectEntity):
    """Forward or reverse."""

    _attr_options = DIRECTIONS

    def __init__(self, train: LionChiefTrain) -> None:
        """Set up the selector."""
        super().__init__(train, "direction")

    @property
    def current_option(self) -> str:
        """Return the last direction sent."""
        return self.train.direction

    async def async_select_option(self, option: str) -> None:
        """Send a new direction."""
        await self.train.async_set_direction(option)
