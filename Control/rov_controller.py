import pygame
import socket
import json
import time
import sys
import struct

def main():
    # 1. إعدادات القراءة من ملف config.json
    try:
        with open('ROV-CONTROL-2025-main\config.json', 'r') as f:
            config = json.load(f)
    except FileNotFoundError:
        print("Error: config.json file not found!")
        sys.exit(1)

    deadzone = config['joystick']['deadzone']
    update_rate = config['update_rate_hz']
    delay = 1.0 / update_rate

    # 2. إعداد شبكة الـ UDP (Dynamic from config)
    PI_ADDRESS = config.get('network', {}).get('pi_ip', "172.17.30.91")
    UDP_PORT = config.get('network', {}).get('udp_port', 5005)
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        print(f"UDP Socket Configured. Target: {PI_ADDRESS}:{UDP_PORT}")
    except Exception as e:
        print(f"UDP Socket Error: {e}")
        sys.exit(1)

    # 3. إعداد يد التحكم (Pygame Joystick)
    pygame.init()
    pygame.joystick.init()

    if pygame.joystick.get_count() == 0:
        print("No Joystick detected. Please connect your PS5 Controller.")
        sys.exit(1)

    joystick = pygame.joystick.Joystick(0)
    print(f"Joystick connected: {joystick.get_name()}")

    # دالة تطبيق الـ Deadzone
    def apply_deadzone(val, dz):
        if abs(val) < dz:
            return 0.0
        # إعادة تعيين النطاق ليصبح ناعماً ومستمراً من 0 إلى 1 بعد الـ Deadzone
        sign = 1 if val > 0 else -1
        return sign * ((abs(val) - dz) / (1.0 - dz))

    print(f"System Ready. Initializing in KILLED state. Press (O) to Arm.")

    # نظام الأمان يبدأ دائماً بـ False (وضع KILLED)
    control_active = False

    try:
        while True:
            # تحديث أحداث الـ Pygame لقراءة ذراع التحكم بشكل مستمر
            pygame.event.pump()

            # 1. نظام الأمان (Start / Kill Switch)
            if joystick.get_button(1):  # زر الدائرة يفعل التحكم (ACTIVE)
                control_active = True
            if joystick.get_button(2):  # زر المربع يوقف التحكم (KILLED)
                control_active = False

            # قراءة المحاور (المحور 5 هو محور R2 في PS5/PS4)
            r2_axis = joystick.get_axis(5)
            
            # التحكم في السرعة (Throttle Modifier)
            # محور R2 يعطي من -1.0 (غير مضغوط) إلى 1.0 (مضغوط كامل)
            # نريد تحويل النطاق من [-1, 1] إلى [0.5, 1.0] ليعطي سرعة من 50% إلى 100%
            speed_multiplier = 0.5 + ((r2_axis + 1.0) / 4.0)

            if not control_active:
                # وضع KILLED - تجاهل الذراع وإرسال أصفار
                status = "KILLED"
                x, y, yaw, heave = 0.0, 0.0, 0.0, 0.0
                packed_data = struct.pack('<BffffB', 0xA5, 0.0, 0.0, 0.0, 0.0, 0x5A)
                sock.sendto(packed_data, (PI_ADDRESS, UDP_PORT))
            else:
                # وضع ACTIVE
                status = "ACTIVE"
                # 2. توزيع أذرع التحكم (Sticks Mapping)
                sway_axis = joystick.get_axis(0)    # الريشة اليسرى - المحور الأفقي 0 (يمين/يسار)
                surge_axis = -joystick.get_axis(1)  # الريشة اليسرى - المحور الرأسي 1 (معكوس)
                yaw_axis = joystick.get_axis(2)     # الريشة اليمنى - المحور الأفقي 2 (دوران)
                heave_axis = -joystick.get_axis(3)  # الريشة اليمنى - المحور الرأسي 3 (معكوس للغطس/الصعود)

                # تطبيق الـ Deadzone ومعامل السرعة
                x = apply_deadzone(surge_axis, deadzone) * speed_multiplier
                y = apply_deadzone(sway_axis, deadzone) * speed_multiplier
                yaw = apply_deadzone(yaw_axis, deadzone) * speed_multiplier
                heave = apply_deadzone(heave_axis, deadzone) * speed_multiplier

                # إرسال البيانات عبر UDP بصيغة (Binary/Struct)
                packed_data = struct.pack('<BffffB', 0xA5, float(x), float(y), float(yaw), float(heave), 0x5A)
                sock.sendto(packed_data, (PI_ADDRESS, UDP_PORT))

            # تحديث الطباعة (Dashboard المتطورة)
            speed_pct = int(speed_multiplier * 100)
            # استخدام end='\r' للتحديث بنفس السطر
            print(f"[{status}] Speed: {speed_pct:3}% | Surge: {x:6.2f} | Sway: {y:6.2f} | Yaw: {yaw:6.2f} | Heave: {heave:6.2f}      ", end='\r', flush=True)

            # انتظار الفترة الزمنية لتطابق الـ Update Rate
            time.sleep(delay)

    except KeyboardInterrupt:
        print("\nStopping ROV Control...")
    finally:
        # التوقف الآمن بإرسال أصفار لجميع المحركات قبل إغلاق البرنامج بصيغة (Binary)
        try:
            packed_data = struct.pack('<BffffB', 0xA5, 0.0, 0.0, 0.0, 0.0, 0x5A)
            sock.sendto(packed_data, (PI_ADDRESS, UDP_PORT))
            sock.close()
        except:
            pass
        pygame.quit()

if __name__ == "__main__":
    main()
