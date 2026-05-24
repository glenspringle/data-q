import sys
import socket
import time

def generateCOMND(digout,pwm):
    msg='PCRL,COMND,120'
#    msg='PCRL,COMND,120,050000,30.000,0.000,50.000,0.000,0.000,0.000,0.000,0.000,0.000,0.000,0.000,0.000,0.000\r\n'
    msg = msg + ',' + str(digout * 256)
    for i in range(1,14):
        msg = msg + ',' + str(pwm)
    checksum = 0
    for ch in msg:
        checksum = checksum ^ ord(ch)
    checksum = checksum % 256 
    sumhex = '%02X' % checksum
    msg = '$' + msg + '*' + sumhex + '\r\n'
    return msg


# ---Start of Main Loop
serverAddress = "192.168.0.121"
serverPort = 31334
serverAddressPort = (serverAddress, serverPort)
clientAddress = "192.168.0.120"
clientPort = 31330
clientAddressPort = (clientAddress, clientPort)
bufferSize = 1024


print("UDP Server Address:Port %s:%s" % (serverAddress, serverPort))
UDPServerSocket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
UDPServerSocket.bind(serverAddressPort)

print("UDP Client Address:Port %s:%s" % (clientAddress, clientPort))
UDPClientSocket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

#msgFromClient = "$PCRL,SETHZ,120,10,*42\r\n"
#bytesToSend   = str.encode(msgFromClient)
#print("Sending: %s" % msgFromClient)
#UDPClientSocket.sendto(bytesToSend, serverAddressPort)

SENSRcount=0
pwm=10
prevTime = time.time()
currentTime = prevTime
print ("Time: %f" % currentTime)
while True:
    currentTime = time.time()
    deltaTime = currentTime-prevTime

    msgFromServer = UDPServerSocket.recvfrom(bufferSize)
    msg = "Server Message: {}".format(msgFromServer[0])
    fields = msg.split(',',maxsplit=3)
    if (fields[1] == 'SENSR'):
        SENSRcount += 1
        if (SENSRcount % 10) == 0:
            print(msg)
#            print ("Time: %f" % currentTime)
    else:
        print(msg)
        print ("Time: %f" % currentTime)

    if deltaTime > 0.1:
        msg = generateCOMND(SENSRcount,pwm)
        bytesToSend   = str.encode(msg)
#        print("Sending: %s" % msg)
        UDPClientSocket.sendto(bytesToSend, clientAddressPort)
        pwm = pwm+1
        if pwm >80:
            pwm=10
#            time.sleep(20)
        prevTime = currentTime

