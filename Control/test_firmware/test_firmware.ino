#include <ESP32Servo.h>

// تعريف كائنات المحركات الستة
Servo motorFL; // Front Left
Servo motorFR; // Front Right
Servo motorRL; // Rear Left
Servo motorRR; // Rear Right
Servo motorVL; // Vertical Left
Servo motorVR; // Vertical Right

// أرقام الـ Pins المخصصة على الـ ESP32 
const int pinFL = 13;
const int pinFR = 12;
const int pinRL = 14;
const int pinRR = 27;
const int pinVL = 26;
const int pinVR = 25;

const int STOP_PWM = 1500;

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(10); 

  ESP32PWM::allocateTimer(0);
  ESP32PWM::allocateTimer(1);
  ESP32PWM::allocateTimer(2);
  ESP32PWM::allocateTimer(3);

  // تعيين التردد القياسي
  motorFL.setPeriodHertz(50);
  motorFR.setPeriodHertz(50);
  motorRL.setPeriodHertz(50);
  motorRR.setPeriodHertz(50);
  motorVL.setPeriodHertz(50);
  motorVR.setPeriodHertz(50);

  // ربط الدبابيس
  motorFL.attach(pinFL, 1000, 2000);
  motorFR.attach(pinFR, 1000, 2000);
  motorRL.attach(pinRL, 1000, 2000);
  motorRR.attach(pinRR, 1000, 2000);
  motorVL.attach(pinVL, 1000, 2000);
  motorVR.attach(pinVR, 1000, 2000);

  // === خطوة الـ Arming الحتمية ===
  // إرسال 1500 لمدة 3 ثواني
  motorFL.writeMicroseconds(STOP_PWM);
  motorFR.writeMicroseconds(STOP_PWM);
  motorRL.writeMicroseconds(STOP_PWM);
  motorRR.writeMicroseconds(STOP_PWM);
  motorVL.writeMicroseconds(STOP_PWM);
  motorVR.writeMicroseconds(STOP_PWM);

  delay(3000); 
}

void loop() {
  if (Serial.available() > 0) {
    String data = Serial.readStringUntil('\n');

    // استخراج 6 قيم مفصولة بفاصلة
    int c1 = data.indexOf(',');
    int c2 = data.indexOf(',', c1 + 1);
    int c3 = data.indexOf(',', c2 + 1);
    int c4 = data.indexOf(',', c3 + 1);
    int c5 = data.indexOf(',', c4 + 1);

    if (c1 > 0 && c2 > 0 && c3 > 0 && c4 > 0 && c5 > 0) {
      int pwmFL = data.substring(0, c1).toInt();
      int pwmFR = data.substring(c1 + 1, c2).toInt();
      int pwmRL = data.substring(c2 + 1, c3).toInt();
      int pwmRR = data.substring(c3 + 1, c4).toInt();
      int pwmVL = data.substring(c4 + 1, c5).toInt();
      int pwmVR = data.substring(c5 + 1).toInt();

      // ===========================================
      // == إرسال الإشارات للمحركات مباشرة (No Mixing)
      // ===========================================
      motorFL.writeMicroseconds(pwmFL);
      motorFR.writeMicroseconds(pwmFR);
      motorRL.writeMicroseconds(pwmRL);
      motorRR.writeMicroseconds(pwmRR);
      motorVL.writeMicroseconds(pwmVL);
      motorVR.writeMicroseconds(pwmVR);
    }
  }
}
