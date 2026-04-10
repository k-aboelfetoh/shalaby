import sys
import cv2
import requests
import numpy as np
import logging
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QGridLayout, 
                             QLabel, QStackedWidget, QVBoxLayout, QMessageBox)
from PyQt5.QtCore import QThread, pyqtSignal, Qt
from PyQt5.QtGui import QImage, QPixmap

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

class CameraStreamThread(QThread):
    """
    QThread to asynchronously fetch an MJPEG stream without freezing the main UI.
    Receives frames via HTTP multipart stream, decodes them, and emits to UI.
    """
    # Signal to update image in main thread: QImage, camera_id
    change_pixmap_signal = pyqtSignal(QImage, int)
    # Signal to report connection errors: camera_id, error_message
    error_signal = pyqtSignal(int, str)

    def __init__(self, camera_id, url):
        super().__init__()
        self.camera_id = camera_id
        self.url = url
        self._run_flag = True

    def run(self):
        while self._run_flag:
            try:
                # stream=True keeps the connection open for continuous reading
                res = requests.get(self.url, stream=True, timeout=5)
                if res.status_code != 200:
                    self.error_signal.emit(self.camera_id, f"HTTP Error {res.status_code}")
                    self.msleep(2000) # Wait before retry
                    continue
                
                bytes_data = bytes()
                # Read 1024 chunks continuously
                for chunk in res.iter_content(chunk_size=1024):
                    if not self._run_flag:
                        break
                    
                    bytes_data += chunk
                    
                    # Look for JPEG Start of Image (SOI) and End of Image (EOI) markers
                    a = bytes_data.find(b'\xff\xd8')
                    b = bytes_data.find(b'\xff\xd9')
                    
                    if a != -1 and b != -1:
                        # Ensures SOI comes before EOI
                        if b > a:
                            # Extract JPEG fully
                            jpg = bytes_data[a:b+2]
                            bytes_data = bytes_data[b+2:]
                            
                            # Decode image array safely using OpenCV
                            img_np = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
                            
                            if img_np is not None:
                                # OpenCV format is BGR, we need RGB for PyQt
                                rgb_image = cv2.cvtColor(img_np, cv2.COLOR_BGR2RGB)
                                h, w, ch = rgb_image.shape
                                bytes_per_line = ch * w
                                
                                # Convert to QImage directly
                                convert_to_Qt_format = QImage(rgb_image.data, w, h, bytes_per_line, QImage.Format_RGB888)
                                
                                # Emit a deep copy so safe to use across threads
                                self.change_pixmap_signal.emit(convert_to_Qt_format.copy(), self.camera_id)
                        else:
                            # Edge case: Fragmented packets, we missed the previous SOI. Resync by slicing up to new SOI.
                            bytes_data = bytes_data[a:]

            except requests.exceptions.RequestException as e:
                # Connection dropped, server down, or network issue
                self.error_signal.emit(self.camera_id, str(e))
                self.msleep(2000) # Wait 2 seconds before attempting reconnection

    def stop(self):
        """Sets flag to stop reading and wait for thread termination."""
        self._run_flag = False
        self.wait()

class MainWindow(QMainWindow):
    """
    Main PySide/PyQt Window containing the video grids and inputs to toggle focus mode.
    """
    def __init__(self, server_ip="192.168.1.100", server_port=8000):
        super().__init__()
        self.setWindowTitle("NEMESIS ROV - Camera Control Station")
        self.resize(1280, 720) # Startup size

        # Default Settings
        self.server_ip = server_ip
        self.server_port = server_port
        self.num_cameras = 6
        
        # State tracking
        self.current_focus_id = 0
        self.is_grid_mode = True

        self.init_ui()
        self.start_streams()

    def init_ui(self):
        """Build the UI structure: Grid Mode and Focus Mode within a stacked widget."""
        self.central_widget = QStackedWidget()
        self.setCentralWidget(self.central_widget)

        # ---- Grid Mode Setup (2 Rows x 3 Columns) ----
        self.grid_widget = QWidget()
        self.grid_layout = QGridLayout(self.grid_widget)
        self.grid_layout.setContentsMargins(5, 5, 5, 5)
        self.grid_layout.setSpacing(5)
        
        self.grid_labels = []
        for i in range(self.num_cameras):
            lbl = QLabel(f"Camera {i} Disconnected\nWaiting for stream...")
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet("background-color: black; color: white; border: 1px solid gray; font-size: 16px;")
            self.grid_labels.append(lbl)
            
            row = i // 3 # 0 or 1
            col = i % 3  # 0, 1, or 2
            self.grid_layout.addWidget(lbl, row, col)

        # ---- Focus Mode Setup ----
        self.focus_widget = QWidget()
        self.focus_layout = QVBoxLayout(self.focus_widget)
        self.focus_layout.setContentsMargins(5, 5, 5, 5)
        
        self.focus_label = QLabel(f"Focus Mode - Camera {self.current_focus_id}")
        self.focus_label.setAlignment(Qt.AlignCenter)
        self.focus_label.setStyleSheet("background-color: black; color: white; border: 1px solid gray; font-size: 24px;")
        self.focus_layout.addWidget(self.focus_label)

        # Add to stack and default to Grid view
        self.central_widget.addWidget(self.grid_widget)
        self.central_widget.addWidget(self.focus_widget)

    def start_streams(self):
        """Spin up Async QThreads for all our requested camera feeds."""
        self.threads = []
        for i in range(self.num_cameras):
            url = f"http://{self.server_ip}:{self.server_port}/stream/{i}"
            thread = CameraStreamThread(camera_id=i, url=url)
            thread.change_pixmap_signal.connect(self.update_image)
            thread.error_signal.connect(self.handle_error)
            thread.start()
            self.threads.append(thread)

    def update_image(self, qt_image, camera_id):
        """Slot for QThread to push freshly decoded QImage into our labels."""
        try:
            # 1. Update grid label (always running in background for fast switching)
            grid_lbl = self.grid_labels[camera_id]
            # Fast aspect ratio scaling without blurring for performance
            scaled_grid_img = qt_image.scaled(grid_lbl.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            grid_lbl.setPixmap(QPixmap.fromImage(scaled_grid_img))

            # 2. Update focus label if it's currently selected in focus mode
            if not self.is_grid_mode and self.current_focus_id == camera_id:
                scaled_focus_img = qt_image.scaled(self.focus_label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.focus_label.setPixmap(QPixmap.fromImage(scaled_focus_img))
        except Exception as e:
            logger.error(f"Error drawing frame onto canvas UI for cam {camera_id}: {e}")

    def handle_error(self, camera_id, error_msg):
        """Slot to handle disconnects or server issues visually."""
        disconnect_msg = f"Camera {camera_id} Disconnected\n{error_msg}"
        self.grid_labels[camera_id].setText(disconnect_msg)
        
        if not self.is_grid_mode and self.current_focus_id == camera_id:
            self.focus_label.setText(disconnect_msg)

    def keyPressEvent(self, event):
        """
        Keyboard handling:
        Requirement: 
         - 'F' toggles Mode
         - 'Right'/'Left' cycles focus index
        """
        if event.key() == Qt.Key_F:
            self.is_grid_mode = not self.is_grid_mode
            if self.is_grid_mode:
                self.central_widget.setCurrentWidget(self.grid_widget)
            else:
                self.central_widget.setCurrentWidget(self.focus_widget)
                self.focus_label.clear()
                self.focus_label.setText(f"Switching to Camera {self.current_focus_id}...")
        
        elif event.key() == Qt.Key_Right:
            if not self.is_grid_mode:
                self.current_focus_id = (self.current_focus_id + 1) % self.num_cameras
                self.focus_label.clear()
                self.focus_label.setText(f"Switching to Camera {self.current_focus_id}...")

        elif event.key() == Qt.Key_Left:
            if not self.is_grid_mode:
                self.current_focus_id = (self.current_focus_id - 1) % self.num_cameras
                self.focus_label.clear()
                self.focus_label.setText(f"Switching to Camera {self.current_focus_id}...")
        
        else:
            # Handle standard Qt Events like 'Escape' closing app if needed
            super().keyPressEvent(event)

    def closeEvent(self, event):
        """Hook window closing, clean up threads safely."""
        logger.info("Cleaning up background camera threads...")
        for thread in self.threads:
            thread.stop()
        event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    
    # Can allow passing Raspberry Pi IP from command-line arguments 
    # e.g., 'python client_gui.py 192.168.1.5'
    server_ip = "192.168.1.100" 
    if len(sys.argv) > 1:
        server_ip = sys.argv[1]
    
    logger.info(f"Targeting Streaming Server at {server_ip}:8000")
    
    window = MainWindow(server_ip=server_ip)
    # Start maximized if preferred by simply replacing with window.showMaximized()
    window.show()
    sys.exit(app.exec_())
