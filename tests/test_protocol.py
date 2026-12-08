"""Pure helper functions: checksum, framing, whole/decimal split (PM p. 4)."""
import pytest

import FTC200


def test_checksum_is_xor_of_all_bytes():
    assert FTC200.CalculateChecksum(bytearray([0x43, 0x01])) == 0x42
    assert FTC200.CalculateChecksum(bytearray([0x4D, 0x03, 25, 3])) == 0x4D ^ 0x03 ^ 25 ^ 3


def test_prepare_command_adds_esc_and_checksum():
    # Get serial number, hand-computed: 1B 43 01 (43^01=42)
    assert FTC200.PrepareCommand(bytearray([0x43, 0x01])) == bytes.fromhex("1b430142")
    # Set HV on: 1B 5A 02 01 (5A^02^01=59)
    assert FTC200.PrepareCommand(bytearray([0x5A, 0x02, 0x01])) == bytes.fromhex("1b5a020159")


def test_prepare_command_checksum_excludes_esc():
    framed = FTC200.PrepareCommand(bytearray([0x44, 0x01]))
    assert framed[0] == 0x1B
    assert framed[-1] == 0x44 ^ 0x01  # would be ^0x1B if ESC were included


def test_split_round_trips_every_tenth():
    # Every 0.1 step from 0 to 250.0 (covers both HV in kV and current in uA).
    wrong = []
    for tenths in range(0, 2501):
        value = float("%.1f" % (tenths / 10))
        if FTC200.SplitToWholeDecimal(value) != divmod(tenths, 10):
            wrong.append(value)
    assert wrong == []


def test_split_accepts_int():
    assert FTC200.SplitToWholeDecimal(30) == (30, 0)


@pytest.mark.xfail(strict=True, reason="truncates instead of rounding")
@pytest.mark.parametrize("value, expected", [(12.99, (13, 0)), (12.96, (13, 0)),
                                              (0.06, (0, 1))])
def test_split_rounds_to_nearest_tenth(value, expected):
    assert FTC200.SplitToWholeDecimal(value) == expected
