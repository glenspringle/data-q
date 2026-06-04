import socket
import struct
from time import time
from collections import deque

VOLTAGE_RANGE_10V = 0x0
VOLTAGE_RANGE_5V = 0x1
VOLTAGE_RANGE_2_5V = 0x2
VOLTAGE_RANGE_1V = 0x3
VOLTAGE_RANGE_0_5V = 0x4
VOLTAGE_RANGE_0_2V = 0x5

OVERSAMPLE_MODE_LAST_POINT = 0
OVERSAMPLE_MODE_AVERAGE = 1
OVERSAMPLE_MODE_MAXIMUM = 2
OVERSAMPLE_MODE_MINIMUM = 3

# These are used in the test/verification script run if you call this directly
_NUM_SAMPLES = 5000
_SRATE = 2000
_DEC = 250
_DECA = 1
_OVERSAMPLE_MODE = OVERSAMPLE_MODE_AVERAGE
_VOLTAGE_RANGE = VOLTAGE_RANGE_5V

class DataQ():
    DEFAULT_CLIENT_PORT = 1234
    DISCOVER_PORT = 1235
    CMD_PORT = 51235

    CMD_TYPE_REQ = 0x31415926
    CMD_TYPE_REP = 0x21712818
    CMD_TYPE_ADC = 0x14142135

    CMD_CONNECT = 10
    CMD_START = 1
    CMD_DISCONNECT = 11
    CMD_KEEPALIVE = 12
    CMD_SHARED = 13

    BROADCAST_RATE = 2.0  # Seconds between discovery broadcasts
    KEEPALIVE_TIMEOUT = 8.0  # As defined by manufacturer, KEEPALIVE must be sent within every 8 seconds after CMD_START or device resets
    ADC_TIMEOUT = 4.0  # Some reasonable time to expect ADC data after configuration
    PRINT_TIMEOUT = 10.0  # Some reasonable time to expect ADC data after configuration

    ST_OFF = 0
    ST_DISCOVER = 1
    ST_CONFIGURE = 2
    ST_RUNNING = 3

    def __init__(self, ip="0.0.0.0", port=1234, device_ip=None, group_id=1, srate=2000, dec=250, deca=1, oversample_mode=OVERSAMPLE_MODE_AVERAGE, voltage_range=VOLTAGE_RANGE_5V):
        self.ip = ip
        self.port = port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.sock.setblocking(0)
        self.sock.bind((ip, port))

        self.srate = srate
        self.dec = dec
        self.deca = deca

        self.waiting_response = False
        self.last_event = 0
        self.last_keepalive = time()
        self.last_print_time = time()
        self.v3mV_prev = -10000
        self.pumpCount = 0


        self.adc_func = False
        self.cmd_func = False
        self.group_id = group_id  # If this is set to zero, device will not respond to anything but 'connect'!
        self.cmd_queue = deque()  # Thread-safe queue to pass data around. Here its used to

        self.device_model = ""
        self.device_revision = "0.00"
        self.device_serialnum = "00000000"

        self.oversample_mode = oversample_mode & 0x3
        self.voltage_range = voltage_range & 0x7

        if device_ip == None:
            self.static_ip = False
            self.state = self.ST_DISCOVER
        else:
            self.static_ip = True
            self.state = self.ST_CONFIGURE
            self.device_ip = device_ip
            self._connect()
            self.last_event = time()

        print("Configuration Sample Rate: " + str(60000000 / (self.srate * self.dec * self.deca)) + " samples / sec")


    def send_cmd(self, value, group_id=None, payload="", arg0=0, arg1=0, arg2=0, callback=False, resp=True):
        if group_id == None:
            group_id = self.group_id
        self.cmd_queue.appendleft({'group':group_id, 'value':value, 'arg0': arg0, 'arg1': arg1, 'arg2': arg2, 'payload': payload, 'resp': resp, 'callback': callback})


    def set_adc_callback(self, func):
        """ Called when sample data is received, is passed decoded sample data packet values"""
        self.adc_func = func


    def cmds_pending(self):
        if self.waiting_response or (len(self.cmd_queue) > 0):
            return True
        else:
            return False


    def update(self):
        current_time = time()

        if self.state == self.ST_DISCOVER:
            if self._receive_discover():
                self.state = self.ST_CONFIGURE
                self._connect()
                self.last_event = current_time

            elif (current_time - self.last_event) > self.BROADCAST_RATE:
                self._send_discover()
                self.last_event = current_time

        elif self.state == self.ST_CONFIGURE:
            if not self.cmds_pending():
                self.state = self.ST_RUNNING
                self.last_keepalive = current_time
                self.last_event = current_time

            elif self.waiting_response:
                if self._receive_cmd_resp():
                    self.last_event = current_time
                    self.waiting_response = False

                # KEEPALIVE_TIMEOUT is used here because if the device isn't responding it takes the KEEPALIVE_TIMEOUT period
                # Before it will respond again. This can be shortened by calling "DISCONNECT" *HOWEVER* do not do so!!!
                # Using "DISCONNECT" on non-connected DI4108 will not be responded to, and will cause a loop of non-response.
                elif self.waiting_response and ((current_time - self.last_event) > self.KEEPALIVE_TIMEOUT):
                    self.waiting_response = False
                    self.last_event = current_time
                    if self.static_ip:
                        self._connect()
                        self.state = self.ST_CONFIGURE
                    else:
                        self._send_discover()
                        self.state = self.ST_DISCOVER
                    print("Device Timeout!! Attempting recovery")
            else:
                # Send out another message
                cmd = self.cmd_queue.pop()
                self.waiting_response = self._send_cmd(cmd)
                self.last_event = current_time

        elif self.state == self.ST_RUNNING:
        
            if self._receive_adc_msg():
                self.last_event = current_time

                 
            # Check if we lost the ADC
            if ((current_time - self.last_event) > self.PRINT_TIMEOUT):
                self.last_event = current_time
                if self.static_ip:
                    self._connect()
                    self.state = self.ST_CONFIGURE
                else:
                    self._send_discover()
                    self.state = self.ST_DISCOVER
                print("No ADC samples received!! Attempting re-discovery")

            # Lets not push the keep-alive, send when we've used up half the time
            if ((current_time - self.last_keepalive) > (self.KEEPALIVE_TIMEOUT/2)):
                self._send_keepalive()
                self.last_keepalive = current_time

    def _connect(self):
        # Add some messages to the queue
        self.cmd_queue.clear()

        # self.send_cmd(value=self.CMD_DISCONNECT)  # Sending this first fixes issue on quick disconnect/connect sequences
        self.send_cmd(value=self.CMD_CONNECT, arg0=0, arg1=2, arg2=0)
        self.send_cmd(value=self.CMD_SHARED, payload="info 1", callback=self._set_device_model)
        self.send_cmd(value=self.CMD_SHARED, payload="info 2", callback=self._set_device_revision)
        self.send_cmd(value=self.CMD_SHARED, payload="info 6", callback=self._set_device_serialnum)

        self.send_cmd(value=DataQ.CMD_SHARED, payload="encode 0")
        for n in range(8):
            self.send_cmd(value=DataQ.CMD_SHARED, payload="slist {ch} {value:d}".format(ch=n, value=(self.voltage_range << 8)|n))

        for n in range(8):
            self.send_cmd(value=DataQ.CMD_SHARED, payload="filter {ch} {mode}".format(ch=n, mode=self.oversample_mode))

        # Packets per second = 60,000,000 / (srate * deca * dec)
        # 60 000 000 / (400 * 200 * 500) = 30hz update rate
        self.send_cmd(value=DataQ.CMD_SHARED, payload="dec " + str(self.dec)) # dec range is 1 - 512
        self.send_cmd(value=DataQ.CMD_SHARED, payload="deca " + str(self.deca)) # deca range is 1 - 40000
        self.send_cmd(value=DataQ.CMD_SHARED, payload="srate " + str(self.srate))  # srate range is 375-65535
        self.send_cmd(value=DataQ.CMD_SHARED, payload="ps 0")  # 16 byte packets, 8 channels x 2 bytes per channel = 16. So this sends at maximum rate with no delay
        self.send_cmd(value=DataQ.CMD_START, payload="start 0", resp=False)

    def _set_device_model(self, payload):
        self.device_model = payload.replace('info 1 ', '')
        print("Device Model: "  + self.device_model)

    def _set_device_revision(self, payload):
        # 'info 2' gives response in hex, and needs to be converted
        revision = int(payload.replace('info 2 ', ''), 16)
        self.device_revision = str(revision)[0:-2] + '.' + str(revision)[-2:]
        print("Device Revision: " + self.device_revision)

    def _set_device_serialnum(self, payload):
        self.device_serialnum = payload.replace('info 6 ', '')[0:8]
        print("Device Serial: " + self.device_serialnum)

    def _send_cmd(self, cmd):
        msg = struct.pack("<IIIIII" + str(len(cmd['payload'])) + "sc", self.CMD_TYPE_REQ, cmd['group'], cmd['value'], cmd['arg0'], cmd['arg1'], cmd['arg2'], cmd['payload'].encode(), b'\0')
        self.sock.sendto(msg, (self.device_ip, self.CMD_PORT))
        if 'callback' in cmd:
            self.cmd_func = cmd['callback']
        else:
            self.cmd_func = False

        return cmd['resp']


    def _receive_cmd_resp(self):
        try:
            data, addr = self.sock.recvfrom(1024)
            if addr[0] != self.device_ip:
                # Ignore messages from devices that aren't ours
                print("IP mismatch " + str(addr[0]) + " " + str(self.device_ip))
                return False

            resp_type, groupid, order, payload_len = struct.unpack_from("<IIII", data, 0)

            # Not the message we were looking for
            if resp_type != self.CMD_TYPE_REP:
                if resp_type == self.CMD_TYPE_ADC and self.state == self.ST_RUNNING:
                    self._process_adc_msg(data)
                return False

            payload, = struct.unpack_from("<" + str(payload_len) + "s", data, 16)

            # Remove the extra characters DataQ appends (\r\0)
            payload = payload.decode()[:-2]

            if self.cmd_func:
                self.cmd_func(payload)

            return True

        except BlockingIOError:
            return False

    def _send_discover(self):
        msg = b"dataq_instruments " + str(self.port).encode()
        self.sock.sendto(msg, ("255.255.255.255", self.DISCOVER_PORT))

    def _receive_discover(self):
        try:
            data, addr = self.sock.recvfrom(1024)
            self.device_ip = addr[0]
            # Documentation is incorrect for "discovery" packet response, it gives FW directly, not in hex
            try:
                # If this decode fails, well, we actually very very likely got a response of some kind from the device. Kinda good enough!
                print("DISCOVERED DEVICE: " + data.decode())
            except:
                pass

            return True
        except BlockingIOError:
            pass

        return False

    def _receive_adc_msg(self):
        try:
            data, addr = self.sock.recvfrom(1024)
            if addr[0] != self.device_ip:
                # Ignore messages from devices that aren't ours
                print("IP mismatch " + str(addr[0]) + " " + str(self.device_ip))
                return False

            return self._process_adc_msg(data)

        except BlockingIOError:
            pass

    def _process_adc_msg(self, data):
        v1Min=-1.0
        resp_type, groupid, order, ccount, payload_samples = struct.unpack_from("<IIIII", data, 0)
        if resp_type != self.CMD_TYPE_ADC:
            print("Invalid ADC Stream Type " + str(resp_type))
            return False

        if groupid != self.group_id:
            print("Invalid Group ID: " + str(groupid) + ". Should be " + str(self.group_id))
            return False

        adc_values = []
        for n in range(payload_samples):
            value, = struct.unpack_from("<h", data, 20 + (2*n))
            adc_values.append(value)
 
        current_time=time()
        v1=adc_values[0]*5/32768
        v2=adc_values[1]*5/32768
        v3=adc_values[2]*5/32768
        v4=adc_values[3]*5/32768
        v3mV=v3*1000
        if ((current_time - self.last_print_time) > self.ADC_TIMEOUT and v3mV <= 20):
#            print (f"CH1(V):{v1:.3f} CH2(V):{v2:.3f} CH3(V):{v3:.3f} CH4(V):{v4:.3f} Time:{current_time:.2f}")
            self.last_print_time = current_time

        if (v3mV > 20):
            if (self.v3mV_prev <=20):
#                print (f"Time CH1(V) CH2(V) CH3(mV)")
                self.startPulseTime=current_time
                self.currentSum=0
                self.sampleCount=0
#            print (f"{current_time:.2f} {v1:.3f} {v2:.3f} {v3mV:.1f}")
            self.currentSum+=v3mV
            self.sampleCount+=1
                
        if ((self.v3mV_prev > 20) and (v3mV <=20)):
            self.pumpCount += 1
            pulseWidth= 1000*(current_time-self.startPulseTime)
            currentSum_mAhr=self.currentSum*pulseWidth/self.sampleCount/3600/1000
            averageCurrent_mA=self.currentSum/self.sampleCount
            print (f"Count:{self.pumpCount} PW(msec):{pulseWidth:.1f} Sum(mAhr):{currentSum_mAhr:.5f} Current(mA):{averageCurrent_mA:.1f} CH1(V):{v1:.3f} CH2(V):{v2:.3f} CH3(V):{v3:.3f} CH4(V):{v4:.3f}")
        self.v3mV_prev = v3mV

        if self.adc_func:
            self.adc_func((ccount, payload_samples, adc_values))

        return True

    def _send_keepalive(self):
        msg = struct.pack("<IIIIIIc", self.CMD_TYPE_REQ, self.group_id, self.CMD_KEEPALIVE, 0, 0, 0, b'\0')
        self.sock.sendto(msg, (self.device_ip, self.CMD_PORT))

if __name__=="__main__":
    from threading import Thread
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation


    adc_queue = deque()
    xdata = []
    ydata = [[], [], [], [], [], [], [], []]

    def adc_thread(args=None):

        def acquire_data(data):
            global adc_queue

            adc_queue.appendleft(data)

        di4108 = DataQ("0.0.0.0", DataQ.DEFAULT_CLIENT_PORT, srate=_SRATE, dec=_DEC, deca=_DECA, oversample_mode=_OVERSAMPLE_MODE, voltage_range=_VOLTAGE_RANGE)
        di4108.set_adc_callback(acquire_data)
        while True:
            di4108.update()

    t = Thread(target=adc_thread, args=[])
    t.daemon = True
    t.start()

    plt.style.use('dark_background')

    fig, ax = plt.subplots(figsize=(10, 10))
    ln = ax.plot([], [], [], [], [], [], [], [], [], [], [], [], [], [], [], [])

    fig.subplots_adjust(left=0.00, bottom=0.00, right=1, top=1)
    ax.margins(x=0, y=0)

    ax.set_ylim(-35000, 35000)
    ax.set_xlim(0, _NUM_SAMPLES)
    plt.tight_layout()

    last_ccount = 0

    def init():
        return ln

    def update(frame):
        global xdata
        global ydata
        global ln
        global adc_queue

        global last_ccount

        num_items = len(adc_queue)
        if num_items > 0:
            for n in range(0, num_items):
                values = adc_queue.pop()

                if values[0] < last_ccount:
                    xdata = []
                    for ch in range(8):
                        ydata[ch] = []

                last_ccount = values[0]

                xdata.append(values[0])
                for ch in range(8):
                    ydata[ch].append(values[2][ch])

            for ch in range(8):
                ln[ch].set_data(xdata, ydata[ch])

            if len(xdata) > _NUM_SAMPLES:
                xdata = xdata[-_NUM_SAMPLES:]
                for ch in range(8):
                    ydata[ch] = ydata[ch][-_NUM_SAMPLES:]

            ax.set_xlim(values[0]-_NUM_SAMPLES, values[0])

        return ln

    ani = FuncAnimation(fig, update, init_func=init, blit=True, cache_frame_data=False, interval=50)

    plt.legend(ln, ['CH0', 'CH1', 'CH2', 'CH3', 'CH4', 'CH5', 'CH6', 'CH7'])
    plt.show()
 