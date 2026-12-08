"""Control a Moxtek FTC-200 x-ray tube controller over RS-232 (pyserial).

Units used throughout: high voltage in kV, emission current in uA
(microamps). Setpoints and monitored values have a resolution of 0.1 kV and
0.1 uA; the limits are whole numbers. High voltage is reported as a positive
magnitude, although the tube runs at negative HV.
"""
import serial
import time
import timeit

# Utility functions

def CalculateChecksum (command) :
    """XOR of all bytes of `command` (a frame without the start byte)."""
    checksum = command[0]
    for i in range (1, len (command)) :
        checksum = checksum ^ command[i]        
    return checksum

def PrepareCommand (command) :
    """Frame `command` (command byte, NUM_BYTES, data): prepend the start
    byte (ESC, 27) and append the checksum. Returns a bytearray."""
    checksum = CalculateChecksum (command)
    full_command = bytearray ([27])
    full_command += command
    full_command.append (checksum)
    return full_command

def SplitToWholeDecimal (number) :
    """Split `number` into (whole, tenths), rounding to the nearest 0.1
    (the controller's resolution), e.g. 12.96 -> (13, 0)."""
    whole, decimal = divmod (int (round (number * 10)), 10)
    return whole, decimal

class FTC200 :
    """Connection to one FTC-200 controller.

    Get... methods read a value from the controller and store it in the
    attribute of the same name (e.g. GetMinimumHV sets MinimumHV); an
    attribute is None until it has been read. Set... methods send a value
    and store the value the controller echoes back.

    Return codes: every command method returns 0 on success. Otherwise it
    returns 1 for a communication error (timeout, bad checksum, wrong reply)
    or the controller's non-zero status byte, and prints a message.

    Any command puts the controller in remote mode, where the front panel is
    ignored; ClearRemoteStatus hands control back to the front panel.

    Can be used as a context manager ("with FTC200 (port) as ftc :"), which
    closes the port at the end of the block but does not change the HV state.
    """

    def __init__ (self, device_path, debug=False) :
        """Open the serial port `device_path` (e.g. "/dev/ttyUSB0", "COM3")
        at 9600 baud, 8N1. With debug=True, print timeout diagnostics.
        Raises serial.SerialException if the port cannot be opened."""
        self.debug = debug # print timeout diagnostics
        self.device_path = device_path
        self.baudrate = 9600
        self.serial_connection = serial.Serial \
            (self.device_path, baudrate=self.baudrate,
             timeout=0.2, write_timeout=0.2)
        self.data = None # buffer for status data
        # status data:
        self.SerialNumber = None
        self.FirmwareVersion = None
        self.TubeTypePreset = None # 1-8
        # the manual says "HV" for some commands and "voltage" for others;
        # both mean the tube high voltage
        self.MinimumHV = None # kV, int
        self.MaximumVoltage = None # kV, int
        self.VoltageSetpointWhole = None # kV, int
        self.VoltageSetpointDecimal = None # tenths of a kV, 0-9
        self.VoltageSetpoint = None # kV, float, 0.1 kV resolution
        self.MinimumEmissionCurrent = None # uA, int
        self.MaximumEmissionCurrent = None # uA, int
        # scale factors from 0x4C / 0x54: raw 16-bit value in units of 0.1,
        # and the same value in kV/V and uA/V
        self.ControlVoltageValue = None # emission current, raw (0x54)
        self.ControlVoltageForVoltageValue = None # HV, raw (0x4C)
        self.VoltageScaleFactor = None # kV/V
        self.EmissionCurrentScaleFactor = None # uA/V
        self.EmissionCurrentSetpointWhole = None # uA, int
        self.EmissionCurrentSetpointDecimal = None # tenths of a uA, 0-9
        self.EmissionCurrentSetpoint = None # uA, float, 0.1 uA resolution
        self.MonitoredVoltage = None # kV, float
        self.MonitoredVoltageWhole = None
        self.MonitoredVoltageDecimal = None
        self.MonitoredEmissionCurrent = None # uA, float
        self.MonitoredEmissionCurrentWhole = None
        self.MonitoredEmissionCurrentDecimal = None
        self.InterlockStatus = None # True = closed (HV allowed)
        self.HighVoltageState = None # True = on
        self.HighVoltageRestoreOnPowerUp = None # True = HV comes back on
        self.EEPromAddress = None # last address read with ReadEEProm
        self.EEPromData = None # byte read from that address
        self.PSInputVoltage = None # V, 7-14
        return
        
    def __del__ (self) :
        self.disconnect ()
        return

    def disconnect (self) :
        """Close the serial port. Safe to call more than once, and also if
        opening the port failed. Does not change the HV state. Returns 0."""
        connection = getattr (self, "serial_connection", None)
        if connection is not None and connection.is_open :
            connection.close ()
        return 0

    # context manager: "with FTC200 (port) as ftc :" closes the port when
    # the block ends, even after an exception. It does not change the HV
    # state; turn HV off yourself if that is what you want.
    def __enter__ (self) :
        return self

    def __exit__ (self, exc_type, exc_value, traceback) :
        self.disconnect ()
        return False # do not suppress exceptions

    def WaitToSendData (self, delay=0.2) :
        """Wait up to `delay` s for the output buffer to drain.
        Returns 0 when sent, 1 on timeout."""
        timeout = timeit.default_timer () + delay
        while (True) :
            if self.serial_connection.out_waiting == 0 :
                return 0 # success
            if timeit.default_timer () > timeout :
                if self.debug : print ("Writing timed out")
                return 1 # failure
            time.sleep (0.001)
        return 2 # should not get here

    def ReceiveData (self, nbytes_r, delay=0.2) :
        """Read one reply frame of NUM_BYTES = `nbytes_r` into self.data,
        skipping bytes before the start byte. Gives up after `delay` s
        without a byte. Returns 0 on success, 1 on timeout."""
        data = bytearray ()
        timeout = timeit.default_timer () + delay
        while (True) :
            # blocks for up to the port timeout instead of busy-waiting
            byte = self.serial_connection.read (1)
            if byte :
                # discard anything before the start byte (resynchronise)
                if data or byte[0] == 27 :
                    data += byte
                timeout = timeit.default_timer () + delay # reset clock
            if timeit.default_timer () > timeout :
                if self.debug : print ("Reading timed out")
                return 1 # failure
            if len (data) == nbytes_r + 3 :
                self.data = data
                return 0
        return 2 # should not get here

    def CheckData (self, commandbyte) :
        """Check the frame in self.data: start byte, checksum and echoed
        command byte. Returns 0 if valid, 1 otherwise."""
        if self.data[0] != 27 :
            print ("Received data packet did not begin correctly")
            return 1
        checksum = CalculateChecksum (self.data[1:-1])
        if checksum != self.data[-1] :
            print ("Received data packet had incorrect checksum")
            return 1
        if commandbyte != self.data[1] :
            print ("Received data packet had incorrect command")
            return 1
        return 0

    def SendCommandAndGetReply (self, commandbyte, nbytes_t, data, nbytes_r) :
        """Send one command and read and check its reply (left in self.data).
        `nbytes_t` and `nbytes_r` are NUM_BYTES of the command and of the
        reply (data bytes plus checksum). Returns 0 on success, 1 on any
        communication error. Does not look at the controller status byte."""
        command = bytearray ([commandbyte])
        command.append (nbytes_t)
        if data :
            command += data
        command = PrepareCommand (command)
        # drop stale bytes (e.g. a late reply to an earlier command)
        self.serial_connection.reset_input_buffer ()
        self.serial_connection.write (command)
        stat = self.WaitToSendData ()
        if stat :
            print ("Error Sending Command")
            return 1
        stat = self.ReceiveData (nbytes_r)
        if stat :
            print ("Error Receiving Data")
            return 1
        stat = self.CheckData (commandbyte)
        if stat :
            print ("Error in data checks")
            return 1
        return 0

    # intentionally omitting SetSerialNumber
    
    def GetSerialNumber (self) :
        """Read the serial number (5 ASCII characters) into SerialNumber.
        Returns 0 on success, otherwise an error code (see the class
        docstring)."""
        commandbyte = 0x43
        nbytes_t = 1
        nbytes_r = 7
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        # decode to ASCII
        self.SerialNumber = self.data[4:9].decode ()
        return 0

    def GetFirmwareVersion (self) :
        """Read the firmware version (4 ASCII characters, e.g. "3.14") into
        FirmwareVersion. Returns 0 on success, otherwise an error code (see
        the class docstring)."""
        commandbyte = 0x44
        nbytes_t = 1
        nbytes_r = 6
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        # decode to ASCII
        self.FirmwareVersion = self.data[4:8].decode ()
        return 0

    # SetTubeTypePreset is not implemented (changes stored calibration)

    def GetTubeTypePreset (self) :
        """Read which of the 8 stored power-supply scaling presets is active
        (1-8) into TubeTypePreset. Returns 0 on success, otherwise an error
        code (see the class docstring)."""
        commandbyte = 0x46
        nbytes_t = 1
        nbytes_r = 3
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.TubeTypePreset = self.data[4] # 1-8
        return 0

    # did not implement SetMinimumHV
    
    def GetMinimumHV (self) :
        """Read the minimum allowed HV setpoint (kV, whole number) into
        MinimumHV. Returns 0 on success, otherwise an error code (see the
        class docstring)."""
        commandbyte = 0x48
        nbytes_t = 1
        nbytes_r = 3
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.MinimumHV = self.data[4]
        return 0

    # did not implement SetMaximumVoltage
    
    def GetMaximumVoltage (self) :
        """Read the maximum allowed HV setpoint (kV, whole number) into
        MaximumVoltage. Returns 0 on success, otherwise an error code (see
        the class docstring)."""
        commandbyte = 0x4A
        nbytes_t = 1
        nbytes_r = 3
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.MaximumVoltage = self.data[4]
        return 0

    # SetVoltageScaleFactor is not implemented (changes stored calibration)

    def GetControlVoltageForVoltage (self) :
        """Read the HV scale factor: the kV per volt of analog control voltage
        sent to the HV power supply. Sets ControlVoltageForVoltageValue
        (raw, in units of 0.1 kV/V) and VoltageScaleFactor (kV/V). Returns 0
        on success, otherwise an error code (see the class docstring)."""
        # The manual gives a 3-byte reply (one value, 1-5). The controller
        # actually returns 4 bytes: the scale factor as a high and a low
        # byte, in the format of the set command 0x4B.
        commandbyte = 0x4C
        nbytes_t = 1
        nbytes_r = 4 # the documentation says 3
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.ControlVoltageForVoltageValue = \
            (self.data[4] << 8) | self.data[5]
        self.VoltageScaleFactor = self.ControlVoltageForVoltageValue / 10.
        return 0

    def SetVoltageSetpoint (self, voltage) :
        """Set the HV setpoint to `voltage` kV (float, rounded to 0.1 kV).
        It must be within MinimumHV-MaximumVoltage (read from the controller
        first if not yet known); otherwise nothing is sent and 1 is
        returned. Updates VoltageSetpoint. Does not turn HV on.
        Returns 0 on success, otherwise an error code (see the class
        docstring)."""
        # read the limits from the controller if not yet known
        if self.MaximumVoltage is None :
            stat = self.GetMaximumVoltage ()
            if stat :
                return stat
        if self.MinimumHV is None :
            stat = self.GetMinimumHV ()
            if stat :
                return stat
        if voltage > self.MaximumVoltage :
            print ("Requested voltage exceeds maximum allowed.")
            return 1
        if voltage < self.MinimumHV :
            print ("Requested voltage is lower than minimum allowed.")
            return 1
        voltage_whole, voltage_decimal = SplitToWholeDecimal (voltage)
        commandbyte = 0x4D
        nbytes_t = 3
        nbytes_r = 4
        data = bytearray ([voltage_whole, voltage_decimal])
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.UpdateVoltageSetpoint ()
        return 0
    
    def GetVoltageSetpoint (self) :
        """Read the HV setpoint (kV, 0.1 kV resolution) into VoltageSetpoint
        (and its parts VoltageSetpointWhole / VoltageSetpointDecimal).
        Returns 0 on success, otherwise an error code (see the class
        docstring)."""
        commandbyte = 0x4E
        nbytes_t = 1
        nbytes_r = 4
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.UpdateVoltageSetpoint ()
        return 0

    def UpdateVoltageSetpoint (self) :
        """Decode the HV setpoint from the reply in self.data."""
        self.VoltageSetpointWhole = self.data[4]
        self.VoltageSetpointDecimal = self.data[5]
        self.VoltageSetpoint = self.VoltageSetpointWhole + \
            self.VoltageSetpointDecimal / 10.0
        return
    
    # did not implement SetMinimumEmissionCurrent

    def GetMinimumEmissionCurrent (self) :
        """Read the minimum allowed emission current setpoint (uA, whole
        number) into MinimumEmissionCurrent. Returns 0 on success, otherwise
        an error code (see the class docstring)."""
        commandbyte = 0x50
        nbytes_t = 1
        nbytes_r = 4
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.MinimumEmissionCurrent = int.from_bytes (self.data[4:6], "big")
        return 0

    # did not implement SetMaximumEmissionCurrent

    def GetMaximumEmissionCurrent (self) :
        """Read the maximum allowed emission current setpoint (uA, whole
        number) into MaximumEmissionCurrent. Returns 0 on success, otherwise
        an error code (see the class docstring)."""
        commandbyte = 0x52
        nbytes_t = 1
        nbytes_r = 4
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.MaximumEmissionCurrent = int.from_bytes (self.data[4:6], "big")
        return 0
    
    # did not implement SetEmissionCurrentScaleFactor

    def GetControlVoltageForEmissionCurrent (self) :
        """Read the emission current scale factor: the uA per volt of analog
        control voltage sent to the HV power supply. Sets
        ControlVoltageValue (raw, in units of 0.1 uA/V) and
        EmissionCurrentScaleFactor (uA/V). Returns 0 on success, otherwise
        an error code (see the class docstring)."""
        # The manual gives a 3-byte reply (one value, 1-5). The controller
        # actually returns 4 bytes: the scale factor as a high and a low
        # byte, in the format of the set command 0x53.
        commandbyte = 0x54
        nbytes_t = 1
        nbytes_r = 4 # the documentation says 3
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.ControlVoltageValue = (self.data[4] << 8) | self.data[5]
        self.EmissionCurrentScaleFactor = self.ControlVoltageValue / 10.
        return 0  

    def SetEmissionCurrentSetpoint (self, current) :
        """Set the emission current setpoint to `current` uA (float, rounded
        to 0.1 uA). It must be within MinimumEmissionCurrent-
        MaximumEmissionCurrent (read from the controller first if not yet
        known); otherwise nothing is sent and 1 is returned. Updates
        EmissionCurrentSetpoint. Returns 0 on success, otherwise an error
        code (see the class docstring)."""
        # read the limits from the controller if not yet known
        if self.MaximumEmissionCurrent is None :
            stat = self.GetMaximumEmissionCurrent ()
            if stat :
                return stat
        if self.MinimumEmissionCurrent is None :
            stat = self.GetMinimumEmissionCurrent ()
            if stat :
                return stat
        if current > self.MaximumEmissionCurrent :
            print ("Requested current exceeds maximum allowed.")
            return 1
        if current < self.MinimumEmissionCurrent :
            print ("Requested current is lower than minimum allowed.")
            return 1
        commandbyte = 0x55
        nbytes_t = 4
        nbytes_r = 5
        current_whole, current_decimal = SplitToWholeDecimal (current)
        data = [current_whole//256]
        data.append (current_whole%256)
        data.append (current_decimal)
        data = bytearray (data)
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.UpdateEmissionCurrentSetpoint ()
        return 0
    
    def GetEmissionCurrentSetpoint (self) :
        """Read the emission current setpoint (uA, 0.1 uA resolution) into
        EmissionCurrentSetpoint (and its Whole / Decimal parts). Returns 0
        on success, otherwise an error code (see the class docstring)."""
        commandbyte = 0x56
        nbytes_t = 1
        nbytes_r = 5
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.UpdateEmissionCurrentSetpoint ()
        return 0

    def UpdateEmissionCurrentSetpoint (self) :
        """Decode the emission current setpoint from the reply in self.data."""
        self.EmissionCurrentSetpointWhole = \
            int.from_bytes (self.data[4:6], "big")
        self.EmissionCurrentSetpointDecimal = self.data[6]
        self.EmissionCurrentSetpoint = self.EmissionCurrentSetpointWhole + \
            self.EmissionCurrentSetpointDecimal / 10.0
        return
        
    def GetMonitoredVoltage (self) :
        """Read the measured HV (kV, 0.1 kV resolution) into MonitoredVoltage.
        Returns 0 on success, otherwise an error code (see the class
        docstring)."""
        commandbyte = 0x57
        nbytes_t = 1
        nbytes_r = 4
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.MonitoredVoltageWhole = self.data[4]
        self.MonitoredVoltageDecimal = self.data[5]
        self.MonitoredVoltage = self.MonitoredVoltageWhole + \
            self.MonitoredVoltageDecimal / 10.0
        return 0
    
    def GetMonitoredEmissionCurrent (self) :
        """Read the measured emission current (uA, 0.1 uA resolution) into
        MonitoredEmissionCurrent. Returns 0 on success, otherwise an error
        code (see the class docstring)."""
        commandbyte = 0x58
        nbytes_t = 1
        nbytes_r = 5
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.MonitoredEmissionCurrentWhole = \
            int.from_bytes (self.data[4:6], "big")
        self.MonitoredEmissionCurrentDecimal = self.data[6]
        self.MonitoredEmissionCurrent = self.MonitoredEmissionCurrentWhole + \
            self.MonitoredEmissionCurrentDecimal / 10.0
        return 0

    def GetInterlockStatus (self) :
        """Read the safety interlock into InterlockStatus (True = closed, HV
        allowed; False = open). Returns 0 on success, otherwise an error
        code (see the class docstring)."""
        commandbyte = 0x59
        nbytes_t = 1
        nbytes_r = 3
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.InterlockStatus = bool (self.data[4]) # True = closed = 1
        return 0

    def SetHighVoltageState (self, state) :
        """Turn HV on (state true) or off (state false), and store the state
        the controller reports in HighVoltageState. HV uses the current
        setpoints and needs a closed interlock. Returns 0 on success,
        otherwise an error code (see the class docstring)."""
        commandbyte = 0x5A
        nbytes_t = 2
        nbytes_r = 3
        data = 1 if state else 0
        data = bytearray ([data])
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.HighVoltageState = bool (self.data[4]) # True = on = 1
        return 0
    
    def GetHighVoltageState (self) :
        """Read whether HV is on (True) or off into HighVoltageState. Returns 0
        on success, otherwise an error code (see the class docstring)."""
        commandbyte = 0x5B
        nbytes_t = 1
        nbytes_r = 3
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.HighVoltageState = bool (self.data[4]) # True = on = 1
        return 0


    # SetHighVoltageRestoreOnPowerUp is not implemented (safety: it would
    # let HV come on by itself after a power cycle)

    def GetHighVoltageRestoreOnPowerUp (self) :
        """Read whether the controller turns HV back on by itself at power-up
        (True) into HighVoltageRestoreOnPowerUp. Returns 0 on success,
        otherwise an error code (see the class docstring)."""
        commandbyte = 0x5D
        nbytes_t = 1
        nbytes_r = 3
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.HighVoltageRestoreOnPowerUp = bool (self.data[4]) # True = on
        return 0

    def ClearRemoteStatus (self) :
        """Return the controller from remote to local mode, re-enabling the
        front-panel encoder and X-ray button (ignored while the controller
        is commanded over RS-232). Does not change the HV state. Returns 0
        on success, otherwise an error code (see the class docstring)."""
        commandbyte = 0x5E
        nbytes_t = 1
        nbytes_r = 2
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        return 0

    # WriteEEProm is not implemented (undocumented addresses; could corrupt
    # the stored configuration)

    def ReadEEProm (self, address) :
        """Read one byte of the controller's EEPROM (address 0-255) into
        EEPromData (0-255) and EEPromAddress. The manual gives no address
        map, so this is for diagnostics and backup only. An address out of
        range is not sent and returns 1. Returns 0 on success, otherwise an
        error code (see the class docstring)."""
        if not 0 <= address <= 255 :
            print ("EEPROM address must be 0-255")
            return 1
        commandbyte = 0x61
        nbytes_t = 2
        nbytes_r = 4
        data = bytearray ([address])
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        if self.data[4] != address :
            print ("EEPROM reply was for a different address")
            return 1
        self.EEPromAddress = self.data[4]
        self.EEPromData = self.data[5]
        return 0

    # SetPSInputVoltage is not implemented (too high a value can damage
    # the HV power supply)

    def GetPSInputVoltage (self) :
        """Read the supply voltage the controller provides to the HV power
        supply (V, whole number, 7-14) into PSInputVoltage. Returns 0 on
        success, otherwise an error code (see the class docstring)."""
        commandbyte = 0x63
        nbytes_t = 1
        nbytes_r = 3
        data = None
        stat = self.SendCommandAndGetReply \
               (commandbyte, nbytes_t, data, nbytes_r)
        if stat :
            return stat
        commandstat = self.data[3]
        if commandstat :
            print ("FTC200 status error")
            return commandstat
        self.PSInputVoltage = self.data[4] # V, 7-14
        return 0

    
    def UpdateStatusFull (self) :
        """Read identity, limits, scale factors, setpoints, monitored
        values, interlock and HV state. Returns 0, or the first error code;
        the remaining values are still read after a failure."""
        return self.RunAll ([self.GetSerialNumber,
                             self.GetFirmwareVersion,
                             self.GetMinimumHV,
                             self.GetMaximumVoltage,
                             self.GetControlVoltageForVoltage,
                             self.GetVoltageSetpoint,
                             self.GetMinimumEmissionCurrent,
                             self.GetMaximumEmissionCurrent,
                             self.GetControlVoltageForEmissionCurrent,
                             self.GetEmissionCurrentSetpoint,
                             self.GetMonitoredVoltage,
                             self.GetMonitoredEmissionCurrent,
                             self.GetInterlockStatus,
                             self.GetHighVoltageState])

    def UpdateStatus (self) :
        """Read the values that can change without a command from us:
        monitored HV and current, HV state and interlock. Same return
        convention as UpdateStatusFull."""
        return self.RunAll ([self.GetMonitoredVoltage,
                             self.GetMonitoredEmissionCurrent,
                             self.GetHighVoltageState,
                             self.GetInterlockStatus])

    def RunAll (self, methods) :
        """Call each method in turn. Returns 0, or the first non-zero
        return code."""
        first_error = 0
        for method in methods :
            stat = method ()
            if stat and not first_error :
                first_error = stat
        return first_error

    def PrintStatus (self) :
        """Print the stored values for diagnostics (no commands are sent).
        Run UpdateStatusFull first; values not yet read show as
        "unknown"."""
        def known (value) :
            return "unknown" if value is None else value
        def tenths (value) :
            return "unknown" if value is None else "{:.1f}".format (value)
        def state (value, true_text, false_text) :
            if value is None :
                return "unknown"
            return true_text if value else false_text
        print ("Serial number:\t{}".format (known (self.SerialNumber)))
        print ("Firmware version:\t{}".format (known (self.FirmwareVersion)))
        print ("Minimum HV:\t{} kV".format (known (self.MinimumHV)))
        print ("Maximum HV:\t{} kV".format (known (self.MaximumVoltage)))
        print ("Minimum emission current:\t{} uA".format \
               (known (self.MinimumEmissionCurrent)))
        print ("Maximum emission current:\t{} uA".format \
               (known (self.MaximumEmissionCurrent)))
        print ("Voltage scale factor:\t{} kV/V".format \
               (tenths (self.VoltageScaleFactor)))
        print ("Emission current scale factor:\t{} uA/V".format \
               (tenths (self.EmissionCurrentScaleFactor)))
        print ("Voltage setpoint:\t{} kV".format \
               (tenths (self.VoltageSetpoint)))
        print ("Emission current setpoint:\t{} uA".format \
               (tenths (self.EmissionCurrentSetpoint)))
        print ("Monitored voltage:\t{} kV".format \
               (tenths (self.MonitoredVoltage)))
        print ("Monitored emission current:\t{} uA".format \
               (tenths (self.MonitoredEmissionCurrent)))
        print ("Interlock status:\t{}".format \
               (state (self.InterlockStatus, "closed", "open")))
        print ("High voltage state:\t{}".format \
               (state (self.HighVoltageState, "on", "off")))
        return

    def ClearError (self) :
        """Discard any bytes waiting in the serial input and output
        buffers."""
        self.serial_connection.reset_input_buffer ()
        self.serial_connection.reset_output_buffer ()
        return
