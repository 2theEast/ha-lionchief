"""Buttons: horn, announcement, stop."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import LionChiefConfigEntry
from .const import HORN_BLAST_SECONDS
from .entity import LionChiefEntity
from .train import LionChiefTrain


@dataclass(frozen=True, kw_only=True)
class LionChiefButtonDescription(ButtonEntityDescription):
    """A button and what it sends."""

    press_fn: Callable[[LionChiefTrain], Awaitable[None]]


BUTTONS: tuple[LionChiefButtonDescription, ...] = (
    LionChiefButtonDescription(
        key="horn", press_fn=lambda t: t.async_horn(HORN_BLAST_SECONDS)
    ),
    LionChiefButtonDescription(key="announce", press_fn=lambda t: t.async_announce()),
    LionChiefButtonDescription(key="stop", press_fn=lambda t: t.async_set_speed(0)),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LionChiefConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the buttons."""
    train = entry.runtime_data
    async_add_entities(LionChiefButton(train, d) for d in BUTTONS)


class LionChiefButton(LionChiefEntity, ButtonEntity):
    """One-shot action."""

    entity_description: LionChiefButtonDescription
    _attr_assumed_state = False

    def __init__(
        self, train: LionChiefTrain, description: LionChiefButtonDescription
    ) -> None:
        """Set up the button."""
        super().__init__(train, description.key)
        self.entity_description = description

    async def async_press(self) -> None:
        """Send the action."""
        await self.entity_description.press_fn(self.train)
