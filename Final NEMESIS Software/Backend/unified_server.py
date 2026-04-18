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

global_color_frame = None

global_ai_enabled = False
global_crab_count = 0
global_is_recording = False

RS_ENABLED = False
STREAM_PROCS = {} # Keep track of mjpg_streamer processes to pause/resume
STREAM_NODES = {} # Keep track of nodes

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
def find_esp32_port(verbose=False):
    try:
        ports = serial.tools.list_ports.comports()
        for port in ports:
            desc = port.description.lower()
            hwid = port.hwid.lower()
            if any(keyword in desc for keyword in ["cp210", "ch340", "uart", "usb-serial", "esp32"]) or \
               any(keyword in hwid for keyword in ["cp210", "ch340", "10c4:ea60", "1a86:7523"]):
                if verbose:
                    logger.info(f"Smart Detection: ESP32 found on {port.device} ({port.description})")
                return port.device
    except Exception as e:
        pass
    return None

esp32_serial = None

def init_serial(verbose=True):
    global esp32_serial
    port = find_esp32_port(verbose=verbose)
    if port:
        try:
            esp32_serial = serial.Serial(port, 115200, timeout=0.1)
            logger.info(f"Successfully connected to ESP32 on {port}")
        except Exception as e:
            if verbose:
                logger.error(f"Failed to open port {port}: {e}")
            esp32_serial = None
    else:
        if verbose:
            logger.warning("ESP32 NOT FOUND. Serial commands will be discarded. Please check USB connection.")

init_serial(verbose=True)

def send_to_esp32(surge, sway, heave, yaw, arm, sols=0, pid_enable=0):
    global esp32_serial
    if esp32_serial and esp32_serial.is_open:
        try:
            packet = struct.pack('<BffffBBBB', 0xA5, float(surge), float(sway), float(heave), float(yaw), int(arm), int(sols), int(pid_enable), 0x5A)
            esp32_serial.write(packet)
            esp32_serial.flush()
        except Exception as e:
            logger.error(f"Error writing to serial: {e}")
            try:
                esp32_serial.close()
            except:
                pass
            esp32_serial = None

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
            # Ignore Pi hardware blocks (ISP/codec) and generic loopbacks, accept anything else as a valid webcam
            if "bcm2835" in device_name or "platform" in device_name or "loopback" in device_name:
                is_valid_usb_device = False
            else:
                is_valid_usb_device = True
        else:
            if is_valid_usb_device:
                if not any(n == line for n in standard_nodes):
                    standard_nodes.append(line)
                is_valid_usb_device = False

    cam_id = 1
    global STREAM_PROCS, STREAM_NODES
    
    for proc in STREAM_PROCS.values():
        if proc: proc.terminate()
    STREAM_PROCS.clear()
    STREAM_NODES.clear()

    for node in standard_nodes:
        if cam_id > 6:
            break
        
        port = 8080 + (cam_id - 1)
        LOGICAL_CAM_MAP[cam_id] = port
        STREAM_NODES[cam_id] = node
        
        # Force foreground run so Python holds the PID, making pause/resume possible
        cmd = ["mjpg_streamer", "-i", f"input_uvc.so -d {node} -r 640x480 -f 15 -m -q 90", "-o", f"output_http.so -w /usr/local/share/mjpg-streamer/www -p {port}"]
        
        subprocess.run(f"v4l2-ctl -d {node} --set-ctrl sharpness=10 2>/dev/null", shell=True)
        
        STREAM_PROCS[cam_id] = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
        logger.info(f"Launched mjpg-streamer for {node} on port {port} [PID {STREAM_PROCS[cam_id].pid}]")
        time.sleep(0.5)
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
        last_esp_reconnect_time = 0
        while True:
            # Smart auto-reconnect ESP32
            global esp32_serial
            if esp32_serial is None or not esp32_serial.is_open:
                current_time = time.time()
                if current_time - last_esp_reconnect_time > 2.0:
                    init_serial(verbose=False)
                    last_esp_reconnect_time = current_time
                    
            cam_statuses = {}
            for logical_id, path in LOGICAL_CAM_MAP.items():
                status = "ONLINE" if isinstance(path, int) or os.path.exists(path) else "OFFLINE"
                cam_statuses[str(logical_id)] = {"port": path, "status": status}
            
            esp_status = "ONLINE" if esp32_serial and esp32_serial.is_open else "OFFLINE"
            
            imu_roll = 0.0
            imu_pitch = 0.0
            imu_state = 0
            if esp_status == "ONLINE":
                try:
                    while esp32_serial.in_waiting >= 11:
                        if esp32_serial.read(1) == b'\xB5':
                            imu_data = esp32_serial.read(10)
                            if len(imu_data) == 10 and imu_data[9] == 0x5B:
                                imu_roll = struct.unpack('<f', imu_data[0:4])[0]
                                imu_pitch = struct.unpack('<f', imu_data[4:8])[0]
                                imu_state = imu_data[8]
                except Exception as e:
                    logger.error(f"ESP32 Read Error: {e}")
                    try:
                        esp32_serial.close()
                    except:
                        pass
                    esp32_serial = None
                    esp_status = "OFFLINE"
            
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
# 4. SYSTEM & CONFIG ENDPOINTS
# ==========================================
@app.get("/api/config")
def get_config():
    try:
        with open("config.json", "r") as f:
            return json.load(f)
    except:
        return {}

@app.post("/api/config")
async def save_config(request: Request):
    try:
        data = await request.json()
        with open("config.json", "w") as f:
            json.dump(data, f, indent=4)
        return {"status": "Config saved successfully"}
    except Exception as e:
        return {"error": str(e)}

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

@app.post("/api/reboot_pi")
async def reboot_pi():
    logger.critical("RASPBERRY PI HARD REBOOT INITIATED VIA API.")
    stop_motors()
    os.system("sudo reboot")
    return {"status": "rebooting"}

@app.get("/api/logs")
async def get_logs():
    try:
        output = subprocess.check_output(["journalctl", "-u", "rov.service", "-n", "100", "--no-pager"]).decode("utf-8")
        return {"logs": output}
    except Exception as e:
        return {"logs": f"Error fetching logs over SSH or Service not running: {e}\nIf running locally, journalctl might not be available."}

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

@app.post("/api/camera/toggle")
async def toggle_camera(req: dict):
    cam_id = req.get("camera_id")
    state = req.get("state")
    if cam_id not in LOGICAL_CAM_MAP:
        return {"error": "Invalid camera ID"}
    
    global STREAM_PROCS, STREAM_NODES
    proc = STREAM_PROCS.get(cam_id)
    
    if state == "pause":
        if proc:
            proc.terminate()
            proc.wait()
            STREAM_PROCS[cam_id] = None
            logger.info(f"Stream paused for CAM {cam_id} [Bandwidth saved]")
    elif state == "resume":
        if proc is None and cam_id in STREAM_NODES:
            node = STREAM_NODES[cam_id]
            port = LOGICAL_CAM_MAP[cam_id]
            cmd = ["mjpg_streamer", "-i", f"input_uvc.so -d {node} -r 640x480 -f 15 -m -q 90", "-o", f"output_http.so -w /usr/local/share/mjpg-streamer/www -p {port}"]
            STREAM_PROCS[cam_id] = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            logger.info(f"Stream resumed for CAM {cam_id} [PID {STREAM_PROCS[cam_id].pid}]")
            
    return {"status": "success", "camera_id": cam_id, "state": state}

@app.get("/stream/{camera_id}")
async def video_feed(camera_id: int, request: Request):
    if camera_id not in LOGICAL_CAM_MAP:
        return {"error": f"Camera {camera_id} is unplugged or unavailable."}
        
    mapped_val = LOGICAL_CAM_MAP[camera_id]
    proc = STREAM_PROCS.get(camera_id)
    
    if proc is None:
        # Prevent breaking image tags by returning a fast empty response to paused streams
        return {"error": "Stream Paused."}
        
    if isinstance(mapped_val, int):
        host_name = request.url.hostname
        if host_name in ["localhost", "127.0.0.1"]:
            host_name = request.client.host
        return RedirectResponse(url=f"http://{host_name}:{mapped_val}/?action=stream")

    return {"error": "Invalid mapped value entirely"}


# ==========================================
# PHASE 4: SNAPSHOT / RECORDING MEASUREMENT
# ==========================================


if __name__ == "__main__":
    logger.info("Starting Unified Fast Server on 0.0.0.0:8000")
    uvicorn.run(app, host="0.0.0.0", port=8000)
