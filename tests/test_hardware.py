"""Hardware-in-the-loop tests: READ-ONLY commands only.

Skipped unless pytest is run with --ftc200-port=<device>. Nothing in this file may
send a Set command, change HV state, or write EEPROM / serial number / presets.
The only non-query command is Clear Remote Status (0x5E) at teardown, which
returns the controller to front-panel control.
See the hardware rules in the project notes before adding anything here.
"""
import time

import pytest

import FTC200
from fake_ftc200 import frame

pytestmark = pytest.mark.hardware

READ_ONLY = {0x43, 0x44, 0x46, 0x48, 0x4A, 0x4C, 0x4E, 0x50, 0x52, 0x54, 0x56,
             0x57, 0x58, 0x59, 0x5B, 0x5D, 0x63}


@pytest.fixture(scope="module")
def hw(request):
    ftc = FTC200.FTC200(request.config.getoption("--ftc200-port"), debug=True)
    yield ftc
    ftc.ClearRemoteStatus()  # hand control back to the front panel
    ftc.disconnect()


def raw_query(ftc, command, wait=0.5):
    """Send a read-only command and return every byte received within `wait` s."""
    assert command in READ_ONLY
    port = ftc.serial_connection
    port.reset_input_buffer()
    port.write(frame(command))
    time.sleep(wait)
    return port.read(port.in_waiting)


def test_identity(hw):
    assert hw.GetSerialNumber() == 0
    assert hw.GetFirmwareVersion() == 0
    print("serial", hw.SerialNumber, "firmware", hw.FirmwareVersion)


def test_full_status_read(hw):
    hw.UpdateStatusFull()
    hw.PrintStatus()
    assert 0 < hw.MinimumHV < hw.MaximumVoltage <= 50
    assert 0 <= hw.MinimumEmissionCurrent < hw.MaximumEmissionCurrent <= 200
    assert hw.MinimumHV <= hw.VoltageSetpoint <= hw.MaximumVoltage


@pytest.mark.parametrize("command", [0x4C, 0x54])
def test_control_voltage_reply_length(hw, command):
    """The manual says NUM_BYTES = 3; the controller sends 4 (a 2-byte scale factor)."""
    reply = raw_query(hw, command)
    print("0x%02X reply: %s" % (command, reply.hex(" ")))
    assert reply[:2] == bytes([0x1B, command])
    assert reply[2] == 4
    assert len(reply) == 7


def test_scale_factors(hw):
    assert hw.GetControlVoltageForVoltage() == 0
    assert hw.GetControlVoltageForEmissionCurrent() == 0
    print("scale factors: %.1f kV/V, %.1f uA/V"
          % (hw.VoltageScaleFactor, hw.EmissionCurrentScaleFactor))
    # full scale (maximum limits) must be reachable within the 0-5 V control range
    hw.UpdateStatusFull()
    assert hw.MaximumVoltage / hw.VoltageScaleFactor <= 5
    assert hw.MaximumEmissionCurrent / hw.EmissionCurrentScaleFactor <= 5


def test_tube_type_preset(hw):
    assert hw.GetTubeTypePreset() == 0
    print("tube type preset", hw.TubeTypePreset)
    assert 1 <= hw.TubeTypePreset <= 8


def test_hv_restore_on_power_up(hw):
    assert hw.GetHighVoltageRestoreOnPowerUp() == 0
    print("HV restore on power up:", hw.HighVoltageRestoreOnPowerUp)


def test_read_eeprom(hw):
    values = []
    for address in range(16):
        assert hw.ReadEEProm(address) == 0
        values.append(hw.EEPromData)
    print("EEPROM 0x00-0x0F:", bytes(values).hex(" "))


def test_ps_input_voltage(hw):
    assert hw.GetPSInputVoltage() == 0
    print("PS input voltage:", hw.PSInputVoltage, "V")
    assert 7 <= hw.PSInputVoltage <= 14
