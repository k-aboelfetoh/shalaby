#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>
#include <ESP32Servo.h>
#include <Wire.h>

// ==========================================
// THUSTER ALLOCATION
// ==========================================
Servo motorFL; // Front Left (Horizontal Vectored)
Servo motorFR; // Front Right (Horizontal Vectored)
Servo motorRL; // Rear Left (Horizontal Vectored)
Servo motorRR; // Rear Right (Horizontal Vectored)
Servo motorVL; // Vertical Left (Depth)
Servo motorVR; // Vertical Right (Depth)

const int pinFL = 13;
const int pinFR = 12;
const int pinRL = 14;
const int pinRR = 27;
const int pinVL = 26;
const int pinVR = 25;

// ==========================================
// SOLENOIDS / RELAYS ALLOCATION
// ==========================================
const int pinSol1 = 32; // Solenoid 1 / Gripper 1
const int pinSol2 = 33; // Solenoid 2 / Gripper 2

// ==========================================
// PWM ESC CONSTANTS
// ==========================================
const int STOP_PWM = 1500;
const int MIN_PWM = 1100;
const int MAX_PWM = 1900;
const int MAX_OFFSET = 400;

// ==========================================
// SOFT START PARAMETERS
// ==========================================
float current_pwm[6] = {1500, 1500, 1500, 1500, 1500, 1500};
float target_pwm[6] = {1500, 1500, 1500, 1500, 1500, 1500};
const float MAX_ACCEL =
    5.0; // Maximum PWM change per cycle (Soft start aggressiveness)

// ==========================================
// IMU & PID AUTO-LEVELING
// ==========================================
Adafruit_MPU6050 mpu;
bool imu_connected = false;

// PID Variables - Split for Auto-Leveling (Roll) and Heading Hold (Yaw)
float Roll_Kp = 2.0;
float Roll_Ki = 0.0;
float Roll_Kd = 1.0;
float Yaw_Kp = 1.5;
float Yaw_Ki = 0.0;
float Yaw_Kd = 0.5;

float roll_error = 0, pitch_error = 0, yaw_error = 0;
float roll_i = 0, pitch_i = 0, yaw_i = 0;
float last_roll_error = 0, last_pitch_error = 0, last_yaw_error = 0;

float current_roll = 0.0;
float current_pitch = 0.0;
float current_yaw = 0.0;
float target_yaw = 0.0;
bool yaw_locked = false;

unsigned long last_pid_time = 0;
unsigned long last_imu_time = 0;

// ==========================================
// PACKET COMMUNICATION PROTOCOL
// Server -> ESP32: <BffffBBB (21 bytes)
// ==========================================
const byte START_BYTE = 0xA5;
const byte END_BYTE = 0x5A;
unsigned long lastRecvTime = 0;
unsigned long lastSendTime = 0;
byte last_arm_state = 0;

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(10);
  Wire.begin();

  // Initialize Relays
  pinMode(pinSol1, OUTPUT);
  pinMode(pinSol2, OUTPUT);
  // Relays are usually Active-LOW, so HIGH = OFF.
  digitalWrite(pinSol1, HIGH);
  digitalWrite(pinSol2, HIGH);

  // Initialize IMU
  if (!mpu.begin(0x68) && !mpu.begin(0x69)) {
    imu_connected = false;
  } else {
    mpu.setAccelerometerRange(MPU6050_RANGE_8_G);
    mpu.setGyroRange(MPU6050_RANGE_500_DEG);
    mpu.setFilterBandwidth(MPU6050_BAND_5_HZ);
    imu_connected = true;
  }

  // Allocate hardware timers for ESP32 servos
  ESP32PWM::allocateTimer(0);
  ESP32PWM::allocateTimer(1);
  ESP32PWM::allocateTimer(2);
  ESP32PWM::allocateTimer(3);

  // 50Hz refresh rate
  motorFL.setPeriodHertz(50);
  motorFR.setPeriodHertz(50);
  motorRL.setPeriodHertz(50);
  motorRR.setPeriodHertz(50);
  motorVL.setPeriodHertz(50);
  motorVR.setPeriodHertz(50);

  motorFL.attach(pinFL, 1000, 2000);
  motorFR.attach(pinFR, 1000, 2000);
  motorRL.attach(pinRL, 1000, 2000);
  motorRR.attach(pinRR, 1000, 2000);
  motorVL.attach(pinVL, 1000, 2000);
  motorVR.attach(pinVR, 1000, 2000);

  // Arming sequence
  for (int i = 0; i < 6; i++) {
    current_pwm[i] = STOP_PWM;
    target_pwm[i] = STOP_PWM;
  }
  executeMotors();
  delay(3000);
}

void executeMotors() {
  motorFL.writeMicroseconds(current_pwm[0]);
  motorFR.writeMicroseconds(current_pwm[1]);
  motorRL.writeMicroseconds(current_pwm[2]);
  motorRR.writeMicroseconds(current_pwm[3]);
  motorVL.writeMicroseconds(current_pwm[4]);
  motorVR.writeMicroseconds(current_pwm[5]);
}

void neutralizeTargets() {
  for (int i = 0; i < 6; i++) {
    target_pwm[i] = STOP_PWM;
    current_pwm[i] = STOP_PWM; // Instant stop, bypass soft-start
  }
}

void updateIMU() {
  if (!imu_connected)
    return;
  sensors_event_t a, g, temp;
  mpu.getEvent(&a, &g, &temp);

  float acc_roll = atan2(a.acceleration.y, a.acceleration.z) * 180.0 / PI;
  float acc_pitch =
      atan2(-a.acceleration.x, sqrt(a.acceleration.y * a.acceleration.y +
                                    a.acceleration.z * a.acceleration.z)) *
      180.0 / PI;

  unsigned long now = millis();
  float dt = (now - last_imu_time) / 1000.0;
  last_imu_time = now;

  float gx = g.gyro.x * 180.0 / PI;
  float gy = g.gyro.y * 180.0 / PI;
  float gz = g.gyro.z * 180.0 / PI;

  if (dt > 0 && dt < 1.0) {
    // Complementary Filter: Smooths out jitter perfectly
    current_roll = 0.96 * (current_roll + gx * dt) + 0.04 * acc_roll;
    current_pitch = 0.96 * (current_pitch + gy * dt) + 0.04 * acc_pitch;

    if (abs(gz) > 0.5) { // Deadband
      current_yaw += gz * dt;
    }
  } else {
    current_roll = acc_roll;
    current_pitch = acc_pitch;
  }
}

void sendTelemetry() {
  // Optional: Send data back to Server (Roll, Pitch, IMU Status)
  // Format: Header + Roll + Pitch + Status + Footer (12 bytes)
  if (millis() - lastSendTime > 100) { // 10 Hz
    Serial.write(0xB5);
    Serial.write((uint8_t *)&current_roll, 4);
    Serial.write((uint8_t *)&current_pitch, 4);
    byte status = imu_connected ? 1 : 0;
    Serial.write(status);
    Serial.write(0x5B);
    lastSendTime = millis();
  }
}

byte rxBuf[21];
int rxIdx = 0;

void loop() {

  updateIMU();
  sendTelemetry();

  if (millis() - lastRecvTime > 500) {
    neutralizeTargets();
    digitalWrite(pinSol1, HIGH); // Active LOW: OFF
    digitalWrite(pinSol2, HIGH);
  }

  // Robust State-machine Serial Parser (Prevents Random Motor Spikes)
  while (Serial.available() > 0) {
    byte b = Serial.read();
    if (rxIdx == 0 && b != START_BYTE)
      continue; // Sync

    rxBuf[rxIdx++] = b;

    if (rxIdx == 21) {
      rxIdx = 0; // Reset for next packet

      if (rxBuf[20] == END_BYTE) {
        lastRecvTime = millis();

        float vals[4];
        memcpy(vals, &rxBuf[1], 16);
        byte states[3];
        memcpy(states, &rxBuf[17], 3);

        float surge = vals[0];
        float sway = vals[1];
        float heave = vals[2];
        float yaw = vals[3];

        byte arm = states[0];
        byte sols = states[1]; // bit 0 = sol1, bit 1 = sol2
        byte pid_enable = states[2];

        // Tare/Zeroing Trigger
        if (arm == 1 && last_arm_state == 0) {
          current_yaw = 0.0;
        }
        last_arm_state = arm;

        if (arm == 0) {
          neutralizeTargets();
          digitalWrite(pinSol1, HIGH);
          digitalWrite(pinSol2, HIGH);
        } else {
          // Relays reversed logic (Active-LOW) ON=LOW, OFF=HIGH
          digitalWrite(pinSol1, (sols & 0x01) ? LOW : HIGH);
          digitalWrite(pinSol2, (sols & 0x02) ? LOW : HIGH);

          // ==========================================
          // PID CALCULATION
          // ==========================================
          float roll_correction = 0;
          float pitch_correction = 0;
          float yaw_correction = yaw; // Default to manual yaw

          if (pid_enable && imu_connected) {
            unsigned long now = millis();
            float dt = (now - last_pid_time) / 1000.0;
            if (dt > 0) {
              // Auto-Leveling (Roll)
              roll_error = 0.0 - current_roll; // Target 0 deg
              roll_i += roll_error * dt;
              float roll_d = (roll_error - last_roll_error) / dt;
              roll_correction = (Roll_Kp * roll_error) + (Roll_Ki * roll_i) +
                                (Roll_Kd * roll_d);
              last_roll_error = roll_error;

              // Pitch (Calculated but unused due to thruster config)
              pitch_error = 0.0 - current_pitch;
              pitch_i += pitch_error * dt;
              float pitch_d = (pitch_error - last_pitch_error) / dt;
              pitch_correction = (Roll_Kp * pitch_error) + (Roll_Ki * pitch_i) +
                                 (Roll_Kd * pitch_d);
              last_pitch_error = pitch_error;

              // Heading Hold (Yaw)
              if (abs(yaw) <
                  0.05) { // User is driving straight, no intentional rotation
                if (!yaw_locked) {
                  target_yaw = current_yaw; // Lock onto current heading
                  yaw_locked = true;
                  yaw_i = 0; // Reset windup
                }
                yaw_error = target_yaw - current_yaw;
                yaw_i += yaw_error * dt;
                float yaw_d = (yaw_error - last_yaw_error) / dt;
                yaw_correction =
                    (Yaw_Kp * yaw_error) + (Yaw_Ki * yaw_i) + (Yaw_Kd * yaw_d);
                last_yaw_error = yaw_error;

                yaw_correction = constrain(yaw_correction / 100.0, -1.0, 1.0);
              } else {
                // User is actively rotating
                yaw_locked = false;
                yaw_correction = yaw; // Pass manual input
              }
            }
            last_pid_time = now;

            // Normalize Corrections
            roll_correction = constrain(roll_correction / 100.0, -1.0, 1.0);
          } else {
            roll_i = 0;
            pitch_i = 0;
            yaw_i = 0;
            yaw_locked = false;
          }

          // ==========================================
          // VECTORED MIXING MATRIX
          // ==========================================
          target_pwm[0] =
              STOP_PWM + (+surge + sway + yaw_correction) * MAX_OFFSET; // FL
          target_pwm[1] =
              STOP_PWM + (+surge - sway - yaw_correction) * MAX_OFFSET; // FR
          target_pwm[2] =
              STOP_PWM + (+surge - sway + yaw_correction) * MAX_OFFSET; // RL
          target_pwm[3] =
              STOP_PWM + (+surge + sway - yaw_correction) * MAX_OFFSET; // RR

          // Vertical Matrix (Heave + Roll PID)
          target_pwm[4] = STOP_PWM + (heave * MAX_OFFSET) +
                          (roll_correction * MAX_OFFSET); // VL
          target_pwm[5] = STOP_PWM + (heave * MAX_OFFSET) -
                          (roll_correction * MAX_OFFSET); // VR
        }
      }
    }
  }

  // ==========================================
  // SOFT START ALGORITHM
  // ==========================================
  for (int i = 0; i < 6; i++) {
    target_pwm[i] = constrain(target_pwm[i], MIN_PWM, MAX_PWM);

    // Ramp towards target
    if (current_pwm[i] < target_pwm[i]) {
      current_pwm[i] += MAX_ACCEL;
      if (current_pwm[i] > target_pwm[i])
        current_pwm[i] = target_pwm[i];
    } else if (current_pwm[i] > target_pwm[i]) {
      current_pwm[i] -= MAX_ACCEL;
      if (current_pwm[i] < target_pwm[i])
        current_pwm[i] = target_pwm[i];
    }
  }

  executeMotors();
  delay(10); // Run loop at ~100Hz
}
