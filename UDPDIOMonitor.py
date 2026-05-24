import sys
import socket
import time

def generateCOMND(digout,pwm):
    msg='PCRL,COMND,120'
#    msg='PCRL,COMND,120,050000,30.000,0.000,50.000,0.000,0.000,0.000,0.000,0.000,0.000,0.000,0.000,0.000,0.000\r\n'
    msg = msg + ',' + str(digout)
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

#serverAddress = "192.168.0.21"
#serverPort = 32331
#serverAddressPort = (serverAddress, serverPort)
#clientAddress = "192.168.0.42"
#clientPort = 32330
#clientAddressPort = (clientAddress, clientPort)
bufferSize = 1024


print("UDP Server Address:Port %s:%s" % (serverAddress, serverPort))
UDPServerSocket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
UDPServerSocket.bind(serverAddressPort)

print("UDP Client Address:Port %s:%s" % (clientAddress, clientPort))
UDPClientSocket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

QRYVcount=0
QRYDcount=0
QRYAcount=0
QRYPcount=0
QRYRcount=0
SENSRcount=0

pwm=10
prevTime = time.time()
currentTime = prevTime
print ("Time: %f" % currentTime)
sendString = True
while True:
    currentTime = time.time()
    deltaTime = currentTime-prevTime

    msgFromServer = UDPServerSocket.recvfrom(bufferSize)
    msg = format(msgFromServer[0])
    fields = msg.split(',',maxsplit=3)
    if (fields[1] == 'SENSR'):
        SENSRcount += 1
        if (SENSRcount % 100) == 0:
            sendString = True
    elif (fields[1] == 'QRYV'):
        QRYVcount += 1
        sendString = True
    elif (fields[1] == 'QRYD'):
        QRYDcount += 1
        sendString = True
    elif (fields[1] == 'QRYA'):
        QRYAcount += 1
        sendString = True
    elif (fields[1] == 'QRYP'):
        QRYPcount += 1
        sendString = True
    elif (fields[1] == 'QRYR'):
        QRYRcount += 1
        sendString = True

    if (sendString == True):
        print('S:' + str(SENSRcount) + ' V:' +str(QRYVcount) + ' D:' + str(QRYDcount) + ' A:' + str(QRYAcount) + ' P:' + str(QRYPcount) + ' R:' + str(QRYRcount))
        sendString = False
        
#    print(fields[0])
#    print(fields[1])
#    print(fields[2])


    if deltaTime > 0.1:
        msg = generateCOMND(SENSRcount,pwm)
        bytesToSend   = str.encode(msg)
#        print("Sending: %s" % msg)
        UDPClientSocket.sendto(bytesToSend, clientAddressPort)
        pwm = pwm+1
        if pwm >80:
            pwm=10
#            print ('Sleeping')
#            time.sleep(5)
        prevTime = currentTime
 