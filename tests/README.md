# Tests

Run from the repository root:

    pip install -r requirements-dev.txt     # or: mamba install pyserial pytest
    pytest

No hardware is needed. `fake_ftc200.py` simulates the FTC-200 at the protocol level (Moxtek
Programmer's Manual TUB-MAN-1003 Rev A) and replaces `serial.Serial` during tests.
Comments in it mark each assumption the manual does not settle (`ASSUMPTION`) and each place
where it follows observed hardware rather than the manual (`HARDWARE`).

| File | Covers |
|---|---|
| `test_protocol.py` | checksum, framing, whole/decimal split |
| `test_commands.py` | exact request bytes and reply decoding for every implemented command |
| `test_errors.py` | device errors, timeouts, corrupt replies, stale bytes |
| `test_gui.py` | `moxtek_control.py` against the simulator (skipped if Tk has no display) |
| `test_hardware.py` | read-only checks against a real controller |

Known bugs are covered by tests marked `xfail(strict=True)`. Each one's reason describes the
bug. When a bug is fixed, its test passes, pytest reports that pass as a failure (XPASS),
and the marker must be removed in the same change.

## Hardware tests

    pytest --ftc200-port=/dev/cu.usbserial-XXXX -m hardware -s

These send **read-only** commands only: no Set commands, no HV changes, no EEPROM writes. The
controller switches to remote mode while they run. At the end they send Clear Remote Status
(0x5E), which hands control back to the front panel and changes nothing else.
