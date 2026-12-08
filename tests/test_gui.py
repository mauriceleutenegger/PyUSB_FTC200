"""moxtek_control.py driven against the simulator.

The Tk mainloop never runs: `after` is intercepted, so scheduled callbacks are
recorded rather than run, and tests call the handlers directly. These tests are
skipped where Tk cannot open a display.
"""
import tkinter as tk

import pytest

import moxtek_control
from conftest import PORT


class FakePortInfo:
    def __init__(self, device, vid):
        self.device, self.vid = device, vid


@pytest.fixture
def scheduled(monkeypatch):
    """Record (delay, callback) for every Tk `after` call instead of scheduling it."""
    calls = []
    monkeypatch.setattr(tk.Misc, "after",
                        lambda self, ms, func=None, *a: calls.append((ms, func)) or "id")
    return calls


@pytest.fixture
def gui(ports, scheduled, monkeypatch):
    monkeypatch.setattr(moxtek_control.list_ports, "comports",
                        lambda: [FakePortInfo(PORT, 0x0403)])
    try:
        root = tk.Tk()
    except tk.TclError as e:
        pytest.skip("no display for Tk: %s" % e)
    root.withdraw()
    app = moxtek_control.moxtek_control_GUI(root)
    yield app
    root.destroy()


@pytest.fixture
def connected(gui):
    gui.Connect()
    assert gui.IsConnected
    return gui


def led(app, canvas, item):
    return getattr(app, canvas).itemcget(getattr(app, item), "fill")


def test_guess_device(gui):
    assert gui.device == PORT
    assert gui.DeviceEntry.get() == PORT


@pytest.mark.parametrize("ports_found, device, error", [
    ([], "null", "Can't find device"),
    ([("/dev/ttyUSB1", 0x0403), ("/dev/ttyUSB0", 0x0403)], "/dev/ttyUSB0",
     "More than one device, using first one as guess"),
    ([("/dev/ttyS0", None), ("COM4", 0x0403)], "COM4", "N/A"),  # non-USB port ignored
])
def test_guess_device_cases(gui, monkeypatch, ports_found, device, error):
    monkeypatch.setattr(moxtek_control.list_ports, "comports",
                        lambda: [FakePortInfo(d, v) for d, v in ports_found])
    gui.device, gui.ErrorText = "null", "N/A"
    gui.GuessDevice()
    assert (gui.device, gui.ErrorText) == (device, error)


def test_connect_shows_status(connected, sim):
    app = connected
    assert app.HVVar.get() == "25.3 kV"
    assert app.EmissionCurrentVar.get() == "123.4 μA"
    assert app.MinMaxHVVar.get() == "10 - 50 kV"
    assert app.MinMaxIemVar.get() == "0 - 200 μA"
    assert "A1234" in app.SerialNumberVar.get()


def test_set_hv(connected, sim):
    connected.HVEntry.delete(0, "end")
    connected.HVEntry.insert(0, "30.5")
    connected.SetHV()
    assert sim.voltage_setpoint == (30, 5)


def test_set_emission_current(connected, sim):
    connected.EmissionCurrentEntry.delete(0, "end")
    connected.EmissionCurrentEntry.insert(0, "50.2")
    connected.SetEmissionCurrent()
    assert sim.emission_setpoint == (50, 2)


def test_toggle_hv_switches_device(connected, sim):
    connected.ToggleHV()
    assert sim.hv_on is True
    connected.ToggleHV()
    assert sim.hv_on is False


def test_toggle_hv_requires_connection(gui, sim):
    gui.ToggleHV()
    assert gui.ErrorText == "Not connected"
    assert sim.hv_on is False


def test_toggle_hv_reports_no_error(connected, sim):
    connected.ToggleHV()
    assert connected.ErrorText == "N/A"
    assert connected.HVVar.get() == "25.3 kV"


def test_toggle_hv_error_is_displayed(connected, sim):
    sim.next_status = 7
    connected.ToggleHV()
    assert connected.Error_Var.get() == "Most recent error: Error turning on HV"


def test_connect_status_error_is_displayed(gui, sim):
    sim.next_status = 7
    gui.Connect()
    assert gui.Error_Var.get() == "Most recent error: Error getting status update"
    assert gui.MinMaxHVVar.get() == "10 - 50 kV"  # values that were read are shown


def test_out_of_range_hv_is_reported(connected, sim):
    connected.HVEntry.delete(0, "end")
    connected.HVEntry.insert(0, "99")
    connected.SetHV()
    assert connected.Error_Var.get().startswith("Most recent error: Error setting HV to 99.0 kV")
    assert connected.HVVar.get() == "25.3 kV"


def test_invalid_number_is_reported(connected, sim):
    connected.EmissionCurrentEntry.delete(0, "end")
    connected.EmissionCurrentEntry.insert(0, "abc")
    connected.SetEmissionCurrent()
    assert "Invalid emission current value" in connected.ErrorText
    assert sim.received[-1][1] != 0x55


def test_set_hv_when_not_connected(gui):
    gui.SetHV()
    assert gui.ErrorText == "Not connected"


def test_setpoint_display_updates(connected, sim):
    connected.HVEntry.delete(0, "end")
    connected.HVEntry.insert(0, "30.5")
    connected.SetHV()
    assert connected.HVVar.get() == "30.5 kV"


def test_single_polling_loop(gui, scheduled):
    loops = [f for _, f in scheduled if f == gui.UpdateStatus]
    assert len(loops) == 1


def test_polling_survives_comms_timeout(connected, sim, scheduled):
    scheduled.clear()
    sim.no_reply = True
    connected.UpdateStatus()
    assert [f for _, f in scheduled if f == connected.UpdateStatus]


def test_polling_survives_exception(connected, scheduled, monkeypatch):
    def broken():
        raise IOError("simulated failure")
    monkeypatch.setattr(connected.ftc, "UpdateStatus", broken)
    scheduled.clear()
    connected.UpdateStatus()
    assert [f for _, f in scheduled if f == connected.UpdateStatus]
    assert "simulated failure" in connected.Error_Var.get()


def test_hv_led_follows_device(connected, sim):
    connected.UpdateStatus()
    off_colour = led(connected, "HVStatusCanvas", "HVStatusLED")
    sim.hv_on = True  # e.g. switched by something other than this GUI
    connected.UpdateStatus()
    assert connected.ftc.HighVoltageState is True
    assert led(connected, "HVStatusCanvas", "HVStatusLED") != off_colour


def test_interlock_led_follows_device(connected, sim):
    connected.UpdateStatus()
    assert led(connected, "InterlockStatusCanvas", "InterlockStatusLED") == "green"
    sim.interlock_closed = False
    connected.UpdateStatus()  # one poll is enough
    assert led(connected, "InterlockStatusCanvas", "InterlockStatusLED") == "red"


def test_hv_led_red_when_on(connected, sim):
    connected.ToggleHV()
    connected.UpdateStatus()
    assert led(connected, "HVStatusCanvas", "HVStatusLED") == "red"


def test_hv_led_green_when_off(connected, sim):
    connected.UpdateStatus()
    assert led(connected, "HVStatusCanvas", "HVStatusLED") == "green"


def test_hv_led_grey_when_not_connected(gui):
    gui.UpdateStatus()
    assert led(gui, "HVStatusCanvas", "HVStatusLED") == "grey"


def test_interlock_led_grey_when_not_connected(gui):
    gui.UpdateStatus()
    assert led(gui, "InterlockStatusCanvas", "InterlockStatusLED") == "grey"


def test_leds_grey_after_disconnect(connected):
    connected.UpdateStatus()
    connected.Disconnect()
    connected.UpdateStatus()
    assert led(connected, "HVStatusCanvas", "HVStatusLED") == "grey"
    assert led(connected, "InterlockStatusCanvas", "InterlockStatusLED") == "grey"


def test_disconnect_turns_hv_off_and_releases_front_panel(connected, sim, ports):
    connected.ToggleHV()
    assert sim.hv_on
    connected.Disconnect()
    assert sim.hv_on is False
    assert sim.received[-1][1] == 0x5E
    assert sim.remote is False
    assert not ports[-1].is_open
    assert connected.IsConnected is False


def test_disconnect_with_hv_off(connected, sim, ports):
    assert connected.Disconnect() == 0
    assert [r[1] for r in sim.received[-2:]] == [0x5A, 0x5E]
    assert not ports[-1].is_open


def test_disconnect_reports_failure_but_still_closes(connected, sim, ports):
    sim.next_status = 9  # HV-off command fails
    assert connected.Disconnect() == 1
    assert "could not turn HV off" in connected.Error_Var.get()
    assert sim.received[-1][1] == 0x5E  # still released the front panel
    assert not ports[-1].is_open
    assert connected.IsConnected is False


def test_disconnect_when_never_connected(gui):
    assert gui.Disconnect() == 0


def test_quit_turns_hv_off_then_exits(connected, sim, ports, monkeypatch):
    exited = []
    monkeypatch.setattr(connected.master, "quit", lambda: exited.append(True))
    connected.ToggleHV()
    assert sim.hv_on
    connected.Quit()
    assert sim.hv_on is False and sim.remote is False
    assert not ports[-1].is_open
    assert exited == [True]


def test_window_close_runs_quit(gui):
    assert gui.master.protocol("WM_DELETE_WINDOW") != ""
