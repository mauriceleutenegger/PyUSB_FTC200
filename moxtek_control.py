import FTC200

import tkinter as tk
from serial.tools import list_ports

# USB serial adapters currently attached (any OS), e.g.
# /dev/cu.usbserial-XXXX on macOS, /dev/ttyUSB0 on Linux, COM3 on Windows
def find_usb_serial_ports () :
    return sorted (port.device for port in list_ports.comports ()
                   if port.vid is not None)

muchar = "\u03BC"
# mu is in unicode : \u03BC

class moxtek_control_GUI (tk.Frame) :

    def __init__ (self, master) :
        self.IsConnected = False # needs an indicator
        self.ftc = None # don't initialize til dev is supplied
        self.device = "null"

        
        # Initializes the frame
        tk.Frame.__init__(self, master)

        # add a ticker to indicate aliveness
        self.tick_value = 0
        self.TickerVar = tk.StringVar ()
        self.TickerVar.set (self.tick_value)
        self.TickerLabel = \
            tk.Label (self.master, textvariable=self.TickerVar)
        self.TickerLabel.grid (row=0,column=5,sticky=tk.W)
        self.UpdateTicker ()

        # add a field for error handling
        self.ErrorText = "N/A"
        self.Error_Var = tk.StringVar ()
        self.Error_Var.set ("---")
        self.Error_Label = tk.Label (self.master, textvariable=self.Error_Var)
        self.Error_Label.grid (row=13, column=5, columnspan=4, rowspan=3,
                               sticky=tk.W)
        self.UpdateErrorText ()

        # guess the device: the attached USB serial adapter
        self.GuessDevice ()
        print ("device = ", self.device)
        
        # buttons
        ConnectButton = tk.Button(
            self.master, text = 'Connect', command=self.Connect)
        ConnectButton.grid(row=0, column=2)

        DisconnectButton = tk.Button(
            self.master, text = 'Disconnect', command=self.Disconnect)
        DisconnectButton.grid(row=0, column=3)

        HVControlButton = tk.Button (
            self.master, text='HV on/off', command=self.ToggleHV)
        HVControlButton.grid (row=1, column=0)

        # make an indicator to show if we are connected
        canvas_y = 18
        self.ConnectedCanvas = tk.Canvas (self.master, width=150, height=30)
        self.ConnectedCanvas.create_text (50,canvas_y,text='Connected')
        self.ConnectedCanvas.grid (row=0, column=4)
        self.LEDcolor = 'red'
        button_r = 10
        button_y0 = canvas_y - button_r
        button_y1 = canvas_y + button_r
        button_x = 105
        button_x0 = button_x - button_r
        button_x1 = button_x + button_r
        self.ConnectedLED = \
            self.ConnectedCanvas.create_oval \
            (button_x0,button_y0,button_x1,button_y1, fill=self.LEDcolor)
        self.ConnectedCanvas.after (1000, self.UpdateStatus)

        # make an indicator to show if HV is on
        # reuse canvas/button parameters from connected indicator
        self.HVStatusCanvas = tk.Canvas (self.master, width=150, height=30)
        self.HVStatusCanvas.create_text (50,canvas_y,text='HV Status')
        self.HVStatusCanvas.grid (row=1, column=1)
        # HV indicator: red = HV on (as on the controller's X_RAYS LED),
        # green = off, grey = unknown (not connected)
        self.HVLEDcolor = 'grey'
        self.HVStatusLED = \
            self.HVStatusCanvas.create_oval \
            (button_x0,button_y0,button_x1,button_y1, fill=self.HVLEDcolor)
        # also one for interlock
        self.InterlockStatusCanvas = tk.Canvas \
            (self.master, width=150, height=30)
        self.InterlockStatusCanvas.create_text \
            (50,canvas_y,text='Interlock')
        self.InterlockStatusCanvas.grid (row=1, column=2)
        # interlock indicator: green = closed, red = open,
        # grey = unknown (not connected)
        self.InterlockLEDcolor = 'grey'
        self.InterlockStatusLED = \
            self.InterlockStatusCanvas.create_oval \
            (button_x0,button_y0,button_x1,button_y1,\
             fill=self.InterlockLEDcolor)
        
        
        # button to set device path
        SetDeviceButton = tk.Button (self.master, text='Set Device',\
                                     command=self.SetDevice)
        SetDeviceButton.grid (row=0, column=0)

        # and entry field
        self.DeviceEntry = tk.Entry (self.master, width=30)
        self.DeviceEntry.grid (row=0, column=1)
        print ("device = ", self.device)
        self.DeviceEntry.insert ('end', self.device)

        # buttons to set HV and current
        SetHVButton = tk.Button (self.master, text='Set HV (kV)',\
                                 command=self.SetHV)
        SetHVButton.grid (row=3, column=2)
        SetEmissionCurrentButton = tk.Button \
            (self.master, text='Set Iem ({}A)'.format (muchar),\
             command=self.SetEmissionCurrent)
        SetEmissionCurrentButton.grid (row=4, column=2)

        self.RangeLabel = tk.Label (self.master, text="Range")
        self.RangeLabel.grid (row=2, column=3)
        self.NewSetpointLabel = tk.Label (self.master, text="New setpoint")
        self.NewSetpointLabel.grid (row=2, column=4)
        self.SetpointLabel = tk.Label (self.master, text="Setpoint")
        self.SetpointLabel.grid (row=2, column=5)
        self.MonitorLabel = tk.Label (self.master, text="Monitor")
        self.MonitorLabel.grid (row=2, column=6)

        # entry fields for HV and current
        self.HVEntry = tk.Entry (self.master, width=5)
        self.HVEntry.grid (row=3, column=4)
        self.HVEntry.insert ('end', 10) # hardcode for now
        self.EmissionCurrentEntry = tk.Entry (self.master, width=5)
        self.EmissionCurrentEntry.grid (row=4, column=4)
        self.EmissionCurrentEntry.insert ('end', 0)
        # print setpoints
        self.HVVar = tk.StringVar ()
        self.HVVar.set ("-1")
        self.HVValue = tk.Label \
            (self.master, textvariable=self.HVVar)
        self.HVValue.grid (row=3,column=5)
        self.EmissionCurrentVar = tk.StringVar ()
        self.EmissionCurrentVar.set ("-1")
        self.EmissionCurrentValue = tk.Label \
            (self.master, textvariable=self.EmissionCurrentVar)
        self.EmissionCurrentValue.grid (row=4, column=5)
        
        QuitButton = tk.Button(
            master,
            text = 'Quit',
            command=self.Quit,
            width=15
        )
        QuitButton.grid(row=0, column=10)
        # closing the window shuts down the same way as Quit
        master.protocol ("WM_DELETE_WINDOW", self.Quit)

        # print status values

        self.SerialNumberVar = tk.StringVar ()
        self.SerialNumberVar.set ("-1")
        self.SerialNumberValue = tk.Label \
            (self.master, textvariable=self.SerialNumberVar)
        self.SerialNumberValue.grid (row=10,column=10) # fix me
        self.FirmwareVersionVar = tk.StringVar ()
        self.FirmwareVersionVar.set ("-1")
        self.FirmwareVersionValue = tk.Label \
            (self.master, textvariable=self.FirmwareVersionVar)
        self.FirmwareVersionValue.grid (row=11,column=10) # fix me

        # these all need to be associated to setpoints
        #self.MinimumHVVar = tk.StringVar ()
        #self.MinimumHVVar.set ("-1")
        #self.MaximumHVVar = tk.StringVar ()
        #self.MaximumHVVar.set ("-1")
        self.MinMaxHVVar = tk.StringVar ()
        self.MinMaxHVVar.set ("-1")
        
        self.MinMaxHVValue = tk.Label \
            (self.master, textvariable=self.MinMaxHVVar)
        self.MinMaxHVValue.grid (row=3,column=3)
        #self.MinimumHVValue = tk.Label \
        #    (self.master, textvariable=self.MinimumHVVar)
        #self.MinimumHVValue.grid (row=3,column=2)

        #self.MinimumEmissionCurrentVar = tk.StringVar ()
        #self.MinimumEmissionCurrentVar.set ("-1")
        #self.MaximumEmissionCurrentVar = tk.StringVar ()
        #self.MaximumEmissionCurrentVar.set ("-1")

        self.MinMaxIemVar = tk.StringVar ()
        self.MinMaxIemVar.set ("-1")
        self.MinMaxIemValue = tk.Label \
            (self.master, textvariable=self.MinMaxIemVar)
        self.MinMaxIemValue.grid (row=4, column=3)
        
        self.MonitoredVoltageVar = tk.StringVar ()
        self.MonitoredVoltageVar.set ("-1")
        self.MonitoredVoltageValue = tk.Label \
            (self.master, textvariable=self.MonitoredVoltageVar)
        self.MonitoredVoltageValue.grid (row=3, column=6)
        self.MonitoredEmissionCurrentVar = tk.StringVar ()
        self.MonitoredEmissionCurrentVar.set ("-1")
        self.MonitoredEmissionCurrentValue = tk.Label \
            (self.master, textvariable=self.MonitoredEmissionCurrentVar)
        self.MonitoredEmissionCurrentValue.grid (row=4, column=6)
        # need to make fields in the right places to display them
        
    def GuessDevice (self) :
        devices = find_usb_serial_ports ()
        print ("devices : ", devices)
        if len (devices) == 1 :
            self.device = devices[0]
            return
        elif len (devices) == 0:
            self.ErrorText = "Can't find device"
            self.UpdateErrorText ()
            return
        else :
            self.device = devices[0]
            self.ErrorText = "More than one device, using first one as guess"
            self.UpdateErrorText ()
            return
        return

    def SetDevice (self) :
        self.device = self.DeviceEntry.get ()
        # not implementing device path validation for now
        return

    def SetHV (self) :
        self.ApplySetpoint (self.HVEntry, "HV", "kV",
                            lambda value : self.ftc.SetVoltageSetpoint (value))
        return

    def SetEmissionCurrent (self):
        self.ApplySetpoint (self.EmissionCurrentEntry, "emission current",
                            "{}A".format (muchar),
                            lambda value : \
                            self.ftc.SetEmissionCurrentSetpoint (value))
        return

    # read a setpoint from an entry field and send it; any problem
    # (not connected, not a number, out of range, comms error) is shown
    # in the error field
    def ApplySetpoint (self, entry, name, unit, setter) :
        if not self.IsConnected :
            self.ErrorText = "Not connected"
            self.UpdateErrorText ()
            return
        try :
            value = float (entry.get ())
        except ValueError :
            self.ErrorText = "Invalid {} value: {!r}".format (name, entry.get ())
            self.UpdateErrorText ()
            return
        try :
            stat = setter (value)
        except Exception as e :
            stat = e
        if stat :
            self.ErrorText = "Error setting {} to {} {} ({})".format \
                (name, value, unit, stat)
            self.UpdateErrorText ()
            return
        self.SetStatusVariables ()
        return

    def Connect (self) :
        try :
            self.ftc = FTC200.FTC200 (self.device)
        except :
            self.ErrorText = "Error connecting to serial port"
            self.UpdateErrorText ()
            return
        self.IsConnected = True
        print ("Connected!")
        stat = self.ftc.UpdateStatusFull ()
        if stat :
            self.ErrorText = "Error getting status update"
            self.UpdateErrorText ()
        self.SetStatusVariables ()
        return

    # safe shutdown: turn HV off, return the controller to local
    # (front-panel) control, then close the port. Every step is attempted
    # even if an earlier one fails; failures are reported.
    def Disconnect (self) :
        if not self.ftc :
            return 0
        errors = []
        if self.IsConnected :
            try :
                if self.ftc.SetHighVoltageState (False) :
                    errors.append ("could not turn HV off")
            except Exception as e :
                errors.append ("could not turn HV off ({})".format (e))
            try :
                if self.ftc.ClearRemoteStatus () :
                    errors.append ("could not return to local control")
            except Exception as e :
                errors.append ("could not return to local control ({})"\
                               .format (e))
        self.ftc.disconnect ()
        self.IsConnected = False
        if errors :
            self.ErrorText = "Disconnect: " + "; ".join (errors)
            self.UpdateErrorText ()
            print ("WARNING: " + self.ErrorText)
            return 1
        print ("Disconnected!")
        return 0

    # Quit button and window close: shut down safely, then exit. Exits
    # even if the shutdown reported a problem (printed to the terminal).
    def Quit (self) :
        self.Disconnect ()
        self.master.quit ()
        return

    def SetStatusVariables (self) :
        self.HVVar.set ("{} kV".format (self.ftc.VoltageSetpoint))

        self.EmissionCurrentVar.set \
            ("{} {}A".format (self.ftc.EmissionCurrentSetpoint, muchar))
        self.SerialNumberVar.set \
            ("Serial Number:\t{}".format (self.ftc.SerialNumber))
        self.FirmwareVersionVar.set \
            ("Firmware Version:\t{}".format (self.ftc.FirmwareVersion))
        #self.MinimumHVVar.set (self.ftc.MinimumHV)
        #self.MaximumHVVar.set (self.ftc.MaximumVoltage)
        self.MinMaxHVVar.set \
            ("{} - {} kV".format (self.ftc.MinimumHV, self.ftc.MaximumVoltage))
        #self.MinimumEmissionCurrentVar.set (self.ftc.MinimumEmissionCurrent)
        #self.MaximumEmissionCurrentVar.set (self.ftc.MaximumEmissionCurrent)
        self.MinMaxIemVar.set \
            ("{} - {} {}A".format (self.ftc.MinimumEmissionCurrent,\
                                   self.ftc.MaximumEmissionCurrent, muchar))
        self.MonitoredVoltageVar.set \
            ("{} kV".format (self.ftc.MonitoredVoltage))
        self.MonitoredEmissionCurrentVar.set \
            ("{} {}A".format (self.ftc.MonitoredEmissionCurrent, muchar))
        return
    
    def ToggleHV (self) :
        if not self.IsConnected :
            self.ErrorText = "Not connected"
            self.UpdateErrorText ()
            return
        if self.ftc.HighVoltageState :
            try :
                self.TurnHVOff ()
            except :
                self.ErrorText = "Error turning off HV"
                self.UpdateErrorText ()
                return
        else :
            try :
                self.TurnHVOn ()
            except :
                self.ErrorText = "Error turning on HV"
                self.UpdateErrorText ()
                return
        return

    def TurnHVOn (self) :
        stat = self.ftc.SetHighVoltageState (True)
        if stat :
            raise IOError
        stat = self.ftc.UpdateStatusFull ()
        if stat :
            raise IOError
        self.SetStatusVariables ()
        return

    def TurnHVOff (self) :
        stat = self.ftc.SetHighVoltageState (False)
        if stat :
            raise IOError
        stat = self.ftc.UpdateStatusFull ()
        if stat :
            raise IOError
        self.SetStatusVariables ()
        return
    
    # periodic status poll; always reschedules itself, even after an error
    def UpdateStatus (self):
        try :
            self.RefreshStatus ()
        except Exception as e :
            self.ErrorText = "Status update failed: {}".format (e)
            self.UpdateErrorText ()
        finally :
            self.master.after (1000, self.UpdateStatus)

    def RefreshStatus (self):
        #print ("Updating Status")
        # poll first, so the indicators below show the current state
        if self.IsConnected :
            self.ftc.UpdateStatus ()
            self.SetStatusVariables ()
        if self.IsConnected :
            self.LEDcolor = "green"
        else :
            self.LEDcolor = "red"
        if not self.IsConnected or self.ftc.HighVoltageState is None :
            self.HVLEDcolor = "grey"
        elif self.ftc.HighVoltageState :
            self.HVLEDcolor = "red"
        else :
            self.HVLEDcolor = "green"
        if not self.IsConnected or self.ftc.InterlockStatus is None :
            self.InterlockLEDcolor = "grey"
        elif self.ftc.InterlockStatus :
            self.InterlockLEDcolor = "green"
        else :
            self.InterlockLEDcolor = "red"
        self.ConnectedCanvas.itemconfig(self.ConnectedLED, fill=self.LEDcolor)
        self.HVStatusCanvas.itemconfig(self.HVStatusLED, fill=self.HVLEDcolor)
        self.InterlockStatusCanvas.itemconfig\
            (self.InterlockStatusLED, fill=self.InterlockLEDcolor)

    def UpdateTicker (self) :
        self.tick_value += 1
        self.TickerVar.set ("Tick:\t{}".format (self.tick_value))
        self.master.after (1000, self.UpdateTicker)
        return
    
    def UpdateErrorText (self) :
        #print (self.ErrorText) # print to command line, serves as a log
        self.Error_Var.set ("Most recent error: {}".format(self.ErrorText))

if __name__ == "__main__":

    root = tk.Tk()
    root.title("Moxtek x-ray source control")
    app = moxtek_control_GUI(root)

    app.mainloop()

