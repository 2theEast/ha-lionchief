"""Direction."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import LionChiefConfigEntry
from .const import DIRECTIONS, MOMENTUM_LEVELS
from .entity import LionChiefEntity
from .train import LionChiefTrain


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LionChiefConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the direction selector."""
    train = entry.runtime_data
    async_add_entities([DirectionSelect(train), MomentumSelect(train)])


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


class MomentumSelect(LionChiefEntity, SelectEntity, RestoreEntity):
    """How gently speed changes: off, low, medium, high."""

    _attr_options = MOMENTUM_LEVELS
    _attr_entity_category = EntityCategory.CONFIG
    _attr_assumed_state = False

    def __init__(self, train: LionChiefTrain) -> None:
        """Set up the selector."""
        super().__init__(train, "momentum")

    @property
    def available(self) -> bool:
        """A setting: usable even when the engine is off."""
        return True

    async def async_added_to_hass(self) -> None:
        """Restore the last choice."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) and last.state in MOMENTUM_LEVELS:
            self.train.momentum = last.state

    @property
    def current_option(self) -> str:
        """Return the momentum level."""
        return self.train.momentum

    async def async_select_option(self, option: str) -> None:
        """Choose a momentum level."""
        self.train.momentum = option
        self.async_write_ha_state()
