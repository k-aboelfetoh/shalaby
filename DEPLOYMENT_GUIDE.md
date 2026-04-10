# NEMESIS ROV - Deployment Guide
### Unified Low-Latency LAN Architecture

This guide covers setting up the new unified architecture on the Raspberry Pi and connecting it with your Laptop. It transforms the system from manually executed scripts to an automated, background-service workflow.

يغطي هذا الدليل إعداد البنية الموحدة الجديدة على جهاز الـ Raspberry Pi وربطه بالحاسوب المحمول (Laptop). يعمل هذا التحديث على تحويل نظامك من إخراج يدوي للأكواد إلى نظام خدمة تعمل في الخلفية تلقائياً.

---

## 1. Prerequisites / المتطلبات الأساسية

Connect to your Raspberry Pi via SSH. Install the required Python packages globally or in a virtual environment.
قم بالاتصال بالـ Raspberry Pi عبر SSH، ثم قم بتثبيت حزم بايثون المطلوبة:

```bash
sudo apt update
sudo apt install python3-pip
pip3 install fastapi uvicorn websockets pyserial
```
*(Note: If PIP restricts global installation on newer Pi OS versions, you can append `--break-system-packages` to the pip command, or create a virtual environment).*

## 2. Setting a Static IP on Raspberry Pi / إعداد IP ثابت

Your laptop and Raspberry Pi must be connected directly via an Ethernet cable. We need to assign a static IP to the Pi so the `index.html` frontend always knows where to connect (`ws://192.168.1.100:8000/ws/control`).

يجب أن يكون اللابتوب والـ Raspberry Pi متصلين مباشرة بكابل شبكة (Ethernet). سنقوم بتحديد عنوان IP ثابت للـ Pi حتى تتمكن واجهة الويب من العثور عليه بشكل دائم.

1. Edit the DHCP configuration file (assuming standard Raspberry Pi OS):
   قم بتعديل ملف إعدادات الشبكة:
   ```bash
   sudo nano /etc/dhcpcd.conf
   ```
2. Add the following lines to the very bottom:
   أضف السطور التالية في الأسفل تماماً:
   ```text
   interface eth0
   static ip_address=192.168.1.100/24
   ```
3. Save the file (`Ctrl+O`, `Enter`, `Ctrl+X`) and reboot the Pi:
   احفظ الملف وأعد تشغيل الـ Pi:
   ```bash
   sudo reboot
   ```

*⚠️ Laptop Setup: On your Windows/Linux laptop, you must also set a static IP for your Ethernet adapter in the exact same subnet (e.g., `192.168.1.101`).*
*⚠️ إعداد اللابتوب: ستحتاج أيضاً إلى ضبط IP ثابت لمنفذ الإيثرنت في اللابتوب ضمن نفس النطاق ليتمكن من الاتصال (مثلاً 192.168.1.101).*

## 3. Running the Server as a Background Service / تشغيل السيرفر كخدمة

Make sure the newly created `unified_server.py` is located in `/home/pi/NEMESIS/`. This ensures the systemd service can locate it.

تأكد أن ملف السيرفر الموحد الجديد `unified_server.py` موجود في مسار مساحة العمل مثل `/home/pi/NEMESIS/`.

1. Copy the provided `rov.service` to the systemd directory:
   قم بنسخ ملف الخدمة إلى مجلد النظام:
   ```bash
   sudo cp rov.service /etc/systemd/system/
   ```
2. Reload systemd, and enable the service so it starts inherently upon every OS boot:
   أعد تحميل النظام وقم بتفعيل الخدمة لتعمل تلقائياً عند التشغيل:
   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable rov.service
   ```
3. Start the service physically right now:
   شغل الخدمة الآن:
   ```bash
   sudo systemctl start rov.service
   ```
4. Verify the server is running correctly and that it successfully found the ESP32 on `/dev/ttyUSB0`:
   تأكد أنها تعمل وتفقد أي أخطاء متعلقة بمنفذ الـ Serial:
   ```bash
   sudo systemctl status rov.service
   ```

## 4. How to Run & Test from Laptop / كيفية التشغيل والاختبار من اللابتوب

Now that the backend is permanently orchestrated onto the Pi, all control operates directly via the browser frontend.

بما أن النظام الخلفي يعمل الآن بشكل كامل وتلقائي على الـ Pi، فإن النظام كله يدار عن طريق المتصفح فقط وبدون الحاجة لفتح الأكواد (Terminal).

1. Ensure the ESP32 is plugged into the Raspberry Pi's USB port.
   تأكد من توصيل الـ ESP32 بـ Pi عبر الـ USB.
2. Ensure your PS5 controller is connected to your Laptop (via Bluetooth or USB wire).
   تأكد من توصيل الجوي ستيك باللابتوب بشكل صحيح.
3. Open the newly updated `index.html` file in a modern browser (Google Chrome, Edge, or Firefox). Ensure you've modified the `PI_IP` variable inside the script tag if your Pi IP is anything other than `192.168.1.100`.
   افتح ملف الواجهة من المتصفح (ولا تنس تغيير عنوان الـ IP في كود الـ HTML إذا كان مختلفاً عن 192.168.1.100).
4. Physically press any button on the PS5 controller—the PAD status tag will change to **GREEN (CONNECTED)**.
   اضغط أي زر، سيتحول لون حالة يد التحكم إلى الأخضر.
5. If the Laptop and Pi are connected correctly via Ethernet, the WS status indicator will be **GREEN (ONLINE)**, and the precise Pi CPU temperature will stream back consistently.
   إذا كان الاتصال السلكي ناجحاً، ستُقرأ حرارة معالج الـ Pi فوراً وتتحول حالة الاتصال للسيرفر للون الأخضر.
6. Press the **Circle Button** (PS5 standard button 1) on your controller to "Arm" the ROV. Use the joysticks to move and watch the DOM telemetry bars reflect the axes dynamically.
   اضغط دائرة للتشغيل، واستخدم عصا التحكم للحركة ولاحظ تغير الشاشة ومعدل السرعة أمام عينيك استجابةً للمطابقة الفورية في الإشارة.
