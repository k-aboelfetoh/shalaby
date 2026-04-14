import cv2
import requests
import time
import os
import sys

try:
    from ultralytics import YOLO
except ImportError:
    print("❌ ERROR: 'ultralytics' library is not found on your Laptop!")
    print("Please install it running: pip install ultralytics")
    sys.exit()

# ==========================================
# NEMESIS TOPSIDE AI INFERENCE NODE
# ==========================================
# This script runs on the CO-PILOT Windows Laptop.
# It connects to the Raspberry Pi MJPEG stream, 
# performs YOLOv8 inference without causing Pi latency, 
# and silently updates the Pi's dashboard crab counter.

# 1. SETTINGS
PI_IP = "127.0.0.1"  # Change this to your Pi's IP (e.g., "192.168.137.144") before the run
CAM_ID = 2  # The camera pointing at the crabs
STREAM_URL = f"http://{PI_IP}:8000/stream/{CAM_ID}"
UPDATE_API_URL = f"http://{PI_IP}:8000/api/ai/update_count"
MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "AI_Models", "best.pt")

# 2. LOAD MODEL
print(f"[YOLO] Loading High-Performance Topside Model: {MODEL_PATH}")
if not os.path.exists(MODEL_PATH):
    print("❌ ERROR: Model path is incorrect!")
    sys.exit()

model = YOLO(MODEL_PATH)
print("✅ [YOLO] Model loaded successfully.")

# 3. VIDEO CAPTURE
print(f"[STREAM] Connecting to NEMESIS Subsea Stream: {STREAM_URL}")
cap = cv2.VideoCapture(STREAM_URL)

if not cap.isOpened():
    print("❌ ERROR: Could not open the specified stream. Is the Pi server running?")
    sys.exit()

print("✅ Stream connected. Starting Topside Inference Engine...")
print("Press 'Q' to quit.")

cv2.namedWindow("NEMESIS: TOPSIDE SPECIES AI", cv2.getWindowImageRect("NEMESIS: TOPSIDE SPECIES AI")[2] >= 0 and cv2.WINDOW_NORMAL or cv2.WINDOW_AUTOSIZE)
cv2.resizeWindow("NEMESIS: TOPSIDE SPECIES AI", 800, 600)

last_post_time = 0
# Post update to Pi 3 times per second to keep Dash counter smooth but low network overhead
post_interval = 0.33  

while True:
    ret, frame = cap.read()
    if not ret:
        print("⚠️ Waiting for stream...")
        time.sleep(1)
        cap = cv2.VideoCapture(STREAM_URL)
        continue

    # Perform YOLOv8 inference silently
    results = model(frame, verbose=False)
    
    crab_count = 0
    # Process results and draw bounding boxes
    for r in results:
        boxes = r.boxes
        for box in boxes:
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            conf = float(box.conf[0])
            cls_id = int(box.cls[0])
            label = model.names[cls_id]
            
            # For 2026 MATE Task 2: ONLY count and highlight the Invasive 'European Green Crab'
            if 'green' in label.lower() or 'european' in label.lower() or 'european_green_crab' in label.lower():
                crab_count += 1
                
                # Professional visuals for the Judge Screen - Red Box for Invasive Species
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 2)
                cv2.putText(frame, f"INVASIVE {conf:.2f}", (x1, max(y1 - 10, 20)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
            else:
                # Optionally draw native species in a different color, uncounted
                cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 200, 0), 1)
                cv2.putText(frame, f"Native {conf:.2f}", (x1, max(y1 - 10, 20)), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 200, 0), 1)

    # UI Overlay text on top of the stream window
    cv2.putText(frame, f"TARGET: European_Green_Crab", (20, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
    cv2.putText(frame, f"REAL-TIME COUNT: {crab_count}", (20, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 255, 0), 3)

    # Display heavily annotated frame right on the user's laptop screen (Zero Latency hit to Pi)
    cv2.imshow("NEMESIS: TOPSIDE SPECIES AI", frame)
    
    # Send purely numerical count variable to Raspberry Pi Backend via API
    current_time = time.time()
    if current_time - last_post_time >= post_interval:
        try:
            requests.post(UPDATE_API_URL, json={"count": crab_count}, timeout=0.3)
        except requests.exceptions.RequestException:
            pass  # Ignore intermittent network dropping so we don't crash
        last_post_time = current_time

    # Exit mechanism
    if cv2.waitKey(1) & 0xFF == ord('q'):
        print("[EXIT] Shutting down Topside inference...")
        break

cap.release()
cv2.destroyAllWindows()
