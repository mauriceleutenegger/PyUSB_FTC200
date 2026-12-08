"""Each implemented command: exact request bytes (PM pp. 4-8) and reply decoding."""
import pytest

import FTC200

from fake_ftc200 import frame


def test_serial_port_settings(ftc, port):
    # UM p. 5: RS-232, 9600 baud. Parity/stop bits undocumented: pyserial default 8N1.
    assert port.port == "/dev/fake-ftc200"
    assert port.baudrate == 9600
    assert port.kwargs == {}


# (method, request frame, attribute, expected value)
GETTERS = [
    ("GetSerialNumber", frame(0x43), "SerialNumber", "A1234"),
    ("GetFirmwareVersion", frame(0x44), "FirmwareVersion", "1.05"),
    ("GetMinimumHV", frame(0x48), "MinimumHV", 10),
    ("GetMaximumVoltage", frame(0x4A), "MaximumVoltage", 50),
    ("GetVoltageSetpoint", frame(0x4E), "VoltageSetpoint", 25.3),
    ("GetMinimumEmissionCurrent", frame(0x50), "MinimumEmissionCurrent", 0),
    ("GetMaximumEmissionCurrent", frame(0x52), "MaximumEmissionCurrent", 200),
    ("GetControlVoltageForEmissionCurrent", frame(0x54), "ControlVoltageValue", 500),
    ("GetEmissionCurrentSetpoint", frame(0x56), "EmissionCurrentSetpoint", 123.4),
    ("GetInterlockStatus", frame(0x59), "InterlockStatus", True),
    ("GetHighVoltageState", frame(0x5B), "HighVoltageState", False),
    ("GetTubeTypePreset", frame(0x46), "TubeTypePreset", 1),
    ("GetControlVoltageForVoltage", frame(0x4C), "ControlVoltageForVoltageValue", 125),
    ("GetHighVoltageRestoreOnPowerUp", frame(0x5D), "HighVoltageRestoreOnPowerUp", False),
    ("GetPSInputVoltage", frame(0x63), "PSInputVoltage", 12),
]


@pytest.mark.parametrize("method, sent, attribute, expected", GETTERS,
                         ids=[g[0] for g in GETTERS])
def test_getter(ftc, sim, method, sent, attribute, expected):
    assert getattr(ftc, method)() == 0
    assert sim.received == [sent]
    assert getattr(ftc, attribute) == pytest.approx(expected)


def test_get_commands_are_four_bytes():
    # Every Get sends NUM_BYTES = 1 (checksum only): ESC, cmd, 0x01, chk.
    for _, request, _, _ in GETTERS:
        assert len(request) == 4 and request[2] == 1


def test_scale_factors_are_two_bytes(ftc, sim):
    # Seen on hardware: 0x4C -> 00 7D, 0x54 -> 01 F4 (units of 0.1 kV/V, 0.1 uA/V)
    assert ftc.GetControlVoltageForVoltage() == 0
    assert ftc.GetControlVoltageForEmissionCurrent() == 0
    assert ftc.VoltageScaleFactor == pytest.approx(12.5)
    assert ftc.EmissionCurrentScaleFactor == pytest.approx(50.0)


def test_scale_factors_in_status(ftc, capsys):
    ftc.UpdateStatusFull()
    ftc.PrintStatus()
    out = capsys.readouterr().out
    assert "Voltage scale factor:\t12.5 kV/V" in out
    assert "Emission current scale factor:\t50.0 uA/V" in out


def test_voltage_setpoint_parts(ftc, sim):
    sim.voltage_setpoint = (41, 7)
    ftc.GetVoltageSetpoint()
    assert (ftc.VoltageSetpointWhole, ftc.VoltageSetpointDecimal) == (41, 7)
    assert ftc.VoltageSetpoint == pytest.approx(41.7)


def test_emission_setpoint_uses_two_byte_whole_part(ftc, sim):
    sim.emission_setpoint = (0x012C, 5)  # 300.5 uA, high byte non-zero
    ftc.GetEmissionCurrentSetpoint()
    assert ftc.EmissionCurrentSetpointWhole == 300
    assert ftc.EmissionCurrentSetpoint == pytest.approx(300.5)


def test_emission_limits_use_two_bytes(ftc, sim):
    sim.minimum_emission_current = 0x0102
    sim.maximum_emission_current = 0x0304
    ftc.GetMinimumEmissionCurrent()
    ftc.GetMaximumEmissionCurrent()
    assert (ftc.MinimumEmissionCurrent, ftc.MaximumEmissionCurrent) == (258, 772)


def test_monitored_values_hv_off(ftc):
    assert ftc.GetMonitoredVoltage() == 0
    assert ftc.GetMonitoredEmissionCurrent() == 0
    assert ftc.MonitoredVoltage == 0
    assert ftc.MonitoredEmissionCurrent == 0


def test_monitored_values_hv_on(ftc, sim):
    sim.hv_on = True
    sim.voltage_setpoint = (12, 3)
    sim.emission_setpoint = (0x0100, 9)
    ftc.GetMonitoredVoltage()
    ftc.GetMonitoredEmissionCurrent()
    assert sim.received == [frame(0x57), frame(0x58)]
    assert (ftc.MonitoredVoltageWhole, ftc.MonitoredVoltageDecimal) == (12, 3)
    assert ftc.MonitoredVoltage == pytest.approx(12.3)
    assert (ftc.MonitoredEmissionCurrentWhole,
            ftc.MonitoredEmissionCurrentDecimal) == (256, 9)
    assert ftc.MonitoredEmissionCurrent == pytest.approx(256.9)


def test_tube_type_preset(ftc, sim):
    sim.tube_preset = 7
    assert ftc.GetTubeTypePreset() == 0
    assert ftc.TubeTypePreset == 7


def test_hv_restore_on_power_up_enabled(ftc, sim):
    sim.hv_restore = True
    assert ftc.GetHighVoltageRestoreOnPowerUp() == 0
    assert ftc.HighVoltageRestoreOnPowerUp is True


@pytest.mark.parametrize("address", [0, 0x42, 255])
def test_read_eeprom(ftc, sim, address):
    sim.eeprom[address] = 0xA5
    assert ftc.ReadEEProm(address) == 0
    assert sim.received == [frame(0x61, address)]
    assert (ftc.EEPromAddress, ftc.EEPromData) == (address, 0xA5)


@pytest.mark.parametrize("address", [-1, 256])
def test_read_eeprom_bad_address_not_sent(ftc, sim, address):
    assert ftc.ReadEEProm(address) == 1
    assert sim.received == []


def test_read_eeprom_wrong_address_echo(ftc, sim, monkeypatch):
    real = sim._execute
    monkeypatch.setattr(sim, "_execute",
                        lambda c, d: bytes([d[0] + 1, 0]) if c == 0x61 else real(c, d))
    assert ftc.ReadEEProm(3) == 1
    assert ftc.EEPromData is None


def test_interlock_open(ftc, sim):
    sim.interlock_closed = False
    ftc.GetInterlockStatus()
    assert ftc.InterlockStatus is False


# -- setters --------------------------------------------------------------

@pytest.fixture
def limits(ftc, sim):
    """Read the limits that the Set methods check against, then clear the log."""
    ftc.GetMinimumHV()
    ftc.GetMaximumVoltage()
    ftc.GetMinimumEmissionCurrent()
    ftc.GetMaximumEmissionCurrent()
    sim.received.clear()


@pytest.mark.parametrize("kv, whole, dec", [(10, 10, 0), (25.3, 25, 3), (49.9, 49, 9),
                                            (50.0, 50, 0)])
def test_set_voltage_setpoint(ftc, sim, limits, kv, whole, dec):
    assert ftc.SetVoltageSetpoint(kv) == 0
    assert sim.received == [frame(0x4D, whole, dec)]
    assert sim.voltage_setpoint == (whole, dec)
    assert ftc.VoltageSetpoint == pytest.approx(kv)


@pytest.mark.parametrize("ua, hi, lo, dec", [(0, 0, 0, 0), (123.4, 0, 123, 4),
                                             (199.9, 0, 199, 9)])
def test_set_emission_current_setpoint(ftc, sim, limits, ua, hi, lo, dec):
    assert ftc.SetEmissionCurrentSetpoint(ua) == 0
    assert sim.received == [frame(0x55, hi, lo, dec)]
    assert ftc.EmissionCurrentSetpoint == pytest.approx(ua)


def test_set_emission_current_above_255(ftc, sim, limits):
    sim.maximum_emission_current = 1000
    ftc.GetMaximumEmissionCurrent()
    sim.received.clear()
    assert ftc.SetEmissionCurrentSetpoint(300.5) == 0
    assert sim.received == [frame(0x55, 0x01, 0x2C, 5)]


@pytest.mark.parametrize("method, value", [("SetVoltageSetpoint", 9.9),
                                           ("SetVoltageSetpoint", 50.1),
                                           ("SetEmissionCurrentSetpoint", -0.1),
                                           ("SetEmissionCurrentSetpoint", 200.1)])
def test_setpoint_out_of_range_is_refused_without_sending(ftc, sim, limits, method, value):
    assert getattr(ftc, method)(value) == 1
    assert sim.received == []


@pytest.mark.parametrize("state, byte", [(True, 1), (False, 0)])
def test_set_high_voltage_state(ftc, sim, state, byte):
    sim.hv_on = not state
    assert ftc.SetHighVoltageState(state) == 0
    assert sim.received == [frame(0x5A, byte)]
    assert sim.hv_on is state
    assert ftc.HighVoltageState is state


def test_hv_state_follows_device_echo(ftc, sim):
    # The library stores the state the controller reports, not the one requested.
    sim.interlock_closed = False
    assert ftc.SetHighVoltageState(True) == 0
    assert ftc.HighVoltageState is False


def test_clear_remote_status(ftc, sim):
    ftc.GetHighVoltageState()
    assert sim.remote is True
    assert ftc.ClearRemoteStatus() == 0
    assert sim.received[-1] == frame(0x5E)
    assert sim.remote is False


def test_clear_remote_status_error(ftc, sim):
    sim.next_status = 1
    assert ftc.ClearRemoteStatus() == 1


def test_update_status_full_reads_everything(ftc, sim):
    ftc.UpdateStatusFull()
    assert [r[1] for r in sim.received] == [0x43, 0x44, 0x48, 0x4A, 0x4C, 0x4E, 0x50, 0x52,
                                             0x54, 0x56, 0x57, 0x58, 0x59, 0x5B]
    ftc.PrintStatus()  # all values present, must not raise


def test_update_status_reads_monitors(ftc, sim):
    ftc.UpdateStatus()
    assert [r[1] for r in sim.received][:2] == [0x57, 0x58]


def test_clear_error_flushes_buffers(ftc, port):
    port.inject_rx(b"\x00\x01")
    ftc.ClearError()
    assert port.in_waiting == 0


def test_context_manager_closes_port(ports, sim):
    with FTC200.FTC200("/dev/fake-ftc200") as ftc:
        assert ftc.GetMinimumHV() == 0
        assert ports[-1].is_open
    assert not ports[-1].is_open


def test_context_manager_closes_on_exception_and_reraises(ports, sim):
    with pytest.raises(RuntimeError):
        with FTC200.FTC200("/dev/fake-ftc200"):
            raise RuntimeError("boom")
    assert not ports[-1].is_open


def test_context_manager_leaves_hv_alone(ports, sim):
    with FTC200.FTC200("/dev/fake-ftc200") as ftc:
        ftc.SetHighVoltageState(True)
    assert sim.hv_on is True
