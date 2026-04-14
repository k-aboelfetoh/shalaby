# NEMESIS ROV 2026 - System Architecture & Methodology

## 1. System Architecture Overview
The NEMESIS ROV system utilizes a highly optimized distributed architecture tailored for extreme underwater operation (MATE ROV 2026 Explorer Class). This decoupling of tasks ensures real-time responsiveness and zero-latency video streams.

*   **Topside Unit (Pilot Dashboard & Copilot AI):** 
    *   A web-based dashboard and control interface.
    *   Hosts `topside_ai.py` executing the YOLOv8 AI inference locally. This strictly offloads heavy processing from the ROV's onboard computer, granting zero-latency performance.
*   **ROV Central Brain (Backend - Raspberry Pi 5):** 
    *   Runs `unified_server.py` based on the FastAPI framework.
    *   Acts as the primary network router, handling WebSocket Telemetry, V4L2 raw camera mappings, and Intelligent ESP32 port detection.
*   **Microcontroller (ESP32 Firmware):** 
    *   Handles hard real-time tasks (`esp32_firmware.ino`).
    *   Acquires real-time IMU data (MPU6050) completely independent of Pi latency and runs the 100Hz hardware control loops for the 6 thrusters and 2 grippers.

---

## 2. Communication Protocols
The system utilizes multi-layered protocols to guarantee speed and fail-safe reliability:

*   **Topside to Pi (WebSocket Protocol):** 
    *   Bidirectional telemetry operating at 50Hz.
    *   Acts as the primary "Heartbeat." If the WebSocket connection drops, immediate firmware and software kill-switches activate (`stop_motors()`).
*   **Video Streaming (HTTP / MJPEG Endpoint):** 
    *   Hardware-compressed MJPEG streams via `mjpg-streamer` bound to sequential ports (e.g., 8080, 8081). 
    *   By intercepting pure `-m` streams from V4L2 devices, the Raspberry Pi CPU usage is basically 0%. The FastAPI server simply wraps and redirects these URLs.
*   **Pi to ESP32 (Custom Binary Serial Protocol):** 
    *   Sent using a highly efficient 21-byte structured packet via UART Serial.
    *   `struct.pack('<BffffBBBB')`: Includes Sync Byte `0xA5`, Surge, Sway, Heave, Yaw floats, Arm/Solenoid states, and End Byte `0x5A` to prevent packet noise. 

---

## 3. Engineering Kinematics & Firmware Control
ESP32 firmware incorporates custom control theory algorithms:

1.  **Vectored Mixing Matrix:** 
    *   Mathematically distributes Surge, Sway, and Yaw commands to the 4 horizontal thrusters proportionately, enabling omni-directional maneuverability regardless of heading.
2.  **PID Auto-Leveling & Heading Hold:** 
    *   *Roll Stability:* An embedded Complementary Filter smooths Gyro + Accelerometer data to feed a PID controller that fights flume tank roll currents autonomously via heave thrusters.
    *   *Yaw Locking:* When the pilot releases the yaw stick, the system locks the current heading target and actively resists water turbulence.
3.  **Soft-Start Matrix:** 
    *   Applies a configurable `MAX_ACCEL` constraint on instantaneous PWM changes, preventing sudden voltage drops during heavy thrust maneuvers. 

---

## 4. Vision Subsystems & MATE 2026 Features
*   **Task 1: RealSense Photogrammetry:** 
    *   Vectorized `Z` scaling (Water Factor `1.33`) applied automatically to account for underwater light refraction.
    *   Python-generated `.ply` point cloud construction and millimeter-accuracy Click-To-Measure API using `pyrealsense2` intrinsics.
*   **Task 2: SmartAtlantic Invasive AI:**
    *   Green Crab detection counters relayed from the Copilot's laptop to update the `/api/ai/update_count` Endpoint natively.
*   **Hardware Sharpness ISP (Soft Imager):**
    *   Employs `v4l2-ctl -d {node} --set-ctrl sharpness=10` to strip away artificial camera sharpening, heavily reducing underwater sand/debris noise.

---

## 5. Fail-Safes and Physical Safeguards
*   **Auto-Detect & Rebind:** Serial ports dynamically scan for CH340/CP210 chips, preventing COM starvation.
*   **Hardware USB Tiers:** High Bandwidth cameras (RealSense) are exclusively pinned to SuperSpeed USB 3.0 ports, while the ESP32 handles control over USB 2.0 lines to prevent data collisions.
*   **Immediate Grounding:** Total unarming forces logic-level highs to the Solenoids and sends a strict 1500us neutral burst to the ESCs.
