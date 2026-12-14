import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUBJECTS_DIR = ROOT / "subjects"
DB_PATH = SUBJECTS_DIR / "app.db"
FRONTEND_DIR = ROOT / "frontend"

OCR_LANG = os.getenv("OCR_LANG", "spa+eng")
OCR_DPI = int(os.getenv("OCR_DPI", "300"))
TESSERACT_CMD = os.getenv("TESSERACT_CMD")
POPPLER_PATH = os.getenv("POPPLER_PATH")

HOURS_PER_CONTENT = 1.0
HOURS_PER_ECTS = 25
MAX_ECTS = 60

EXAM_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".txt"}
INDEX_EXTENSIONS = {".txt", ".md"}
INDEX_FILENAME = "indice.txt"
EXAMS_DIRNAME = "examenes"
