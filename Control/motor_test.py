import pygame
import serial
import json
import time
import sys

def main():
    # Load config file
    try:
        with open('ROV-CONTROL-2025-main\\config.json', 'r') as f:
            config = json.load(f)
    except FileNotFoundError:
        print("Error: config.json file not found! Using default values.")
        config = {'serial': {'port': 'COM5', 'baudrate': 115200}, 'update_rate_hz': 20}

    port = config.get('serial', {}).get('port', 'COM5')
    baudrate = config.get('serial', {}).get('baudrate', 115200)
    update_rate = config.get('update_rate_hz', 20)
    delay = 1.0 / update_rate

    # Setup serial connection
    try:
        ser = serial.Serial(port, baudrate, timeout=0.1)
        print(f"Connected to ESP32 on {port} at {baudrate} baud.")
    except Exception as e:
        print(f"Serial Connection Error: {e}")
        sys.exit(1)

    # Initialize Pygame and Joystick
    pygame.init()
    pygame.joystick.init()

    if pygame.joystick.get_count() == 0:
        print("No Joystick detected. Please connect your PS5 Controller.")
        sys.exit(1)

    joystick = pygame.joystick.Joystick(0)
    print(f"Joystick connected: {joystick.get_name()}")
    print("--- MOTOR TEST MODE ---")
    print("Hold Cross(X)   -> FL Motor")
    print("Hold Circle(O)  -> FR Motor")
    print("Hold Square(SQ) -> RL Motor")
    print("Hold Triangle   -> RR Motor")
    print("Hold L1         -> VL Motor")
    print("Hold R1         -> VR Motor")

    try:
        while True:
            pygame.event.pump()

            # Default values (STOP at 1500)
            pwm = [1500, 1500, 1500, 1500, 1500, 1500]
            testing_msg = "All Motors Stopped"

            # Check buttons for mapping
            if joystick.get_button(0): # Cross (X)
                pwm[0] = 1700
                testing_msg = "Testing Motor: Front Left (FL)"
            elif joystick.get_button(1): # Circle
                pwm[1] = 1700
                testing_msg = "Testing Motor: Front Right (FR)"
            elif joystick.get_button(2): # Square
                pwm[2] = 1700
                testing_msg = "Testing Motor: Rear Left (RL)"
            elif joystick.get_button(3): # Triangle
                pwm[3] = 1700
                testing_msg = "Testing Motor: Rear Right (RR)"
            elif joystick.get_button(4): # L1
                pwm[4] = 1700
                testing_msg = "Testing Motor: Vertical Left (VL)"
            elif joystick.get_button(5): # R1
                pwm[5] = 1700
                testing_msg = "Testing Motor: Vertical Right (VR)"

            # Create data string: FL,FR,RL,RR,VL,VR
            data_str = f"{pwm[0]},{pwm[1]},{pwm[2]},{pwm[3]},{pwm[4]},{pwm[5]}\n"
            ser.write(data_str.encode('utf-8'))

            # Print status to dashboard
            print(f"[{testing_msg.ljust(35)}] | Sending: {data_str.strip()}      ", end='\r', flush=True)

            time.sleep(delay)

    except KeyboardInterrupt:
        print("\nStopping Motor Test...")
    finally:
        # Tidy up and ensure stop signal
        try:
            ser.write(b"1500,1500,1500,1500,1500,1500\n")
            ser.close()
        except:
            pass
        pygame.quit()

if __name__ == "__main__":
    main()
