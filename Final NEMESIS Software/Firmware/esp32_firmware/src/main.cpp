#include <Arduino.h>
#include <Wire.h>
#include <ESP32Servo.h>
#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>

#define NUM_THRUSTERS 6
// Mapping to physical pins (ensure 4 Horizontal + 2 Vertical layout logic)
const int THRUSTER_PINS[NUM_THRUSTERS] = {13, 12, 14, 27, 26, 25};
Servo thrusters[NUM_THRUSTERS];

const int SOLENOID_1_PIN = 32;
const int SOLENOID_2_PIN = 33;

Adafruit_MPU6050 mpu;

unsigned long lastImuTime = 0;
const unsigned long IMU_INTERVAL_MS = 50; // 20Hz Telemetry Rate

// Binary receive buffer
uint8_t rxBuffer[15];
int rxIndex = 0;

void setup() {
    Serial.begin(115200);
    while (!Serial) delay(10);
    Wire.begin();
    
    // Initialize standard ESC PWM (1100-1900us, 1500us is Neutral)
    ESP32PWM::allocateTimer(0);
    ESP32PWM::allocateTimer(1);
    ESP32PWM::allocateTimer(2);
    ESP32PWM::allocateTimer(3);
    
    for(int i = 0; i < NUM_THRUSTERS; i++) {
        thrusters[i].setPeriodHertz(50);
        thrusters[i].attach(THRUSTER_PINS[i], 1100, 1900);
        // Ensure neutral stop signal upon initialization
        thrusters[i].writeMicroseconds(1500);
    }
    
    pinMode(SOLENOID_1_PIN, OUTPUT);
    pinMode(SOLENOID_2_PIN, OUTPUT);
    digitalWrite(SOLENOID_1_PIN, LOW);
    digitalWrite(SOLENOID_2_PIN, LOW);
    
    if (!mpu.begin()) {
        // Soft fail if IMU is not connected, but keep thrusters responsive
        Serial.println("{\"error\": \"MPU6050 connection failed\"}");
    }
}

void loop() {
    // 1. High-Speed Binary RX
    while (Serial.available()) {
        uint8_t b = Serial.read();
        
        // Wait for Start Byte (0xA5)
        if (rxIndex == 0) {
            if (b == 0xA5) {
                rxBuffer[rxIndex++] = b;
            }
        } 
        // Build the payload
        else if (rxIndex < 14) {
            rxBuffer[rxIndex++] = b;
        } 
        // Catch the End Byte (0x5A)
        else if (rxIndex == 14) {
             rxBuffer[rxIndex] = b;
             
             if (b == 0x5A) {
                 // WE HAVE A VALID 15-BYTE PACKET!
                 // Extract 6x PWMs (Little Endian)
                 for (int i = 0; i < NUM_THRUSTERS; i++) {
                     // Start index for data is 1, each uint16_t is 2 bytes
                     uint16_t pwm = rxBuffer[1 + (i*2)] | (rxBuffer[2 + (i*2)] << 8);
                     if (pwm >= 1100 && pwm <= 1900) {
                         thrusters[i].writeMicroseconds(pwm);
                     }
                 }
                 
                 // Extract Solenoid Bitmask
                 uint8_t solenoids = rxBuffer[13];
                 digitalWrite(SOLENOID_1_PIN, (solenoids & 0b00000001) ? HIGH : LOW);
                 digitalWrite(SOLENOID_2_PIN, (solenoids & 0b00000010) ? HIGH : LOW);

             }
             // Reset buffer index to look for next Start Byte
             rxIndex = 0;
        }
    }
    
    // 2. Non-blocking Telemetry TX (Send JSON for now, can be structuralized too if bandwidth gets short)
    if (millis() - lastImuTime >= IMU_INTERVAL_MS) {
        lastImuTime = millis();
        // Sample IMU
        sensors_event_t a, g, temp;
        mpu.getEvent(&a, &g, &temp);
        
        // Approximate Pitch/Roll formulas
        float roll = atan2(a.acceleration.y, a.acceleration.z) * 180.0 / PI;
        float pitch = atan2(-a.acceleration.x, sqrt((a.acceleration.y * a.acceleration.y) + (a.acceleration.z * a.acceleration.z))) * 180.0 / PI;
        
        // JSON Telemetry format
        Serial.print("{\"t\":");
        Serial.print(millis());
        Serial.print(",\"pitch\":");
        Serial.print(pitch);
        Serial.print(",\"roll\":");
        Serial.print(roll);
        Serial.print(",\"yaw\":");
        Serial.print(g.gyro.z);
        Serial.println("}");
    }
}
