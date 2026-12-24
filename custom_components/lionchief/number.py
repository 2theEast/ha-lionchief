"""Throttle, speed limit, announcement picker, volumes and pitches."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode, RestoreNumber
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import LionChiefConfigEntry
from .const import (
    MAX_ANNOUNCEMENT_LINE,
    MAX_PITCH,
    MAX_SPEED,
    PITCH_SOUNDS,
    SOUND_IDS,
)
from .entity import LionChiefEntity
from .train import LionChiefTrain


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LionChiefConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the number entities."""
    train = entry.runtime_data
    async_add_entities(
        [
            SpeedNumber(train),
            SpeedLimitNumber(train),
            AnnouncementLineNumber(train),
            VolumeNumber(train),
            *(SoundVolumeNumber(train, sound) for sound in SOUND_IDS),
            *(SoundPitchNumber(train, sound) for sound in PITCH_SOUNDS),
        ]
    )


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


class AnnouncementLineNumber(LionChiefEntity, RestoreNumber):
    """Which saying the Announcement button plays. 0 = random."""

    _attr_native_min_value = 0
    _attr_native_max_value = MAX_ANNOUNCEMENT_LINE
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX
    _attr_entity_category = EntityCategory.CONFIG
    _attr_assumed_state = False

    def __init__(self, train: LionChiefTrain) -> None:
        """Set up the picker."""
        super().__init__(train, "announcement_line")

    @property
    def available(self) -> bool:
        """A setting: usable even when the engine is off."""
        return True

    async def async_added_to_hass(self) -> None:
        """Restore the last choice."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_number_data()) and last.native_value is not None:
            self.train.announcement_line = int(last.native_value)

    @property
    def native_value(self) -> float:
        """Return the chosen line."""
        return self.train.announcement_line

    async def async_set_native_value(self, value: float) -> None:
        """Choose a line."""
        self.train.announcement_line = int(value)
        self.async_write_ha_state()


class VolumeNumber(LionChiefEntity, RestoreNumber):
    """Overall engine volume. Sent again each time the engine connects."""

    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, train: LionChiefTrain) -> None:
        """Set up the volume."""
        super().__init__(train, "volume")

    @property
    def available(self) -> bool:
        """A setting: usable even when the engine is off."""
        return True

    async def async_added_to_hass(self) -> None:
        """Restore the last volume."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_number_data()) and last.native_value is not None:
            await self.train.async_set_volume(int(last.native_value))

    @property
    def native_value(self) -> float | None:
        """Return the chosen volume, or None if it was never set."""
        return self.train.volume

    async def async_set_native_value(self, value: float) -> None:
        """Set the volume."""
        await self.train.async_set_volume(int(value))


class _SettingNumber(LionChiefEntity, RestoreNumber):
    """A stored setting: usable with the engine off, restored after a restart."""

    _attr_entity_category = EntityCategory.CONFIG

    @property
    def available(self) -> bool:
        """Usable even when the engine is off."""
        return True

    async def async_added_to_hass(self) -> None:
        """Restore the last value."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_number_data()) and last.native_value is not None:
            await self.async_set_native_value(last.native_value)


class SoundVolumeNumber(_SettingNumber):
    """Volume of one sound, on top of the overall volume."""

    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(self, train: LionChiefTrain, sound: str) -> None:
        """Set up the volume of one sound."""
        super().__init__(train, f"{sound}_volume")
        self._sound = sound

    @property
    def native_value(self) -> float | None:
        """Return the chosen volume, or None if it was never set."""
        return self.train.sound_volumes.get(self._sound)

    async def async_set_native_value(self, value: float) -> None:
        """Set the volume."""
        await self.train.async_set_sound_volume(self._sound, int(value))


class SoundPitchNumber(_SettingNumber):
    """Pitch of one sound, in steps either side of normal."""

    _attr_native_min_value = -MAX_PITCH
    _attr_native_max_value = MAX_PITCH
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, train: LionChiefTrain, sound: str) -> None:
        """Set up the pitch of one sound."""
        super().__init__(train, f"{sound}_pitch")
        self._sound = sound

    @property
    def native_value(self) -> float | None:
        """Return the chosen pitch, or None if it was never set."""
        return self.train.sound_pitches.get(self._sound)

    async def async_set_native_value(self, value: float) -> None:
        """Set the pitch."""
        await self.train.async_set_sound_pitch(self._sound, int(value))


class SpeedLimitNumber(_SettingNumber):
    """The fastest speed Home Assistant will send."""

    _attr_native_min_value = 1
    _attr_native_max_value = MAX_SPEED
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER
    _attr_assumed_state = False

    def __init__(self, train: LionChiefTrain) -> None:
        """Set up the limit."""
        super().__init__(train, "speed_limit")

    @property
    def native_value(self) -> float:
        """Return the limit."""
        return self.train.speed_limit

    async def async_set_native_value(self, value: float) -> None:
        """Set the limit."""
        await self.train.async_set_speed_limit(int(value))
