import pytest

import FTC200
from fake_ftc200 import FakeSerial, SimulatedFTC200

PORT = "/dev/fake-ftc200"


def pytest_addoption(parser):
    parser.addoption(
        "--ftc200-port", default=None,
        help="Serial port of a real FTC-200. Enables tests marked 'hardware' "
             "(read-only commands only).")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--ftc200-port"):
        return
    skip = pytest.mark.skip(reason="needs --ftc200-port (real hardware)")
    for item in items:
        if "hardware" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def sim():
    """The simulated controller behind the fake serial port."""
    return SimulatedFTC200()


@pytest.fixture
def ports(monkeypatch, sim):
    """Replace serial.Serial as FTC200.py sees it; returns the list of opened ports."""
    opened = []

    def factory(port, **kwargs):
        p = FakeSerial(sim, port, **kwargs)
        opened.append(p)
        return p

    monkeypatch.setattr(FTC200.serial, "Serial", factory)
    return opened


@pytest.fixture
def ftc(ports):
    """An FTC200 instance connected to the simulator."""
    return FTC200.FTC200(PORT)


@pytest.fixture
def port(ftc, ports):
    """The FakeSerial instance used by `ftc`."""
    return ports[-1]
