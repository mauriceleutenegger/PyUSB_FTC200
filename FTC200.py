import serial
import time
import timeit

# Utility functions

def CalculateChecksum (command) :
    checksum = command[0]
    for i in range (1, len (command)) :
        checksum = checksum ^ command[i]        
    return checksum

def PrepareCommand (command) :
    checksum = CalculateChecksum (command)
    full_command = bytearray ([27])
    full_command += command
    full_command.append (checksum)
    return full_command

# split a value into whole and tenths, rounding to the nearest 0.1
# (the controller's resolution), e.g. 12.96 -> (13, 0)
def SplitToWholeDecimal (number) :
    whole, decimal = divmod (int (round (number * 10)), 10)
    return whole, decimal

class FTC200 :

    def __init__ (self, device_path, debug=False) :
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
        # not sure why sometimes they use HV and sometimes voltage
        self.MinimumHV = None # this is in kV
        self.MaximumVoltage = None # I think this is also kV
        self.VoltageSetpointWhole = None
        self.VoltageSetpointDecimal = None # only one sig fig 0-9
        self.VoltageSetpoint = None # float
        self.MinimumEmissionCurrent = None # currents are all microamps
        self.MaximumEmissionCurrent = None
        # scale factors from 0x4C / 0x54: raw 16-bit value in units of 0.1,
        # and the same value in kV/V and uA/V
        self.ControlVoltageValue = None # emission current, raw (0x54)
        self.ControlVoltageForVoltageValue = None # HV, raw (0x4C)
        self.VoltageScaleFactor = None # kV/V
        self.EmissionCurrentScaleFactor = None # uA/V
        self.EmissionCurrentSetpointWhole = None
        self.EmissionCurrentSetpointDecimal = None
        self.EmissionCurrentSetpoint = None
        self.MonitoredVoltage = None
        self.MonitoredVoltageWhole = None
        self.MonitoredVoltageDecimal = None
        self.MonitoredEmissionCurrent = None
        self.MonitoredEmissionCurrentWhole = None
        self.MonitoredEmissionCurrentDecimal = None
        self.InterlockStatus = None
        self.HighVoltageState = None
        self.HighVoltageRestoreOnPowerUp = None # True = HV comes back on
        self.EEPromAddress = None # last address read with ReadEEProm
        self.EEPromData = None # byte read from that address
        self.PSInputVoltage = None # V, 7-14
        return
        
    def __del__ (self) :
        self.disconnect ()
        return

    # close the serial port; safe to call more than once, and also if
    # opening the port failed in __init__
    def disconnect (self) :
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

    # which of the 8 stored power-supply scaling presets is active
    def GetTubeTypePreset (self) :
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

    # The manual gives a 3-byte reply (one value, 1-5). The controller
    # actually returns 4 bytes: the voltage scale factor as a high and a
    # low byte, in units of 0.1 kV/V (the format of the set command 0x4B).
    def GetControlVoltageForVoltage (self) :
        commandbyte = 0x4C
        nbytes_t = 1
        nbytes_r = 4 # by analogy with 0x54; the documentation says 3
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

    # TODO
    # change argument to float (units are kV)
    # add check for argument range
    def SetVoltageSetpoint (self, voltage) :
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
        self.VoltageSetpointWhole = self.data[4]
        self.VoltageSetpointDecimal = self.data[5]
        self.VoltageSetpoint = self.VoltageSetpointWhole + \
            self.VoltageSetpointDecimal / 10.0
        return
    
    # did not implement SetMinimumEmissionCurrent

    def GetMinimumEmissionCurrent (self) :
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

    # The manual gives a 3-byte reply (one value, 1-5). The controller
    # actually returns 4 bytes: the emission current scale factor as a high
    # and a low byte, in units of 0.1 uA/V (the format of the set command 0x53).
    def GetControlVoltageForEmissionCurrent (self) :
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

    # TODO
    # use float argument
    # check argument value
    def SetEmissionCurrentSetpoint (self, current) :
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
        self.EmissionCurrentSetpointWhole = \
            int.from_bytes (self.data[4:6], "big")
        self.EmissionCurrentSetpointDecimal = self.data[6]
        self.EmissionCurrentSetpoint = self.EmissionCurrentSetpointWhole + \
            self.EmissionCurrentSetpointDecimal / 10.0
        return
        
    def GetMonitoredVoltage (self) :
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

    # turn on HV
    def SetHighVoltageState (self, state) :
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

    # whether the controller turns HV back on by itself at power-up
    def GetHighVoltageRestoreOnPowerUp (self) :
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

    # return the controller from remote to local mode, re-enabling the
    # front-panel encoder and X-ray button (they are ignored while the
    # controller is being commanded over RS-232)
    def ClearRemoteStatus (self) :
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

    # read one byte of the controller's EEPROM (address 0-255) into
    # EEPromData; the manual gives no address map, so this is for
    # diagnostics and backup only
    def ReadEEProm (self, address) :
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

    # supply voltage the controller provides to the HV power supply (V)
    def GetPSInputVoltage (self) :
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

    
    # read all status values; returns 0, or the first non-zero status
    # (the remaining values are still read after a failure)
    def UpdateStatusFull (self) :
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

    # read the values that can change without a command from us (monitors,
    # HV state, interlock); same return convention as UpdateStatusFull
    def UpdateStatus (self) :
        return self.RunAll ([self.GetMonitoredVoltage,
                             self.GetMonitoredEmissionCurrent,
                             self.GetHighVoltageState,
                             self.GetInterlockStatus])

    def RunAll (self, methods) :
        first_error = 0
        for method in methods :
            stat = method ()
            if stat and not first_error :
                first_error = stat
        return first_error

    # print status to command line for diagnostic purposes;
    # values not yet read are shown as "unknown"
    def PrintStatus (self) :
        def tenths (value) :
            return "unknown" if value is None else "{:.1f}".format (value)
        def state (value, true_text, false_text) :
            if value is None :
                return "unknown"
            return true_text if value else false_text
        print ("Serial number:\t{}".format (self.SerialNumber))
        print ("Firmware version:\t{}".format (self.FirmwareVersion))
        print ("Minimum HV:\t{} kV".format (self.MinimumHV))
        print ("Maximum Voltage:\t{}".format (self.MaximumVoltage))
        print ("MinimumEmissionCurrent:\t{}".format \
            (self.MinimumEmissionCurrent))
        print ("MaximumEmissionCurrent:\t{}".format \
               (self.MaximumEmissionCurrent))
        print ("Voltage scale factor:\t{} kV/V".format \
               (tenths (self.VoltageScaleFactor)))
        print ("Emission current scale factor:\t{} uA/V".format \
               (tenths (self.EmissionCurrentScaleFactor)))
        print ("Voltage setpoint:\t{} kV".format (tenths (self.VoltageSetpoint)))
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
        self.serial_connection.reset_input_buffer ()
        self.serial_connection.reset_output_buffer ()
        return
