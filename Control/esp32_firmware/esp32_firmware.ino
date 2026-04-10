#include <ESP32Servo.h>

// ==========================================
// THUSTER ALLOCATION
// ==========================================
Servo motorFL; // Front Left (Horizontal)
Servo motorFR; // Front Right (Horizontal)
Servo motorRL; // Rear Left (Horizontal)
Servo motorRR; // Rear Right (Horizontal)
Servo motorVL; // Vertical Left (Depth)
Servo motorVR; // Vertical Right (Depth)

// Pin Definitions based on NEMESIS ESP32 Shield mapping
const int pinFL = 13;
const int pinFR = 12;
const int pinRL = 14;
const int pinRR = 27;
const int pinVL = 26;
const int pinVR = 25;

// ==========================================
// PWM ESC CONSTANTS
// BlueRobotics T200 standards
// ==========================================
const int STOP_PWM = 1500;
const int MIN_PWM = 1100;
const int MAX_PWM = 1900;
const int MAX_OFFSET = 400; // Represents 100% effort delta (+-400 from 1500 center)

// ==========================================
// PACKET COMMUNICATION PROTOCOL
// Structure: <BffffBB
// ==========================================
const byte START_BYTE = 0xA5; // 165
const byte END_BYTE = 0x5A;   // 90
unsigned long lastRecvTime = 0; // Hardware fail-safe clock

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(10); // Prevent delay lockups

  // Allocate 4 hardware timers for ESP32 servos
  ESP32PWM::allocateTimer(0);
  ESP32PWM::allocateTimer(1);
  ESP32PWM::allocateTimer(2);
  ESP32PWM::allocateTimer(3);

  // Set standard 50Hz refresh rate universally required by ESCs
  motorFL.setPeriodHertz(50);
  motorFR.setPeriodHertz(50);
  motorRL.setPeriodHertz(50);
  motorRR.setPeriodHertz(50);
  motorVL.setPeriodHertz(50);
  motorVR.setPeriodHertz(50);

  // Attach designated pins and assert max/min microseconds constraint safely
  motorFL.attach(pinFL, 1000, 2000);
  motorFR.attach(pinFR, 1000, 2000);
  motorRL.attach(pinRL, 1000, 2000);
  motorRR.attach(pinRR, 1000, 2000);
  motorVL.attach(pinVL, 1000, 2000);
  motorVR.attach(pinVR, 1000, 2000);

  // ==========================================
  // HARDWARE ARMING SEQUENCE
  // ==========================================
  // Must execute absolute 1500us for 3 consecutive seconds 
  // to successfully arm ESCs directly on boot.
  neutralizeMotors();
  delay(3000); 
}

void neutralizeMotors() {
  motorFL.writeMicroseconds(STOP_PWM);
  motorFR.writeMicroseconds(STOP_PWM);
  motorRL.writeMicroseconds(STOP_PWM);
  motorRR.writeMicroseconds(STOP_PWM);
  motorVL.writeMicroseconds(STOP_PWM);
  motorVR.writeMicroseconds(STOP_PWM);
}

void loop() {
  
  // ==========================================
  // SYSTEM WATCHDOG
  // Stops thrusters unconditionally if USB serial drops over 500ms
  // ==========================================
  if (millis() - lastRecvTime > 500) {
    neutralizeMotors();
  }

  // ==========================================
  // 19-BYTE UNPACKING 
  // Expecting Header(1) + Floats(16) + ArmByte(1) + Footer(1)
  // ==========================================
  if (Serial.available() >= 19) { 
    if (Serial.read() == START_BYTE) {
      
      // Capture kinematic variables
      float vals[4];
      Serial.readBytes((char*)vals, 16);
      
      // Capture safety/state instruction
      byte arm;
      Serial.readBytes((char*)&arm, 1);
      
      // Enforce data integrity via End Byte match
      if (Serial.read() == END_BYTE) {
        lastRecvTime = millis(); // Packet confirmed intact, kick the watchdog
        
        // Destructure array locally
        float surge = vals[0];
        float sway  = vals[1];
        float heave = vals[2];
        float yaw   = vals[3];

        // Ensure "KILL" switch logic overrides absolutely
        if (arm == 0) {
           neutralizeMotors();
           return;
        }

        // ==========================================
        // VECTORED MIXING MATRIX
        // Combining translational forces onto the planar thrusters
        // Variables arrive as nominal [-1.0 to 1.0] maps
        // ==========================================
        
        // Horizontal layer mixing
        int pwmFL = STOP_PWM + (+surge + sway + yaw) * MAX_OFFSET;
        int pwmFR = STOP_PWM + (+surge - sway - yaw) * MAX_OFFSET;
        int pwmRL = STOP_PWM + (+surge - sway + yaw) * MAX_OFFSET;
        int pwmRR = STOP_PWM + (+surge + sway - yaw) * MAX_OFFSET;

        // Vertical layer mixing (Dual Thruster Up/Dn vector alignment)
        int pwmVL = STOP_PWM + (heave * MAX_OFFSET);
        int pwmVR = STOP_PWM + (heave * MAX_OFFSET);

        // ==========================================
        // PWM CONSTRAINTS
        // Block mechanical stress overloading ESC ranges
        // ==========================================
        pwmFL = constrain(pwmFL, MIN_PWM, MAX_PWM);
        pwmFR = constrain(pwmFR, MIN_PWM, MAX_PWM);
        pwmRL = constrain(pwmRL, MIN_PWM, MAX_PWM);
        pwmRR = constrain(pwmRR, MIN_PWM, MAX_PWM);
        pwmVL = constrain(pwmVL, MIN_PWM, MAX_PWM);
        pwmVR = constrain(pwmVR, MIN_PWM, MAX_PWM);

        // ==========================================
        // HARDWARE EXECUTION
        // ==========================================
        motorFL.writeMicroseconds(pwmFL);
        motorFR.writeMicroseconds(pwmFR);
        motorRL.writeMicroseconds(pwmRL);
        motorRR.writeMicroseconds(pwmRR);
        motorVL.writeMicroseconds(pwmVL);
        motorVR.writeMicroseconds(pwmVR);
      }
    }
  }
}
