#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>
#include <Wire.h>

Adafruit_MPU6050 mpu;
bool imu_connected = false;

// Variables to store orientation angles
float current_roll = 0.0;
float current_pitch = 0.0;
float current_yaw = 0.0;
unsigned long last_imu_time = 0;

void setup() {
  Serial.begin(115200);
  while (!Serial)
    delay(10); // will pause until serial console opens

  Serial.println("IMU Standalone Test Started");
  Wire.begin();

  // Try to initialize!
  if (!mpu.begin(0x68) && !mpu.begin(0x69)) {
    Serial.println("Failed to find MPU6050 chip. Please check wiring!");
    imu_connected = false;
  } else {
    Serial.println("MPU6050 Found!");
    // Setup same as in the original firmware
    mpu.setAccelerometerRange(MPU6050_RANGE_8_G);
    mpu.setGyroRange(MPU6050_RANGE_500_DEG);
    mpu.setFilterBandwidth(MPU6050_BAND_5_HZ);
    imu_connected = true;
    
    Serial.println("Setup Complete. Starting loop...");
  }
}

void updateIMU() {
  if (!imu_connected)
    return;
    
  sensors_event_t a, g, temp;
  mpu.getEvent(&a, &g, &temp);

  // Calculate Roll and Pitch from Accelerometer
  float acc_roll = atan2(a.acceleration.y, a.acceleration.z) * 180.0 / PI;
  float acc_pitch = atan2(-a.acceleration.x, sqrt(a.acceleration.y * a.acceleration.y + a.acceleration.z * a.acceleration.z)) * 180.0 / PI;

  unsigned long now = millis();
  float dt = (now - last_imu_time) / 1000.0;
  last_imu_time = now;

  // Convert Gyro read to deg/s
  float gx = g.gyro.x * 180.0 / PI;
  float gy = g.gyro.y * 180.0 / PI;
  float gz = g.gyro.z * 180.0 / PI;

  if (dt > 0 && dt < 1.0) {
    // Complementary Filter: Smooths out jitter
    current_roll = 0.96 * (current_roll + gx * dt) + 0.04 * acc_roll;
    current_pitch = 0.96 * (current_pitch + gy * dt) + 0.04 * acc_pitch;
    
    if (abs(gz) > 0.5) { // Deadband for yaw drift reduction
      current_yaw += gz * dt;
    }
  } else {
    current_roll = acc_roll;
    current_pitch = acc_pitch;
  }
}

void loop() {
  if (imu_connected) {
    updateIMU();
    
    // Print data to Serial Monitor at roughly 10Hz
    static unsigned long lastPrintTime = 0;
    if (millis() - lastPrintTime > 100) {
      Serial.print("Roll: "); Serial.print(current_roll);
      Serial.print("\t| Pitch: "); Serial.print(current_pitch);
      Serial.print("\t| Yaw: "); Serial.println(current_yaw);
      lastPrintTime = millis();
    }
  } else {
    Serial.println("Waiting for IMU connection...");
    delay(1000);
  }
  
  delay(10); // Run at ~100Hz similar to the main code
}
