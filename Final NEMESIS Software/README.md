# NEXUS MATE ROV 2026 - Final NEMESIS Software

## 🚀 Overview
The Final NEMESIS Software suite is a unified, highly optimized Python backend and web dashboard designed specifically to tackle the extreme conditions of the MATE ROV 2026 World Championship (St. John's, NL). It natively supports both the Explorer class Product Demonstration constraints and the harsh realities of subsea robotics (flume tanks, under-ice simulation, and high-latency environments).

## ✨ Key Features & MATE 2026 Capabilities

### 1. Advanced RealSense Photogrammetry (Task 1 - Coral Garden)
*   **3D Point Cloud Export**: The `unified_server.py` integrates directly with the Intel RealSense SDK to construct a completely 3D mathematically scaled model (`.ply`) of the Coral Garden (Task 1.2).
*   **Vectorized Water Refraction Correction**: Compensates for water density with a `1.33` water factor multiplier applied to Z-geometry.
*   **Click-to-Measure API**: Accurate millimeter-level distance measuring for corals and ridge lengths using `rs2_deproject_pixel_to_point`.

### 2. Invasive Species AI Engine (Task 2 - SmartAtlantic)
*   **Zero-Latency Topside Processing**: `topside_ai.py` offloads heavy YOLOv8 processing to the Copilot's laptop, ensuring the Raspberry Pi on the ROV uses zero CPU for AI.
*   **European Green Crab Detection**: Precisely targets the Task 2 requirement to identify invasive species, automatically ignoring native species.
*   **Silent API Relay**: Automatically increments the crab counter on the pilot's dashboard.

### 3. Smart Hardware Management & Failsafes
*   **Smart ESP32 Allocation**: Auto-detects CH340/CP210 chips to dynamically connect to the microcontroller without hardcoded COM/TTY ports.
*   **V4L2 Camera Mapping**: Distinguishes between standard MJPEG Webcams and Intel RealSense devices, assigning them logically so the pilot UI never breaks.
*   **Failsafe Kill-Switch**: Stops all motors (`arm=0`) the millisecond the WebSocket heartbeat drops.
*   **Real-time Environmental Color Correction**: Uses dynamic CLAHE equalization so pilots can see through turbid water without external lights blinding the camera.

---

## 📊 Readiness Assessment for MATE 2026

Based on the 2026 EXPLORER Manual (Product Demonstration), the software is approximately **80% - 85% ready** for the competition. 

### What is Completed (✅)
*   **Task 1.2 Coral Modelling**: 100% complete. The software supports scaling, distance measuring, and full 3D point cloud generation.
*   **Task 2.1 Crab Count**: 100% complete. AI accurately identifies and counts invasive European Green Crabs.
*   **Task 2.2 Iceberg Tracking**: 100% complete. The UI includes a tactical Cartesian map, CPA calculator, and platform threat analysis.
*   **Core Systems**: 100% complete (Telemetry, Video Streaming, Failsafes, PID relay to ESP32).

### What is Missing / Needs Attention (⚠️)
*   **Task 4 MATE Floats Under Ice**: Postponed. This task is mechanically distinct and will be programmed on an independent microcontroller at the end of the development cycle.
*   **Task 1 Current Hovering (Flume Tank)**: While the ESP32 receives a `pid_enable` packet, the backend needs a UI control to let the pilot actively turn on "Heading Hold" or "Depth Hold" to resist the flume tank currents.

---

## 🛠️ Recommended Improvements
1.  **Blackbox Telemetry Logging**: Write the IMU pitch/roll and CPU temps to a CSV file every second. If something fails in the tank, you'll have data to show the judges for Engineering/Safety points.
