import re
import shutil
import subprocess
from pathlib import Path

import pytesseract
from pdf2image import convert_from_path, pdfinfo_from_path
from PIL import Image, ImageFilter

from . import config

WINDOWS_TESSERACT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
A4_WIDTH_PTS = 595
OCR_LAYER_FONTS = ("GlyphLessFont",)

Image.MAX_IMAGE_PIXELS = None

if config.TESSERACT_CMD:
    pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_CMD
elif not shutil.which("tesseract") and WINDOWS_TESSERACT.exists():
    pytesseract.pytesseract.tesseract_cmd = str(WINDOWS_TESSERACT)


def extract_text(path: Path, scale: float = 1.0, smooth: bool = False) -> tuple[str, str]:
    ext = path.suffix.lower()
    if ext == ".txt":
        return path.read_text(encoding="utf-8", errors="replace"), "text"
    if ext == ".pdf":
        if has_digital_text(path):
            text = pdf_embedded_text(path)
            if text and len(re.findall(r"\w", text)) > 200:
                return text, "pdf-text"
        pages = convert_from_path(
            str(path), dpi=round(page_dpi(path, config.OCR_DPI) * scale), grayscale=True, poppler_path=config.POPPLER_PATH
        )
        return "\n\n".join(ocr(page, smooth) for page in pages), "ocr"
    with Image.open(path) as image:
        if scale != 1.0:
            image = image.resize((round(image.width * scale), round(image.height * scale)))
        return ocr(image, smooth), "ocr"


def ocr(image: Image.Image, smooth: bool = False) -> str:
    if smooth:
        image = image.convert("L").filter(ImageFilter.GaussianBlur(1))
    return pytesseract.image_to_string(image, lang=config.OCR_LANG)


def page_dpi(path: Path, dpi: int) -> int:
    try:
        info = pdfinfo_from_path(str(path), poppler_path=config.POPPLER_PATH)
        width = float(str(info.get("Page size", "")).split()[0])
    except (Exception, IndexError):
        return dpi
    return max(72, round(dpi * min(1.0, A4_WIDTH_PTS / width)))


def poppler_tool(name: str) -> str | None:
    if config.POPPLER_PATH:
        return str(Path(config.POPPLER_PATH) / name)
    return shutil.which(name)


def run_tool(args: list[str]) -> str | None:
    if not args[0]:
        return None
    try:
        result = subprocess.run(args, capture_output=True, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8", errors="replace")


def has_digital_text(path: Path) -> bool:
    out = run_tool([poppler_tool("pdffonts"), str(path)])
    if out is None:
        return True
    fonts = [line.split()[0] for line in out.splitlines()[2:] if line.strip()]
    return any(not any(marker in font for marker in OCR_LAYER_FONTS) for font in fonts)


def pdf_embedded_text(path: Path) -> str | None:
    out = run_tool([poppler_tool("pdftotext"), "-enc", "UTF-8", str(path), "-"])
    return out.replace("\f", "\n\n") if out else None
