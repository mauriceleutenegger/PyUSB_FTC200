"""Error paths. Tests marked xfail document known bugs.

They are strict: when a bug is fixed the test starts passing, pytest reports
XPASS as a failure, and the xfail marker must be removed in the same change.
"""
import pytest

import FTC200
from fake_ftc200 import frame


def test_device_status_error_is_returned(ftc, sim):
    sim.next_status = 5
    assert ftc.GetMinimumHV() == 5
    assert ftc.MinimumHV is None


def test_device_status_error_on_set_hv(ftc, sim):
    sim.next_status = 2
    assert ftc.SetHighVoltageState(True) == 2
    assert ftc.HighVoltageState is None


def test_no_reply_returns_error(ftc, sim):
    sim.no_reply = True
    assert ftc.GetMinimumHV() == 1


def test_short_reply_returns_error(ftc, sim):
    sim.truncate_reply_to = 4
    assert ftc.GetVoltageSetpoint() == 1


def test_bad_checksum_is_rejected(ftc, sim):
    sim.corrupt_checksum = True
    assert ftc.GetMaximumVoltage() != 0
    assert ftc.MaximumVoltage is None


def test_wrong_command_echo_is_rejected(ftc, sim):
    sim.wrong_command_echo = True
    assert ftc.GetMaximumVoltage() != 0
    assert ftc.MaximumVoltage is None


def test_bad_start_byte_is_rejected(ftc, sim):
    sim.corrupt_start_byte = True
    assert ftc.GetMaximumVoltage() != 0
    assert ftc.MaximumVoltage is None


def test_recovers_from_stale_bytes(ftc, sim, port):
    port.inject_rx(frame(0x48, 0, 99))  # e.g. a late reply to an earlier timeout
    assert ftc.GetMaximumVoltage() == 0
    assert ftc.MaximumVoltage == 50


def test_set_voltage_before_limits_read(ftc, sim):
    assert ftc.SetVoltageSetpoint(20.0) == 0
    assert sim.voltage_setpoint == (20, 0)


def test_set_emission_before_limits_read(ftc, sim):
    assert ftc.SetEmissionCurrentSetpoint(20.0) == 0
    assert sim.emission_setpoint == (20, 0)


def test_set_voltage_out_of_range_before_limits_read(ftc, sim):
    assert ftc.SetVoltageSetpoint(60.0) == 1
    assert sim.voltage_setpoint == (25, 3)


def test_set_voltage_when_limit_read_fails(ftc, sim):
    sim.next_status = 4
    assert ftc.SetVoltageSetpoint(20.0) == 4
    assert [r[1] for r in sim.received] == [0x4A]  # no 0x4D sent


def test_update_status_full_reports_failure(ftc, sim):
    sim.next_status = 3  # first command (GetSerialNumber) fails
    assert ftc.UpdateStatusFull() == 3
    assert ftc.SerialNumber is None
    assert ftc.MaximumVoltage == 50  # later reads still happen


def test_update_status_full_success(ftc):
    assert ftc.UpdateStatusFull() == 0


def test_update_status_reports_failure(ftc, sim):
    sim.no_reply = True
    assert ftc.UpdateStatus() == 1


def test_print_status_before_any_read(ftc, capsys):
    ftc.PrintStatus()
    out = capsys.readouterr().out
    assert "Interlock status:\tunknown" in out
    assert "Voltage setpoint:\tunknown kV" in out
    assert "Maximum HV:\tunknown kV" in out


def test_print_status_shows_limit_units(ftc, capsys):
    ftc.UpdateStatusFull()
    ftc.PrintStatus()
    out = capsys.readouterr().out
    assert "Maximum HV:\t50 kV" in out
    assert "Minimum emission current:\t0 uA" in out
    assert "Maximum emission current:\t200 uA" in out


def test_update_status_polls_hv_and_interlock(ftc, sim):
    ftc.UpdateStatusFull()
    sim.hv_on = True
    sim.interlock_closed = False
    ftc.UpdateStatus()
    assert ftc.HighVoltageState is True
    assert ftc.InterlockStatus is False


def test_disconnect_closes_port(ftc, port):
    assert ftc.disconnect() == 0
    assert not port.is_open
    assert ftc.disconnect() == 0  # second call is harmless


def test_junk_before_start_byte_is_skipped(ftc, sim, port, monkeypatch):
    # Bytes arriving after the input buffer is flushed, ahead of the reply.
    real_write = port.write
    def write_then_junk(data):
        n = real_write(data)
        port._rx[:0] = b"\x00\xff"
        return n
    monkeypatch.setattr(port, "write", write_then_junk)
    assert ftc.GetMaximumVoltage() == 0
    assert ftc.MaximumVoltage == 50


def test_control_voltage_reply_as_documented_is_an_error(ftc, sim):
    # If the controller replies with the manual's 3-byte format, the call
    # must fail cleanly rather than decode garbage.
    sim.voltage_scale = (0x7D,)
    assert ftc.GetControlVoltageForVoltage() == 1
    assert ftc.ControlVoltageForVoltageValue is None
    assert ftc.GetMaximumVoltage() == 0  # and the next command still works


def test_timeout_does_not_busy_wait(ftc, sim, port):
    sim.no_reply = True
    assert ftc.GetMinimumHV() == 1
    assert port.read_calls <= 3  # blocking reads, not a tight polling loop
    # (the old in_waiting polling loop made thousands of calls in 0.2 s)


def test_timeout_message_only_in_debug_mode(ftc, sim, capsys):
    sim.no_reply = True
    ftc.GetMinimumHV()
    assert "timed out" not in capsys.readouterr().out
    ftc.debug = True
    sim.no_reply = True
    ftc.GetMinimumHV()
    assert "Reading timed out" in capsys.readouterr().out


def test_failed_open_raises(monkeypatch):
    def refuse(*args, **kwargs):
        raise FTC200.serial.SerialException("no such port")
    monkeypatch.setattr(FTC200.serial, "Serial", refuse)
    with pytest.raises(FTC200.serial.SerialException):
        FTC200.FTC200("/dev/none")


def test_del_after_failed_open():
    half_built = FTC200.FTC200.__new__(FTC200.FTC200)  # __init__ raised before the port
    half_built.__del__()
