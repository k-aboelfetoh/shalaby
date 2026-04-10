import socket
import serial
import sys
import struct

def main():
    UDP_IP = "0.0.0.0"
    UDP_PORT = 5005

    # 1. Bind UDP Socket
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind((UDP_IP, UDP_PORT))
        print(f"UDP Server listening on {UDP_IP}:{UDP_PORT}")
    except Exception as e:
        print(f"Failed to bind UDP socket: {e}")
        sys.exit(1)

    # 2. Initialize Serial Connection
    try:
        ser = serial.Serial('/dev/ttyUSB0', 115200, timeout=0.1)
        print("Serial port /dev/ttyUSB0 opened successfully at 115200 baud.")
    except serial.SerialException as e:
        print(f"Failed to open serial port: {e}")
        sock.close()
        sys.exit(1)

    # 3. Main Loop
    sock.settimeout(0.5)
    stop_packet = struct.pack('<BffffB', 0xA5, 0.0, 0.0, 0.0, 0.0, 0x5A)

    try:
        print("Ready to receive and forward packets to ESP32...")
        while True:
            try:
                # Receive UDP packets
                data, addr = sock.recvfrom(1024)
                # Immediately write raw data to Serial port
                ser.write(data)
                ser.flush()
            except socket.timeout:
                print("UDP Timeout: No data received from laptop. Stopping motors...")
                ser.write(stop_packet)
                ser.flush()

    except KeyboardInterrupt:
        print("\nKeyboardInterrupt caught. Stopping server...")
    finally:
        # Cleanly send zeroes before closing
        try:
            print("Sending kill signal to ESP32...")
            ser.write(stop_packet)
            ser.close()
        except Exception as e:
            print(f"Error during serial cleanup: {e}")
        
        try:
            sock.close()
        except:
            pass
        print("Shutdown complete.")

if __name__ == "__main__":
    main()
