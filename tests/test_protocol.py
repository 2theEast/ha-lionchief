"""Packet format matches the published captures."""

import pytest

from custom_components.lionchief.train import build_command


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        # Each packet: 00, command, args, checksum; command+args+checksum = 0 mod 256.
        ((0x48, 0x01), "004801b7"),  # horn on
        ((0x48, 0x00), "004800b8"),  # horn off
        ((0x47, 0x01), "004701b8"),  # bell on
        ((0x45, 0x1F), "00451f9c"),  # full speed
        ((0x45, 0x00), "004500bb"),  # stop
        ((0x46, 0x02), "004602b8"),  # reverse
        ((0x4C, 0x02), "004c02b2"),  # master volume 2 of 7
        ((0x4B, 0x00, 0x00), "004b0000b5"),  # disconnect
        ((0x4D, 0x00, 0x00), "004d0000b3"),  # announcement
    ],
)
def test_build_command(args, expected) -> None:
    """Checksums match the reference implementation."""
    assert build_command(*args).hex() == expected


def test_checksum_rule() -> None:
    """Payload plus checksum always sums to 0 mod 256."""
    for cmd in range(0x40, 0x60):
        for arg in range(256):
            pkt = build_command(cmd, arg)
            assert sum(pkt[1:]) % 256 == 0


def test_rejects_bad_byte() -> None:
    """Values outside a byte are refused."""
    with pytest.raises(ValueError):
        build_command(0x45, 256)
