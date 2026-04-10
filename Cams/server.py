import cv2
import threading
import time
import uvicorn
import numpy as np
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="NEMESIS ROV Camera Server", description="Ultra-low latency MJPEG Streaming Server for 6 cameras")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ThreadedCamera:
    """
    Threaded Camera Reader class for standard USB Webcams and raw RealSense streams.
    """
    def __init__(self, src=0, width=640, height=480, fps=30, is_intel=False):
        self.src = src
        self.cap = cv2.VideoCapture(self.src, cv2.CAP_V4L2)
        
        if self.cap.isOpened():
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            if not is_intel:
                # Enforce MJPG to offload compression for webcams
                self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc('M', 'J', 'P', 'G'))
                self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
                self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
                self.cap.set(cv2.CAP_PROP_FPS, fps)
            else:
                # Intel RealSense UVC standard backend workaround without pyrealsense2
                # We specifically request YUYV, which RealSense RGB sensors support via V4L2 cleanly.
                self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc('Y', 'U', 'Y', 'V'))
                
            self.grabbed, self.frame = self.cap.read()
            if not self.grabbed:
                logger.warning(f"Could not grab initial frame from camera {self.src}")
        else:
            logger.error(f"Failed to open camera index {self.src}")
            self.grabbed = False
            self.frame = None

        self.started = False
        self.read_lock = threading.Lock()
        
    def start(self):
        if self.started:
            return self
        self.started = True
        self.thread = threading.Thread(target=self.update, args=(), daemon=True)
        self.thread.start()
        return self

    def update(self):
        while self.started:
            if not self.cap.isOpened():
                time.sleep(1)
                continue
                
            grabbed, frame = self.cap.read()
            if grabbed:
                with self.read_lock:
                    self.grabbed = grabbed
                    self.frame = frame
            else:
                time.sleep(0.1)
                
    def read(self):
        with self.read_lock:
            frame = self.frame.copy() if self.frame is not None else None
            grabbed = self.grabbed
        return grabbed, frame

    def stop(self):
        self.started = False
        if hasattr(self, 'thread') and self.thread.is_alive():
            self.thread.join()
        if self.cap.isOpened():
            self.cap.release()

# Global dictionary to hold camera instances
cameras = {}

@app.on_event("startup")
def startup_event():
    logger.info("Scanning for connected cameras automatically...")
    logical_id = 0
    # Scan typical video nodes from /dev/video0 to /dev/video20
    for physical_id in range(25):
        if logical_id >= 6: # Limit to 6 cameras per dashboard layout
            break
            
        try:
            # Fast check: Can we open and read a frame? (Filters out metadata nodes)
            cap = cv2.VideoCapture(physical_id, cv2.CAP_V4L2)
            if not cap.isOpened():
                continue
                
            ret, _ = cap.read()
            cap.release()
            
            if ret:
                # First try standard init (MJPG)
                cam = ThreadedCamera(src=physical_id, is_intel=False)
                cam.start()
                time.sleep(0.5) # Allow thread to attempt frame grab
                
                # If standard init fails to grab, fallback to YUYV (often needed for Intel RealSense streams)
                if not cam.grabbed:
                    cam.stop()
                    logger.info(f"/dev/video{physical_id} MJPG grab failed. Retrying with YUYV (Intel RealSense settings)...")
                    cam = ThreadedCamera(src=physical_id, is_intel=True)
                    cam.start()
                    time.sleep(0.5)
                
                if cam.grabbed:
                    cameras[logical_id] = cam
                    logger.info(f"Initialized & started logical camera {logical_id} using /dev/video{physical_id}")
                    logical_id += 1
                else:
                    cam.stop()
                    logger.warning(f"Failed to capture from /dev/video{physical_id} after retries.")
                    
        except Exception as e:
            logger.error(f"Failed to test /dev/video{physical_id}: {e}")

@app.on_event("shutdown")
def shutdown_event():
    """Cleanly shut down all cameras."""
    for i, cam in cameras.items():
        cam.stop()
        logger.info(f"Stopped camera {i}")

def generate_frames(camera_id: int):
    """Generator function to yield JPEG frames for the MJPEG stream."""
    cam = cameras.get(camera_id)
    if not cam:
        return
    
    while True:
        grabbed, frame = cam.read()
        
        # If no frame available (disconnected/error), yield a blank/error frame or just sleep
        if not grabbed or frame is None:
            time.sleep(0.1)
            continue
            
        # Encode the frame into JPEG format. Quality 80 provides a good balance between size & quality.
        ret, buffer = cv2.imencode('.jpg', frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if not ret:
            logger.warning(f"Failed to encode frame for camera {camera_id}")
            time.sleep(0.01)
            continue
            
        frame_bytes = buffer.tobytes()
        
        # Yield the multipart boundary with the image bytes
        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
        
        # Adding a tiny delay prevents maxing out CPU if frame reading outpaces encoder. 
        # For 30 FPS, ~33ms per frame. Let the thread sleep approx 10ms to yield execution.
        time.sleep(0.01)

# Requirement 5: Expose 6 separate HTTP endpoints
@app.get("/stream/{camera_id}")
async def video_feed(camera_id: int):
    """
    Endpoint for the MJPEG stream of a given camera ID.
    Example usage: http://<PI_IP>:8000/stream/0
    """
    if camera_id not in cameras:
        return {"error": "Camera not found or not initialized."}
        
    return StreamingResponse(
        generate_frames(camera_id), 
        media_type="multipart/x-mixed-replace; boundary=frame"
    )

if __name__ == "__main__":
    # Run the server. Bind to 0.0.0.0 to allow external access from the laptop
    uvicorn.run(app, host="0.0.0.0", port=8000)
