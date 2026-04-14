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
import os
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, BackgroundTasks, Request
from fastapi.responses import StreamingResponse, FileResponse, RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
import threading
import pydantic
import uvicorn
import numpy as np
import base64
import math
from pydantic import BaseModel

global_depth_data = None
global_color_frame = None
global_intrinsics = None
global_depth_scale = 1.0

global_ai_enabled = False
global_crab_count = 0
global_is_recording = False

try:
    import pyrealsense2 as rs
    RS_ENABLED = True
except ImportError:
    RS_ENABLED = False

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

def send_to_esp32(surge, sway, heave, yaw, arm, sols=0, pid_enable=0):
    if esp32_serial and esp32_serial.is_open:
        try:
            packet = struct.pack('<BffffBBBB', 0xA5, float(surge), float(sway), float(heave), float(yaw), int(arm), int(sols), int(pid_enable), 0x5A)
            esp32_serial.write(packet)
            esp32_serial.flush()
        except Exception as e:
            logger.error(f"Error writing to serial: {e}")

def stop_motors():
    logger.warning("Failsafe triggered: Stopping all motors.")
    send_to_esp32(0.0, 0.0, 0.0, 0.0, 0, 0, 0) # Arm = 0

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
    try:
        with open('/proc/meminfo', 'r') as f:
            lines = f.readlines()
        mem_total = int(lines[0].split()[1])
        mem_available = int(lines[2].split()[1])
        percent = 100 - ((mem_available / mem_total) * 100)
        return f"{percent:.1f}%"
    except Exception:
        return "--%"

# ==========================================
# 2. SMART CAMERA ALLOCATION via v4l2-ctl
# ==========================================
LOGICAL_CAM_MAP = {} # Mapped 1-6

def scan_cameras():
    logger.info("Scanning for connected cameras...")
    global LOGICAL_CAM_MAP
    LOGICAL_CAM_MAP.clear()
    
    # Kill any existing mjpg-streamer processes to prevent port clashing
    subprocess.run("killall mjpg_streamer 2>/dev/null", shell=True)
    time.sleep(1)
    
    try:
        output = subprocess.check_output(['v4l2-ctl', '--list-devices'], stderr=subprocess.DEVNULL).decode('utf-8')
    except Exception as e:
        logger.error("Failed to run 'v4l2-ctl'. Are v4l-utils installed?")
        return

    lines = output.split('\n')
    realsense_node = None
    standard_nodes = []
    
    is_valid_usb_device = False
    device_name = ""
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
            
        if not line.startswith('/dev/video'):
            device_name = line.lower()
            if "usb" in device_name or "intel" in device_name or "realsense" in device_name:
                is_valid_usb_device = True
            else:
                is_valid_usb_device = False
        else:
            if is_valid_usb_device:
                if not realsense_node and ("realsense" in device_name or "intel" in device_name):
                    realsense_node = line
                else:
                    if not any(n == line for n in standard_nodes):
                        standard_nodes.append(line)
                is_valid_usb_device = False

    cam_id = 1
    if realsense_node:
        LOGICAL_CAM_MAP[cam_id] = realsense_node
        cam_id += 1

    for node in standard_nodes:
        if cam_id > 6:
            break
        
        port = 8080 + (cam_id - 1)
        LOGICAL_CAM_MAP[cam_id] = port
        
        # 800x600 (SVGA) @ 15fps with 90% quality for good clarity without saturating standard cameras
        cmd = f"mjpg_streamer -i 'input_uvc.so -d {node} -r 800x600 -f 15 -m -q 90' -o 'output_http.so -w /usr/local/share/mjpg-streamer/www -p {port}' -b"
        
        # Soft image configuration: decrease sharpness before starting the stream
        subprocess.run(f"v4l2-ctl -d {node} --set-ctrl sharpness=10", shell=True)
        
        subprocess.Popen(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
        logger.info(f"Dynamically launched mjpg-streamer for {node} on port {port}")
        cam_id += 1
        
    logger.info(f"Final Camera Map: {LOGICAL_CAM_MAP}")

scan_cameras()

# ==========================================
# 3. WEBSOCKET CONTROL & PRE-FLIGHT LOOP
# ==========================================
@app.websocket("/ws/control")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    logger.info("WebSocket Client Connected.")
    
    async def send_telemetry():
        while True:
            cam_statuses = {}
            for logical_id, path in LOGICAL_CAM_MAP.items():
                status = "ONLINE" if os.path.exists(path) else "OFFLINE"
                cam_statuses[str(logical_id)] = {"port": path, "status": status}
            
            esp_status = "ONLINE" if esp32_serial and esp32_serial.is_open else "OFFLINE"
            
            imu_roll = 0.0
            imu_pitch = 0.0
            imu_state = 0
            if esp_status == "ONLINE":
                while esp32_serial.in_waiting >= 12:
                    if esp32_serial.read(1) == b'\xB5':
                        imu_data = esp32_serial.read(10)
                        if imu_data[9] == 0x5B:
                            imu_roll = struct.unpack('<f', imu_data[0:4])[0]
                            imu_pitch = struct.unpack('<f', imu_data[4:8])[0]
                            imu_state = imu_data[8]
            
            payload = {
                "type": "diagnostic",
                "cpu_temp": get_pi_temp(),
                "ram_usage": get_ram_usage(),
                "esp32_status": esp_status,
                "cameras": cam_statuses,
                "ai_count": global_crab_count if global_ai_enabled else 0,
                "imu": {
                    "roll": imu_roll,
                    "pitch": imu_pitch,
                    "connected": bool(imu_state)
                }
            }
            try:
                await websocket.send_json(payload)
            except:
                break
            await asyncio.sleep(0.05)
            
    telemetry_task = asyncio.create_task(send_telemetry())

    try:
        while True:
            data = await websocket.receive_json()
            if data.get("surge", 0.0) != 0.0 or data.get("sols", 0) != 0 or data.get("arm", 0) != 0:
                logger.info(f"JoyCmd: {data}")
            send_to_esp32(
                data.get("surge", 0.0), data.get("sway", 0.0), 
                data.get("heave", 0.0), data.get("yaw", 0.0), 
                data.get("arm", 0), data.get("sols", 0), data.get("pid_enable", 0)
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
@app.post("/api/ai/toggle")
async def toggle_ai(req: dict):
    global global_ai_enabled
    global_ai_enabled = req.get("enabled", False)
    return {"status": "success", "ai_enabled": global_ai_enabled}

@app.post("/api/ai/update_count")
async def update_ai_count(req: dict):
    global global_crab_count
    if global_ai_enabled:
        global_crab_count = req.get("count", 0)
    return {"status": "success", "count": global_crab_count}

@app.post("/api/restart")
async def restart_system():
    logger.critical("SYSTEM RESTART INITIATED VIA API.")
    stop_motors()
    os._exit(1)
    return {"status": "restarting"}

def capture_video_task():
    global global_is_recording, global_color_frame
    global_is_recording = True
    filename = f"NEMESIS_Transect_{int(time.time())}.mp4"
    filepath = os.path.join(os.path.dirname(__file__), filename)
    
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = None
    start_time = time.time()
    
    while time.time() - start_time < 30:
        if global_color_frame is not None:
            if out is None:
                h, w, _ = global_color_frame.shape
                out = cv2.VideoWriter(filepath, fourcc, 15.0, (w, h))
            out.write(global_color_frame)
        time.sleep(1/15.0)
        
    if out:
        out.release()
    global_is_recording = False
    logger.info(f"Transect recording saved to {filepath}")

@app.post("/api/record_transect")
async def record_transect(background_tasks: BackgroundTasks):
    global global_is_recording
    if global_is_recording:
        return {"error": "Already recording."}
    background_tasks.add_task(capture_video_task)
    return {"status": "Recording started for 30s"}

@app.get("/stream/{camera_id}")
async def video_feed(camera_id: int, request: Request):
    if camera_id not in LOGICAL_CAM_MAP:
        return {"error": f"Camera {camera_id} is unplugged or unavailable."}
        
    mapped_val = LOGICAL_CAM_MAP[camera_id]
    
    # Fast Redirect for mjpg-streamer handles standard webcams dynamically
    if isinstance(mapped_val, int):
        host_name = request.url.hostname
        if host_name in ["localhost", "127.0.0.1"]:
            host_name = request.client.host
        return RedirectResponse(url=f"http://{host_name}:{mapped_val}/?action=stream")

    # If it is a string (RealSense), do the Python generator
    if mapped_val and RS_ENABLED:
        def generate_rs_frames():
            logger.info("Initializing Intel RealSense Pipeline...")
            pipeline = rs.pipeline()
            config = rs.config()
            config.enable_stream(rs.stream.color, 640, 480, rs.format.bgr8, 30)
            config.enable_stream(rs.stream.depth, 640, 480, rs.format.z16, 30)
            
            try:
                profile = pipeline.start(config)
                global global_depth_scale
                global_depth_scale = profile.get_device().first_depth_sensor().get_depth_scale()
                
                while True:
                    frames = pipeline.wait_for_frames()
                    color_frame = frames.get_color_frame()
                    depth_frame = frames.get_depth_frame()
                    if not color_frame or not depth_frame:
                        continue
                    
                    global global_depth_data, global_color_frame, global_intrinsics
                    global_color_frame = np.asanyarray(color_frame.get_data())
                    global_depth_data = np.asanyarray(depth_frame.get_data())
                    global_intrinsics = depth_frame.profile.as_video_stream_profile().intrinsics
                    
                    ret, buffer = cv2.imencode('.jpg', global_color_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
                    if not ret:
                        continue
                    frame_bytes = buffer.tobytes()
                    yield (b'--frame\r\n' b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
                    time.sleep(0.01)
            except Exception as e:
                logger.error(f"RealSense Stream interrupted or missing: {e}.")
            finally:
                try:
                    pipeline.stop()
                except:
                    pass

        return StreamingResponse(generate_rs_frames(), media_type="multipart/x-mixed-replace; boundary=frame")
    
    return {"error": f"Camera {camera_id} handles Webcams externally via zero-latency mjpg-streamer."}


# ==========================================
# PHASE 4: PHOTOGRAMMETRY AI / MEASUREMENT
# ==========================================
class MeasurePoints(BaseModel):
    x1: float
    y1: float
    x2: float
    y2: float

@app.get("/api/snapshot")
async def take_snapshot():
    if global_color_frame is None:
        return {"error": "No frame available from RealSense."}
        
    def apply_underwater_color_correction(frame):
        b, g, r = cv2.split(frame)
        r = cv2.add(r, 40)
        lab = cv2.cvtColor(cv2.merge((b, g, r)), cv2.COLOR_BGR2LAB)
        l, a, bb = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
        cl = clahe.apply(l)
        corrected = cv2.cvtColor(cv2.merge((cl, a, bb)), cv2.COLOR_LAB2BGR)
        return corrected

    frame = apply_underwater_color_correction(global_color_frame)
    ret, buffer = cv2.imencode('.jpg', frame, [int(cv2.IMWRITE_JPEG_QUALITY), 100])
    if not ret:
        return {"error": "Failed to encode image."}
    b64 = base64.b64encode(buffer).decode('utf-8')
    return {"image": f"data:image/jpeg;base64,{b64}"}

@app.post("/api/measure")
async def measure_distance(pts: MeasurePoints):
    if global_depth_data is None or global_intrinsics is None or not RS_ENABLED:
        return {"error": "No depth data available or pyrealsense2>=2.54.1"}
        
    x1, y1 = int(pts.x1), int(pts.y1)
    x2, y2 = int(pts.x2), int(pts.y2)
    
    h, w = global_depth_data.shape
    x1 = max(0, min(w-1, x1)); y1 = max(0, min(h-1, y1))
    x2 = max(0, min(w-1, x2)); y2 = max(0, min(h-1, y2))
    
    d1 = global_depth_data[y1, x1] * global_depth_scale
    d2 = global_depth_data[y2, x2] * global_depth_scale
    
    if d1 <= 0 or d2 <= 0:
        return {"error": "Invalid depth at click points (cannot read distance). Make sure object is in focus."}
        
    pt1 = rs.rs2_deproject_pixel_to_point(global_intrinsics, [x1, y1], d1)
    pt2 = rs.rs2_deproject_pixel_to_point(global_intrinsics, [x2, y2], d2)
    
    dist_m = math.sqrt((pt1[0]-pt2[0])**2 + (pt1[1]-pt2[1])**2 + (pt1[2]-pt2[2])**2)
    dist_cm = dist_m * 100.0
    
    return {"distance_cm": dist_cm}

class ExportRequest(BaseModel):
    water_factor: float = 1.33

@app.post("/api/export_model")
async def export_3d_model(req: ExportRequest):
    if global_depth_data is None or global_intrinsics is None or global_color_frame is None:
        return {"error": "Camera depth/color data not ready or connected."}
        
    try:
        # numpy vectorized PLY construction for insane speed and custom scaling
        depth_img = global_depth_data.copy()
        color_img = global_color_frame.copy() 
        
        h, w = depth_img.shape
        x, y = np.meshgrid(np.arange(w), np.arange(h))
        x = x.flatten()
        y = y.flatten()
        
        # APPLY WATER CORRECTION ALGORITHM DIRECTLY TO Z GEOMETRY
        z = depth_img.flatten() * global_depth_scale * req.water_factor
        
        valid = z > 0
        x = x[valid]
        y = y[valid]
        z = z[valid]
        
        fx = global_intrinsics.fx; fy = global_intrinsics.fy
        ppx = global_intrinsics.ppx; ppy = global_intrinsics.ppy
        
        X = (x - ppx) * z / fx
        Y = (y - ppy) * z / fy
        Z = z
        
        colors = color_img.reshape(-1, 3)[valid]
        R = colors[:, 2] # BGR to RGB
        G = colors[:, 1]
        B = colors[:, 0]
        
        filename = f"NEMESIS_CoralGarden_{int(time.time())}.ply"
        filepath = os.path.join(os.path.dirname(__file__), filename)
        
        header = f"""ply
format binary_little_endian 1.0
element vertex {len(Z)}
property float x
property float y
property float z
property uchar red
property uchar green
property uchar blue
end_header
"""
        dt = np.dtype([('x', 'f4'), ('y', 'f4'), ('z', 'f4'), ('r', 'u1'), ('g', 'u1'), ('b', 'u1')])
        data = np.empty(len(Z), dtype=dt)
        data['x'] = X; data['y'] = Y; data['z'] = Z
        data['r'] = R; data['g'] = G; data['b'] = B
        
        with open(filepath, 'wb') as f:
            f.write(header.encode('utf-8'))
            f.write(data.tobytes())
            
        return {"status": "success", "file": filename, "points": len(Z)}
        
    except Exception as e:
        logger.error(f"Failed to export 3D PLY: {e}")
        return {"error": str(e)}

@app.get("/api/download_model/{filename}")
async def download_model(filename: str):
    filepath = os.path.join(os.path.dirname(__file__), filename)
    if os.path.exists(filepath):
        return FileResponse(path=filepath, filename=filename, media_type='application/octet-stream')
    return {"error": "File not found"}

if __name__ == "__main__":
    logger.info("Starting Unified Fast Server on 0.0.0.0:8000")
    uvicorn.run(app, host="0.0.0.0", port=8000)
