"""
====================================================
  Auto 3D Reconstruction Pipeline — COLMAP Edition
  استخراج فريمات + COLMAP + MeshLab أوتوماتيك
====================================================
المتطلبات:
  pip install opencv-python
  + COLMAP مثبت (راجع التعليمات)
  + MeshLab مثبت (meshlab.net)
"""

import cv2 as cv
import subprocess
import sys
from pathlib import Path
import time

# ============================================================
#   ⚙️  إعدادات — غيّر القيم دي بس
# ============================================================

VIDEO_PATH   = Path(r"C:\Users\omark\Desktop\IN\20260404_163842.mp4")          # مسار الفيديو بتاعك
OUTPUT_ROOT  = Path(r"C:\Users\omark\Desktop\OUT")     # فولدر الإخراج الرئيسي

# مسارات البرامج
COLMAP_BAT   = Path(r"C:\Users\omark\COLMAP.bat")  # لازم تعمل ملف COLMAP.bat فيه السطر: "C:\Tools\colmap\colmap.exe" %*
MESHLAB_EXE  = Path(r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\MeshLab\MeshLab.lnk")

# إعدادات استخراج الفريمات
MAX_FRAMES     = 200   # أقصى عدد صور
THRESHOLD_BLUR = 65    # قلله لو الصور قليلة (min: 10)
THRESHOLD_DIFF = 15    # قلله لو الصور قليلة (min: 5)

# ============================================================
#   الكود — مش محتاج تغير حاجة تحت
# ============================================================

FRAMES_DIR = OUTPUT_ROOT / "images"   # COLMAP بيحتاج الفولدر اسمه images
SPARSE_DIR = OUTPUT_ROOT / "sparse"
DENSE_DIR  = OUTPUT_ROOT / "dense"
DB_PATH    = OUTPUT_ROOT / "database.db"
FINAL_MESH = DENSE_DIR  / "meshed-poisson.ply"


def log(msg, symbol="›"):
    print(f"  {symbol}  {msg}")


def step(title):
    print(f"\n{'─'*52}")
    print(f"  {title}")
    print(f"{'─'*52}")


def run_cmd(args, desc=""):
    if desc:
        log(desc)
    try:
        result = subprocess.run(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace"
        )
        for line in result.stdout.splitlines():
            line = line.strip()
            if any(k in line.lower() for k in ["error", "warning", "done", "found", "processed", "%"]):
                print(f"  │  {line}")
        return result.returncode == 0
    except FileNotFoundError:
        log(f"مش قادر يلاقي: {args[0]}", "✗")
        return False


# ─── الخطوة 1: استخراج الفريمات ───────────────────────────
def extract_frames():
    step("الخطوة 1 / 5 — استخراج الفريمات من الفيديو")

    if not VIDEO_PATH.exists():
        log(f"خطأ: الفيديو مش موجود في {VIDEO_PATH}", "✗")
        sys.exit(1)

    FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    log(f"الفيديو: {VIDEO_PATH}")
    log(f"فولدر الصور: {FRAMES_DIR}")

    cap   = cv.VideoCapture(str(VIDEO_PATH))
    fps   = cap.get(cv.CAP_PROP_FPS)
    total = int(cap.get(cv.CAP_PROP_FRAME_COUNT))
    log(f"مدة الفيديو: {total/fps:.1f}s  |  FPS: {fps:.0f}  |  إجمالي الفريمات: {total}")

    previous_frame = None
    saved = 0

    while True:
        ret, frame = cap.read()
        if not ret or saved >= MAX_FRAMES:
            break

        gray = cv.cvtColor(frame, cv.COLOR_BGR2GRAY)

        if cv.Laplacian(gray, cv.CV_64F).var() < THRESHOLD_BLUR:
            continue

        if previous_frame is not None:
            if cv.absdiff(gray, previous_frame).mean() < THRESHOLD_DIFF:
                continue

        cv.imwrite(str(FRAMES_DIR / f"frame_{saved:04d}.jpg"), frame,
                   [cv.IMWRITE_JPEG_QUALITY, 95])
        previous_frame = gray
        saved += 1

        bar = "█" * (saved * 20 // MAX_FRAMES) + "░" * (20 - saved * 20 // MAX_FRAMES)
        print(f"\r  [{bar}] {saved}/{MAX_FRAMES}", end="", flush=True)

    cap.release()
    print()
    log(f"تم حفظ {saved} صورة", "✓")

    if saved < 30:
        log(f"تحذير: {saved} صورة قليلة — قلل THRESHOLD_BLUR أو THRESHOLD_DIFF", "⚠")

    return saved


# ─── الخطوة 2-5: COLMAP Pipeline ──────────────────────────
def run_colmap():
    if not COLMAP_BAT.exists():
        log(f"COLMAP مش موجود في: {COLMAP_BAT}", "✗")
        log("نزّله بالأوامر دي في CMD:", "!")
        log('curl -L -o C:\\colmap.zip https://github.com/colmap/colmap/releases/latest/download/COLMAP-3.13-windows-no-cuda.zip')
        log('mkdir C:\\Tools')
        log('tar -xf C:\\colmap.zip -C C:\\Tools\\')
        log('rename C:\\Tools\\COLMAP-3.13-windows-no-cuda C:\\Tools\\colmap')
        sys.exit(1)

    colmap = str(COLMAP_BAT)
    SPARSE_DIR.mkdir(parents=True, exist_ok=True)
    DENSE_DIR.mkdir(parents=True, exist_ok=True)

    # الخطوة 2: Feature Extraction
    step("الخطوة 2 / 5 — استخراج Features من الصور")
    ok = run_cmd([
        colmap, "feature_extractor",
        "--database_path",               str(DB_PATH),
        "--image_path",                  str(FRAMES_DIR),
        "--ImageReader.single_camera",   "1",
    ], "جاري تحليل الصور...")
    if not ok:
        log("فشل feature_extractor", "✗"); return False
    log("تم!", "✓")

    # الخطوة 3: Matching
    step("الخطوة 3 / 5 — مطابقة النقاط بين الصور")
    ok = run_cmd([
        colmap, "sequential_matcher",
        "--database_path", str(DB_PATH),
    ], "جاري المطابقة...")
    if not ok:
        log("فشل sequential_matcher", "✗"); return False
    log("تم!", "✓")

    # الخطوة 4: Sparse Reconstruction
    step("الخطوة 4 / 5 — Sparse 3D Reconstruction")
    ok = run_cmd([
        colmap, "mapper",
        "--database_path", str(DB_PATH),
        "--image_path",    str(FRAMES_DIR),
        "--output_path",   str(SPARSE_DIR),
    ], "جاري بناء الموديل الأولي...")
    if not ok:
        log("فشل mapper", "✗"); return False
    log("تم!", "✓")

    # الخطوة 5: Dense Reconstruction
    step("الخطوة 5 / 5 — Dense Reconstruction (الأبطأ)")

    sparse_model = next(SPARSE_DIR.iterdir(), None)
    if not sparse_model:
        log("مش لاقي sparse model — الصور مش كفاية أو متشابهة أوي", "✗")
        return False

    run_cmd([
        colmap, "image_undistorter",
        "--image_path",     str(FRAMES_DIR),
        "--input_path",     str(sparse_model),
        "--output_path",    str(DENSE_DIR),
        "--output_type",    "COLMAP",
        "--max_image_size", "1000",
    ], "Undistorting images...")

    run_cmd([
        colmap, "patch_match_stereo",
        "--workspace_path",                        str(DENSE_DIR),
        "--workspace_format",                      "COLMAP",
        "--PatchMatchStereo.geom_consistency",     "true",
    ], "Patch Match Stereo (بياخد وقت)...")

    run_cmd([
        colmap, "stereo_fusion",
        "--workspace_path",   str(DENSE_DIR),
        "--workspace_format", "COLMAP",
        "--input_type",       "geometric",
        "--output_path",      str(DENSE_DIR / "fused.ply"),
    ], "Stereo Fusion...")

    run_cmd([
        colmap, "poisson_mesher",
        "--input_path",  str(DENSE_DIR / "fused.ply"),
        "--output_path", str(FINAL_MESH),
    ], "Poisson Meshing...")

    if FINAL_MESH.exists():
        log(f"الموديل جاهز! ({FINAL_MESH.stat().st_size/1e6:.1f} MB)", "✓")
        return True
    else:
        log("مش لاقي الملف النهائي — راجع الأخطاء فوق", "⚠")
        return False


# ─── فتح MeshLab ──────────────────────────────────────────
def open_meshlab():
    step("فتح النتيجة في MeshLab")

    mesh_file = None
    for pattern in ["**/*.ply", "**/*.obj"]:
        matches = [f for f in OUTPUT_ROOT.glob(pattern) if f.stat().st_size > 10000]
        if matches:
            mesh_file = max(matches, key=lambda f: f.stat().st_size)
            break

    if not mesh_file:
        log("مش لاقي ملف موديل", "⚠")
        subprocess.Popen(["explorer", str(OUTPUT_ROOT)])
        return

    log(f"الملف: {mesh_file.name}  ({mesh_file.stat().st_size/1e6:.1f} MB)")

    if MESHLAB_EXE.exists():
        log("بفتح MeshLab...", "✓")
        subprocess.Popen([str(MESHLAB_EXE), str(mesh_file)])
    else:
        log(f"MeshLab مش موجود في {MESHLAB_EXE}", "⚠")
        log(f"افتح الملف يدوياً: {mesh_file}")
        subprocess.Popen(["explorer", str(mesh_file.parent)])


# ─── Main ─────────────────────────────────────────────────
def main():
    print()
    print("╔══════════════════════════════════════════════╗")
    print("║   Auto 3D Reconstruction — COLMAP Edition   ║")
    print("╚══════════════════════════════════════════════╝")
    print(f"\n  الفيديو:  {VIDEO_PATH}")
    print(f"  الإخراج:  {OUTPUT_ROOT}")

    t0 = time.time()

    extract_frames()
    success = run_colmap()

    if success or any(OUTPUT_ROOT.glob("**/*.ply")):
        open_meshlab()

    step("انتهى!")
    log(f"إجمالي الوقت: {(time.time()-t0)/60:.1f} دقيقة")
    log(f"فولدر النتائج: {OUTPUT_ROOT}")


if __name__ == "__main__":
    main()