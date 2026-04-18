# 🚀 دليل التشغيل الشامل لغواصة NEMESIS (من التسطيب للتجربة)

هذا الدليل يغطي كل خطوة، وكل أمر (Command) تحتاجه من الصفر حتى لحظة تشغيل الداشبورد في حمام السباحة لبدء القيادة.

---

## صفر. تنظيف النظام القديم (Clean Slate)
إذا كان الـ Raspberry Pi الخاص بك يحتوي على برامج سابقة للغواصة أو إقلاع تلقائي لملفات قديمة (مثل كود البايثون القديم)، يجب إزالتها أولاً لمنع التعارض والمشاكل:
1. قم بالبحث عن أي خدمة (Service) قديمة وتجريدها من التشغيل التلقائي. (قم بتغيير `old_rov.service` باسم التطبيق القديم إن وجد):
```bash
sudo systemctl stop old_rov.service
sudo systemctl disable old_rov.service
sudo rm /etc/systemd/system/old_rov.service
sudo systemctl daemon-reload
```
2. احذف أي برامج أو مجلدات قديمة كانت متعلقة بالغواصة لتنظيف مساحة الـ Raspberry Pi وتجنب التداخل الكودي مستقبلاً.

---

## المرحلة الأولى: حرق الكود على الـ ESP32
هذه الخطوة تتم مرة واحدة فقط لتهيئة متحكم المواتير.
1. قم بتوصيل الـ **ESP32** بجهاز اللابتوب.
2. افتح ملف `esp32_firmware.ino` باستخدام برنامج **Arduino IDE**.
3. تأكد من تحميل لوحات ESP32 (من Boards Manager).
4. اضغط على **Upload**.
5. *نصيحة:* تأكد أن توصيلات الـ PWM للمواتير متطابقة مع الأرقام المبينة في الكود. الآن افصل الـ ESP32 وقم بتوصيله بمدخل USB داخل الـ Raspberry Pi ليصبح جاهزاً لتلقي الأوامر.

---

## المرحلة الثانية: إعداد الـ Raspberry Pi (العقل المدبر)
قم بتشغيل الـ Raspberry Pi وتوصيله بالإنترنت لأول مرة (من أجل تنزيل المكتبات)، ثم افتح واجهة الأوامر (Terminal) ونفذ الآتي بالترتيب:

### 1- تحديث النظام وتسطيب أدوات الكاميرات (V4L2)
```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y v4l-utils cmake libjpeg8-dev gcc g++
```

### 2- تسطيب برنامج MJPG-Streamer (لبث الكاميرات بدون تأخير)
```bash
cd ~
git clone https://github.com/jacksonliam/mjpg-streamer.git
cd mjpg-streamer/mjpg-streamer-experimental
make
sudo make install
```

### 3- تسطيب مكتبات بايثون المطلوبة
```bash
sudo apt install python3-pip
pip3 install fastapi uvicorn pyserial
```

### 4- نقل الملفات وبدء التشغيل
قم بنسخ المجلد `Backend` كاملاً (الذي يحتوي على `unified_server.py` و `config.json`) وضعه في الـ Pi (مثلاً في مجلد `/home/pi/NemesisBackend`).
```bash
cd /home/pi/NemesisBackend
# لتشغيل السيرفر ورؤية السجلات أمامك (Manual Start)
python3 unified_server.py
```
> [!NOTE]
> بمجرد تشغيل الأمر السابق، سيبدأ السيرفر في التعرف على الـ ESP32 تلقائياً، وكذلك سيقوم بتمشيط منافذ الـ USB، والعثور على الكاميرات من `video0` والبدء في بثها على بورتات `8080`, `8081`, الخ..

---

## المرحلة الثالثة: إعداد التشغيل التلقائي وقت السباق (Auto-Run)
لكي لا تحتاج للدخول إلى الشاشة السوداء في كل مرة ترمي فيها الغواصة في المياه، سنجعل السكربت يشتغل فور توصيل البطارية.

1. افتح ملف الـ Service الجديد:
```bash
sudo nano /etc/systemd/system/nemesis.service
```
2. الصق فيه هذا الكود بالكامل:
```ini
[Unit]
Description=NEMESIS ROV Backend Server
After=network-online.target
Wants=network-online.target

[Service]
ExecStartPre=/bin/sleep 15
ExecStart=/usr/bin/python3 /home/pi/NemesisBackend/unified_server.py
WorkingDirectory=/home/pi/NemesisBackend
StandardOutput=inherit
StandardError=inherit
Restart=always
RestartSec=5
User=pi

[Install]
WantedBy=multi-user.target
```
3. احفظ الملف (بواسطة `Ctrl+O` ثم `Enter` ثم `Ctrl+X`).
4. قم بتفعيل الخدمة لتبدأ مع الإقلاع:
```bash
sudo systemctl enable nemesis.service
sudo systemctl start nemesis.service
```

---

## المرحلة الرابعة: ربط لابتوب الكنترول بالشبكة (الداشبورد)
هذه هي مرحلة الاستعداد للاختبار الميداني:
1. قم بربط اللابتوب الخارجي (Surface Driver) بالـ Raspberry Pi بواسطة **كابل شبكة مباشر (Ethernet)**. **يُمنع استخدام الـ Wi-Fi لتشغيل الـ GUI أو الكاميرات** لتجنب التقطيع (احتفظ باتصال الـ Wi-Fi لحالات الطوارئ، وتعديل الأكواد الجانبية بطريقة `SSH` فقط).
2. تأكد أن الـ IP الخاص بالـ Raspberry Pi هو المكتوب في ملف الكود (بشكل افتراضي قمنا بصياغته إلى `192.168.100.91`، يمكنك تغييره كما تشاء من الواجهة أو من كود HTML).
3. اوصل الـ **Gamepad** باللابتوب السطحي عن طريق الـ Bluetooth أو الكابل.
4. افتح الملف `index.html` (الموجود في فولدر `Frontend`) في متصفح براوزر جديد كأنك تفتح ملفاً عادياً.

---

## المرحلة الخامسة: التجربة (TESTING) الحية 🎮
عند فتح شاشة الداشبورد وظهور واجهة **Pre-Flight Diagnostics**:
1. **الخطوة أ:** انظر إلى `WebSocket Link` في الشاشة. يجب أن يقرأ `CONNECTED`.
2. **الخطوة ب:** انظر إلى `Serial Status` للـ ESP32 ينبغي أن يقرأ `ONLINE`.
3. **الخطوة ج:** حرّك عصا الأنالوج بالذراع، وينبغي أن تقرأ الشاشة `PAD CONNECTED`.
4. اضغط على الزر الأحمر العريض بالأسفل **(AUTHORIZE LAUNCH)**.

الآن أنت مستعد تماماً!
- **الكاميرات:** تأكد من ظهورها في جزء ה-Grid السُفلي أو اضغط على شريط `TASK CONFIGURATION`.
- **المحركات:** اضغط على رز `R1` لترفع السرعة للـ `100%` واستخدم الأسهم والأنالوج لتحريك المواتير والتأكد من الاتجاهات الصحيحة (إن كان هناك اتجاه معكوس، افتح تبويب `SETTINGS` في الداشبورد، واستخدم صناديق الحذف Inversions لإصلاحه في نفس الثانية بدون برمجة).

بالتوفيق، الغواصة الآن في تحكمك بالكامل! 🚢
