import uvicorn
from fastapi import FastAPI
from fastapi.responses import StreamingResponse, HTMLResponse
import pyrealsense2 as rs
import numpy as np
import cv2

app = FastAPI()

# Global pipeline
pipeline = None

def init_camera():
    global pipeline
    try:
        pipeline = rs.pipeline()
        config = rs.config()
        # إعداد دقة الكاميرا ومعدل الإطارات (640x480 مناسب لشبكة الراسبري باي)
        config.enable_stream(rs.stream.color, 640, 480, rs.format.bgr8, 30)
        # يمكن تفعيل العمق أيضاً لكن هنا نختبر الصورة الملونة الأساسية
        # config.enable_stream(rs.stream.depth, 640, 480, rs.format.z16, 30)
        
        pipeline.start(config)
        print("تم تشغيل كاميرا Intel RealSense بنجاح.")
        return True
    except Exception as e:
        print(f"خطأ في تشغيل الكاميرا: {e}")
        pipeline = None
        return False

def generate_frames():
    global pipeline
    if pipeline is None:
        init_camera()
        
    while True:
        if pipeline is None:
            # رسالة خطأ في حالة عدم وجود الكاميرا
            yield (b'--frame\r\n'
                   b'Content-Type: text/plain\r\n\r\n'
                   b'Camera not connected or error occurred.\r\n')
            break
            
        try:
            # انتظار التقاط الإطار من الكاميرا
            frames = pipeline.wait_for_frames()
            color_frame = frames.get_color_frame()
            if not color_frame:
                continue
                
            # تحويل الإطار إلى مصفوفة Numpy ليتعامل معها OpenCV
            color_image = np.asanyarray(color_frame.get_data())
            
            # ضغط الصورة إلى JPEG بوضوح 80 لتقليل التقطيع على الشبكة
            encode_param = [int(cv2.IMWRITE_JPEG_QUALITY), 80]
            ret, buffer = cv2.imencode('.jpg', color_image, encode_param)
            frame_bytes = buffer.tobytes()
            
            # إرسال الإطار المتدفق للمتصفح (MJPEG)
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
        except Exception as e:
            print(f"حدث خطأ أثناء قراءة الإطار: {e}")
            break

@app.get("/")
def index():
    # واجهة بسيطة لعرض البث
    html_content = """
    <html>
        <head>
            <title>Intel RealSense Web Stream Test</title>
            <style>
                body { background-color: #1a1a2e; color: #e94560; text-align: center; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; }
                h1 { margin-top: 50px; }
                p { color: #fff; }
                .video-container { 
                    margin-top: 20px; 
                    display: inline-block;
                    border: 4px solid #16213e; 
                    border-radius: 12px; 
                    overflow: hidden;
                    box-shadow: 0 4px 15px rgba(0,0,0,0.5);
                }
                img { max-width: 100%; display: block; }
            </style>
        </head>
        <body>
            <h1>RealSense D435i Test Stream</h1>
            <p>If you see the video below, the camera is properly configured and working on the Raspberry Pi.</p>
            <div class="video-container">
                <img src="/video_feed" alt="Video Stream - Reconnect camera if not showing">
            </div>
        </body>
    </html>
    """
    return HTMLResponse(content=html_content)

@app.get("/video_feed")
def video_feed():
    return StreamingResponse(generate_frames(), media_type="multipart/x-mixed-replace; boundary=frame")

@app.on_event("shutdown")
def shutdown_event():
    global pipeline
    if pipeline:
        pipeline.stop()
        print("تم إيقاف الكاميرا بأمان.")

if __name__ == '__main__':
    print("=========================================================")
    print("         Intel RealSense Streamer Server Started         ")
    print("=========================================================")
    print("To view the stream, open browser on your Laptop and go to:")
    print("http://<raspberry_pi_ip_address>:8000")
    print("=========================================================")
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")
