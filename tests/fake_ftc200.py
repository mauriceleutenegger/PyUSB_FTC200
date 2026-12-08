"""Simulated FTC-200 controller and a fake pyserial port for tests.

The protocol follows the Moxtek FTC-200 Programmer's Manual (TUB-MAN-1003 Rev A, pp. 4-8):

    [ESC=0x1B] [COMMAND] [NUM_BYTES] [DATA_1 .. DATA_N] [CHKSUM]

NUM_BYTES counts the data bytes plus the checksum. CHKSUM is the XOR of every byte after
ESC. Replies echo COMMAND, and their DATA_1 is a return status (0 = ok).

Where the manual is silent, the simulator makes an assumption and says so in a comment
marked ASSUMPTION. Where real hardware is known to differ from the manual, the simulator
follows the hardware and says so in a comment marked HARDWARE.

This module deliberately does not import FTC200.py: frames are built and checked here
independently, so tests do not just compare the library with itself.
"""

import time

ESC = 0x1B


def xor_checksum(data):
    c = 0
    for b in data:
        c ^= b
    return c


def frame(command, *data):
    """Build a complete frame: ESC, command, NUM_BYTES, data, checksum."""
    body = bytes([command, len(data) + 1, *data])
    return bytes([ESC]) + body + bytes([xor_checksum(body)])


# Number of DATA bytes (excluding checksum) each command carries in the request,
# per the Programmer's Manual. 0x53 is listed as NUM_BYTES = 2 in the manual but
# carries two data bytes. The internally consistent value (data + checksum) is used.
REQUEST_DATA_LEN = {
    0x42: 5, 0x43: 0, 0x44: 0, 0x45: 1, 0x46: 0, 0x47: 1, 0x48: 0, 0x49: 1,
    0x4A: 0, 0x4B: 2, 0x4C: 0, 0x4D: 2, 0x4E: 0, 0x4F: 2, 0x50: 0, 0x51: 2,
    0x52: 0, 0x53: 2, 0x54: 0, 0x55: 3, 0x56: 0, 0x57: 0, 0x58: 0, 0x59: 0,
    0x5A: 1, 0x5B: 0, 0x5C: 1, 0x5D: 0, 0x5E: 0, 0x60: 2, 0x61: 1, 0x62: 1,
    0x63: 0,
}


class SimulatedFTC200:
    """Protocol-level model of the controller's state and replies."""

    def __init__(self):
        self.serial_number = b"A1234"      # 5 ASCII bytes
        self.firmware_version = b"1.05"    # 4 ASCII bytes
        self.tube_preset = 1
        self.minimum_hv = 10               # kV
        self.maximum_voltage = 50          # kV
        self.voltage_scale = (0x00, 0x64)
        self.emission_scale = (0x00, 0x28)
        self.voltage_setpoint = (25, 3)    # 25.3 kV
        self.minimum_emission_current = 0  # uA
        self.maximum_emission_current = 200
        self.emission_setpoint = (123, 4)  # 123.4 uA
        self.interlock_closed = True
        self.hv_on = False
        self.hv_restore = False
        self.remote = False
        self.ps_input_voltage = 12
        self.eeprom = bytearray(256)

        # HARDWARE: FTC200.py:289 reads a 4-byte reply for 0x54 ("according to the
        # documentation this should be 3"), so the real unit returns an extra byte.
        # The manual's 3-byte reply is the alternative; to be confirmed on hardware.
        self.control_voltage_emission = (3, 0)
        # ASSUMPTION: 0x4C replies like 0x54 (2 data bytes), not as the manual says.
        self.control_voltage_voltage = (4, 0)

        # Fault injection, applied to the next reply only (then cleared).
        self.next_status = 0           # non-zero device return status
        self.corrupt_checksum = False
        self.corrupt_start_byte = False
        self.wrong_command_echo = False
        self.no_reply = False
        self.truncate_reply_to = None  # send only the first n bytes of the reply

        self.received = []             # every request frame received, as bytes

    # -- derived values -------------------------------------------------

    def monitored_voltage(self):
        # ASSUMPTION: with HV on, the monitor reads the setpoint exactly; with HV off, zero.
        return self.voltage_setpoint if self.hv_on else (0, 0)

    def monitored_emission(self):
        return self.emission_setpoint if self.hv_on else (0, 0)

    # -- request handling -----------------------------------------------

    def handle(self, request):
        """Process one complete request frame and return the reply bytes (or b"")."""
        self.received.append(bytes(request))
        if len(request) < 4 or request[0] != ESC:
            return b""  # ASSUMPTION: malformed frames are ignored silently
        command, num_bytes = request[1], request[2]
        data = request[3:-1]
        if num_bytes != len(data) + 1 or xor_checksum(request[1:-1]) != request[-1]:
            return b""  # ASSUMPTION: bad length or checksum gives no reply
        if REQUEST_DATA_LEN.get(command) != len(data):
            return b""

        payload = self._execute(command, data)
        status = self.next_status
        if status:
            payload = bytes(len(payload))  # ASSUMPTION: data zeroed on error
        reply = frame(command ^ 0xFF if self.wrong_command_echo else command,
                      status, *payload)
        if self.corrupt_checksum:
            reply = reply[:-1] + bytes([reply[-1] ^ 0xFF])
        if self.corrupt_start_byte:
            reply = b"\x00" + reply[1:]
        if self.truncate_reply_to is not None:
            reply = reply[:self.truncate_reply_to]
        if self.no_reply:
            reply = b""
        self.next_status = 0
        self.corrupt_checksum = self.corrupt_start_byte = False
        self.wrong_command_echo = self.no_reply = False
        self.truncate_reply_to = None
        self.remote = command != 0x5E
        return reply

    def _execute(self, c, d):
        """Apply the command and return the reply data after the status byte."""
        hi_lo = lambda v: (v >> 8, v & 0xFF)
        if c == 0x42:
            self.serial_number = bytes(d)
        if c in (0x42, 0x43):
            return self.serial_number
        if c == 0x44:
            return self.firmware_version
        if c == 0x45:
            self.tube_preset = d[0]
        if c in (0x45, 0x46):
            return bytes([self.tube_preset])
        if c == 0x47:
            self.minimum_hv = d[0]
        if c in (0x47, 0x48):
            return bytes([self.minimum_hv])
        if c == 0x49:
            self.maximum_voltage = d[0]
        if c in (0x49, 0x4A):
            return bytes([self.maximum_voltage])
        if c == 0x4B:
            self.voltage_scale = tuple(d)
            return bytes(self.voltage_scale)
        if c == 0x4C:
            return bytes(self.control_voltage_voltage)
        if c == 0x4D:
            self.voltage_setpoint = tuple(d)
        if c in (0x4D, 0x4E):
            return bytes(self.voltage_setpoint)
        if c == 0x4F:
            self.minimum_emission_current = (d[0] << 8) | d[1]
        if c in (0x4F, 0x50):
            return bytes(hi_lo(self.minimum_emission_current))
        if c == 0x51:
            self.maximum_emission_current = (d[0] << 8) | d[1]
        if c in (0x51, 0x52):
            return bytes(hi_lo(self.maximum_emission_current))
        if c == 0x53:
            self.emission_scale = tuple(d)
            return bytes(self.emission_scale)
        if c == 0x54:
            return bytes(self.control_voltage_emission)
        if c == 0x55:
            self.emission_setpoint = ((d[0] << 8) | d[1], d[2])
        if c in (0x55, 0x56):
            whole, dec = self.emission_setpoint
            return bytes([*hi_lo(whole), dec])
        if c == 0x57:
            return bytes(self.monitored_voltage())
        if c == 0x58:
            whole, dec = self.monitored_emission()
            return bytes([*hi_lo(whole), dec])
        if c == 0x59:
            return bytes([1 if self.interlock_closed else 0])
        if c == 0x5A:
            # ASSUMPTION: HV cannot turn on with the interlock open (UM p. 6: the
            # X-ray enable is in series with the interlock); the echo reports off.
            self.hv_on = bool(d[0]) and self.interlock_closed
        if c in (0x5A, 0x5B):
            return bytes([1 if self.hv_on else 0])
        if c == 0x5C:
            self.hv_restore = bool(d[0])
        if c in (0x5C, 0x5D):
            return bytes([1 if self.hv_restore else 0])
        if c == 0x5E:
            return b""
        if c == 0x60:
            self.eeprom[d[0]] = d[1]
        if c in (0x60, 0x61):
            return bytes([d[0], self.eeprom[d[0]]])
        if c == 0x62:
            self.ps_input_voltage = d[0]
        if c in (0x62, 0x63):
            return bytes([self.ps_input_voltage])
        raise AssertionError("unhandled command 0x%02X" % c)


class FakeSerial:
    """Stand-in for serial.Serial with just the parts FTC200.py uses.

    Bytes written are buffered until a whole frame (as given by NUM_BYTES) has
    arrived, then passed to the simulator. Its reply is queued for reading at once.
    """

    def __init__(self, device, port=None, baudrate=9600, timeout=None,
                 write_timeout=None, **kwargs):
        self.device = device
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.write_timeout = write_timeout
        self.kwargs = kwargs
        self.is_open = True
        self._tx = bytearray()
        self._rx = bytearray()
        self.read_calls = 0

    # pyserial API used by FTC200.py
    @property
    def in_waiting(self):
        self.read_calls += 1  # a poll counts like a read for busy-wait checks
        return len(self._rx)

    @property
    def out_waiting(self):
        return 0

    def write(self, data):
        if not self.is_open:
            raise IOError("port closed")
        self._tx += data
        while len(self._tx) >= 3 and len(self._tx) >= self._tx[2] + 3:
            n = self._tx[2] + 3
            request, self._tx = bytes(self._tx[:n]), self._tx[n:]
            self._rx += self.device.handle(request)
        return len(data)

    def read(self, size=1):
        self.read_calls += 1
        if not self._rx and self.timeout:
            time.sleep(self.timeout)  # like pyserial: block until timeout
        out, self._rx = bytes(self._rx[:size]), self._rx[size:]
        return out

    def reset_input_buffer(self):
        self._rx.clear()

    def reset_output_buffer(self):
        self._tx.clear()

    def close(self):
        self.is_open = False

    # test helper
    def inject_rx(self, data):
        """Put unsolicited bytes in the receive buffer (e.g. a late reply)."""
        self._rx += data
