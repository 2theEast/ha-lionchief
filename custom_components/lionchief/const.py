"""Constants for the Lionel LionChief integration."""

from __future__ import annotations

DOMAIN = "lionchief"

SERVICE_UUID = "e20a39f4-73f5-4bc4-a12f-17d1ad07a961"
WRITE_CHAR_UUID = "08590f7e-db05-467e-8757-72f6faeb13d4"

MANUFACTURER = "Lionel"
DEFAULT_MODEL = "LionChief Bluetooth engine"

# Speed steps the engine accepts (0x00 to 0x1F).
MAX_SPEED = 31

# Overall volume steps the engine accepts (0x00 to 0x07).
MAX_VOLUME_LEVEL = 7

# Sounds with their own volume, and the id the engine knows each one by.
SOUND_IDS = {"horn": 0x01, "bell": 0x02, "speech": 0x03, "engine": 0x04}
# Sounds whose pitch can be shifted, in steps either side of normal.
PITCH_SOUNDS = ("horn", "bell")
MAX_PITCH = 2

# How long the horn button holds the horn.
HORN_BLAST_SECONDS = 1.5

DIRECTION_FORWARD = "forward"
DIRECTION_REVERSE = "reverse"
DIRECTIONS = [DIRECTION_FORWARD, DIRECTION_REVERSE]

# Command bytes (see README for sources).
CMD_EFFECT_VOLUME = 0x44
CMD_SPEED = 0x45
CMD_DIRECTION = 0x46
CMD_BELL = 0x47
CMD_HORN = 0x48
CMD_DISCONNECT = 0x4B
CMD_MASTER_VOLUME = 0x4C
CMD_SPEECH = 0x4D
CMD_SMOKE = 0x50
CMD_LIGHTS = 0x51

# After an unexpected drop, retry this often, for this long.
RECONNECT_INTERVAL_SECONDS = 5
RECONNECT_WINDOW_SECONDS = 180

# Highest announcement number offered (0 = random). See docs/SOUNDS.md.
MAX_ANNOUNCEMENT_LINE = 20

# Momentum: seconds to go from stopped to full speed (and back).
MOMENTUM_OFF = "off"
MOMENTUM_SECONDS = {"off": 0, "low": 5, "medium": 10, "high": 20}
MOMENTUM_LEVELS = list(MOMENTUM_SECONDS)
