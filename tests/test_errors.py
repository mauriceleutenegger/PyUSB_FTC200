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


@pytest.mark.xfail(strict=True, raises=TypeError,
                   reason="range check uses limits that are still None")
def test_set_voltage_before_limits_read(ftc, sim):
    assert ftc.SetVoltageSetpoint(20.0) == 0
    assert sim.voltage_setpoint == (20, 0)


@pytest.mark.xfail(strict=True, raises=TypeError,
                   reason="range check uses limits that are still None")
def test_set_emission_before_limits_read(ftc, sim):
    assert ftc.SetEmissionCurrentSetpoint(20.0) == 0


@pytest.mark.xfail(strict=True, reason="UpdateStatusFull ignores errors")
def test_update_status_full_reports_failure(ftc, sim):
    sim.next_status = 3  # first command (GetSerialNumber) fails
    assert ftc.UpdateStatusFull()


@pytest.mark.xfail(strict=True, raises=TypeError,
                   reason="PrintStatus fails on values never read")
def test_print_status_before_any_read(ftc):
    ftc.PrintStatus()


@pytest.mark.xfail(strict=True, reason="UpdateStatus does not poll HV state or interlock")
def test_update_status_polls_hv_and_interlock(ftc, sim):
    ftc.UpdateStatusFull()
    sim.hv_on = True
    sim.interlock_closed = False
    ftc.UpdateStatus()
    assert ftc.HighVoltageState is True
    assert ftc.InterlockStatus is False


@pytest.mark.xfail(strict=True, raises=AttributeError,
                   reason="no disconnect() method")
def test_disconnect_closes_port(ftc, port):
    ftc.disconnect()
    assert not port.is_open


@pytest.mark.filterwarnings("ignore::pytest.PytestUnraisableExceptionWarning")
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


@pytest.mark.filterwarnings("ignore::pytest.PytestUnraisableExceptionWarning")
@pytest.mark.xfail(strict=True, raises=AttributeError,
                   reason="__del__ fails when the port never opened")
def test_del_after_failed_open():
    half_built = FTC200.FTC200.__new__(FTC200.FTC200)  # __init__ raised before the port
    try:
        half_built.__del__()
    finally:
        # stop the garbage collector hitting the same error after the test
        half_built.serial_connection = type("Closed", (), {"close": lambda self: None})()
