import asyncio
import json
import logging
import struct
import subprocess
import serial
import serial.tools.list_ports
import cv2
import time
import os
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="NEMESIS ROV Unified Server - Diagnostic Edition")

# Allow CORS for external dashboards
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==========================================
# 1. SMART ESP32 DETECTION
# ==========================================
def find_esp32_port():
    ports = serial.tools.list_ports.comports()
    for port in ports:
        desc = port.description.lower()
        hwid = port.hwid.lower()
        if any(keyword in desc for keyword in ["cp210", "ch340", "uart", "usb-serial", "esp32"]) or \
           any(keyword in hwid for keyword in ["cp210", "ch340", "10c4:ea60", "1a86:7523"]):
            logger.info(f"Smart Detection: ESP32 found on {port.device} ({port.description})")
            return port.device
    return None

esp32_serial = None

def init_serial():
    global esp32_serial
    port = find_esp32_port()
    if port:
        try:
            esp32_serial = serial.Serial(port, 115200, timeout=0.1)
            logger.info(f"Successfully connected to ESP32 on {port}")
        except Exception as e:
            logger.error(f"Failed to open port {port}: {e}")
            esp32_serial = None
    else:
        logger.warning("ESP32 NOT FOUND. Serial commands will be discarded. Please check USB connection.")

init_serial()

def send_to_esp32(surge, sway, heave, yaw, arm):
    if esp32_serial and esp32_serial.is_open:
        try:
            packet = struct.pack('<BffffBB', 0xA5, float(surge), float(sway), float(heave), float(yaw), int(arm), 0x5A)
            esp32_serial.write(packet)
            esp32_serial.flush()
        except Exception as e:
            logger.error(f"Error writing to serial: {e}")

def stop_motors():
    logger.warning("Failsafe triggered: Stopping all motors.")
    send_to_esp32(0.0, 0.0, 0.0, 0.0, 0) # Arm = 0

# ==========================================
# RESOURCE MONITORING
# ==========================================
def get_pi_temp():
    try:
        res = subprocess.check_output(["vcgencmd", "measure_temp"]).decode("utf-8")
        return res.replace("temp=", "").replace("'C\n", "")
    except Exception:
        return "--"

def get_ram_usage():
    """ Calculates RAM percentage natively from Linux meminfo rapidly """
    try:
        with open('/proc/meminfo', 'r') as f:
            lines = f.readlines()
        mem_total = int(lines[0].split()[1])
        mem_available = int(lines[2].split()[1]) # MemAvailable
        percent = 100 - ((mem_available / mem_total) * 100)
        return f"{percent:.1f}%"
    except Exception:
        return "--%"

# ==========================================
# 2. SMART CAMERA ALLOCATION via v4l2-ctl
# ==========================================
LOGICAL_CAM_MAP = {}

def scan_cameras():
    logger.info("Scanning for connected cameras...")
    global LOGICAL_CAM_MAP
    LOGICAL_CAM_MAP.clear()
    
    try:
        output = subprocess.check_output(['v4l2-ctl', '--list-devices'], stderr=subprocess.DEVNULL).decode('utf-8')
    except Exception as e:
        logger.error("Failed to run 'v4l2-ctl'. Are v4l-utils installed? Camera mapping aborted.")
        return

    lines = output.split('\n')
    realsense_node = None
    standard_nodes = []
    
    device_name = ""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if not line.startswith('/dev/video'):
            device_name = line
        else:
            # Process only the first node per physical device to avoid empty Metadata Nodes
            if device_name:
                if "RealSense" in device_name or "Depth" in device_name or "Intel" in device_name:
                    if not realsense_node:
                        realsense_node = line
                else:
                    if not any(n == line for n in standard_nodes):
                        standard_nodes.append(line)
                device_name = "" # Reset so sub-nodes (metadata) of this device are ignored

    cam_id = 1
    if realsense_node:
        LOGICAL_CAM_MAP[cam_id] = realsense_node
        logger.info(f"Primary Intel RealSense allocated to Cam {cam_id} -> {realsense_node}")
        cam_id += 1

    for node in standard_nodes:
        if cam_id > 6:
            break
        LOGICAL_CAM_MAP[cam_id] = node
        logger.info(f"Standard Webcam allocated to Cam {cam_id} -> {node}")
        cam_id += 1

scan_cameras()

# ==========================================
# 3. WEBSOCKET CONTROL & PRE-FLIGHT LOOP
# ==========================================
@app.websocket("/ws/control")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    logger.info("WebSocket Client Connected.")
    
    async def send_telemetry():
        """ Background task acting as a Live Hardware Diagnoser """
        while True:
            # Check Cameras descriptor level 
            cam_statuses = {}
            for logical_id, path in LOGICAL_CAM_MAP.items():
                status = "ONLINE" if os.path.exists(path) else "OFFLINE"
                cam_statuses[str(logical_id)] = {"port": path, "status": status}
            
            # ESP32 Safety Check
            esp_status = "ONLINE" if esp32_serial and esp32_serial.is_open else "OFFLINE"
            
            payload = {
                "type": "diagnostic",
                "cpu_temp": get_pi_temp(),
                "ram_usage": get_ram_usage(),
                "esp32_status": esp_status,
                "cameras": cam_statuses
            }
            try:
                await websocket.send_json(payload)
            except:
                break
            await asyncio.sleep(1.0) # 1Hz Refresh Rate limits backend loading
            
    telemetry_task = asyncio.create_task(send_telemetry())

    try:
        while True:
            data = await websocket.receive_json()
            send_to_esp32(
                data.get("surge", 0.0), data.get("sway", 0.0), 
                data.get("heave", 0.0), data.get("yaw", 0.0), 
                data.get("arm", 0)
            )
    except WebSocketDisconnect:
        logger.info("WebSocket Client Disconnected.")
        stop_motors()
    except Exception as e:
        logger.error(f"WebSocket Error: {e}")
        stop_motors()
    finally:
        telemetry_task.cancel()

# ==========================================
# 4. SYSTEM ENDPOINTS
# ==========================================
@app.post("/api/restart")
async def restart_system():
    logger.critical("SYSTEM RESTART INITIATED VIA API.")
    stop_motors()
    os._exit(1)
    return {"status": "restarting"}

@app.get("/stream/{camera_id}")
async def video_feed(camera_id: int):
    if camera_id not in LOGICAL_CAM_MAP:
        return {"error": f"Camera {camera_id} is unplugged or unavailable."}
        
    physical_port = LOGICAL_CAM_MAP[camera_id]
    
    def generate_frames():
        logger.info(f"Opening connection to {physical_port} for CAM {camera_id}...")
        cap = cv2.VideoCapture(physical_port, cv2.CAP_V4L2)
        
        if not cap.isOpened():
            logger.error(f"Failed to open CAM {camera_id} via {physical_port}.")
            return
            
        # Try MJPG first to preserve USB subsystem bandwidth, will safely ignore if unsupported (like on RealSense)
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc('M', 'J', 'P', 'G'))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

        fail_count = 0
        try:
            while True:
                success, frame = cap.read()
                if not success:
                    fail_count += 1
                    if fail_count > 50:
                        logger.error(f"CAM {camera_id} hardware timeout! Releasing bus.")
                        break
                    time.sleep(0.01)
                    continue
                fail_count = 0 
                ret, buffer = cv2.imencode('.jpg', frame, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
                if not ret:
                    continue
                    
                frame_bytes = buffer.tobytes()
                yield (b'--frame\r\n'
                       b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
                time.sleep(0.01)
        except Exception as e:
           logger.error(f"Stream interrupted on CAM {camera_id}: {e}")
        finally:
             logger.info(f"Releasing CAM {camera_id} USB BUS...")
             cap.release()

    return StreamingResponse(generate_frames(), media_type="multipart/x-mixed-replace; boundary=frame")

if __name__ == "__main__":
    logger.info("Starting Unified Fast Server on 0.0.0.0:8000")
    uvicorn.run(app, host="0.0.0.0", port=8000)
