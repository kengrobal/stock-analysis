"""
Chinese font setup for ReportLab.
Priority: system fonts → project fonts/ dir → download NotoSansCJK TC.
"""

import logging
import os
from pathlib import Path
from config import VERIFY_SSL, FONTS_DIR, NOTO_FONT_URL, WINDOWS_FONT_PATHS

logger = logging.getLogger(__name__)

_REGISTERED_FONT_NAME: str | None = None


def _try_register(path: str, index: int | None, font_name: str) -> bool:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    try:
        if index is not None:
            font = TTFont(font_name, path, subfontIndex=index)
        else:
            font = TTFont(font_name, path)
        pdfmetrics.registerFont(font)
        logger.info(f"Registered font '{font_name}' from {path}")
        return True
    except Exception as e:
        logger.debug(f"Font registration failed ({path}): {e}")
        return False


def _download_noto() -> Path | None:
    dest = FONTS_DIR / "NotoSansCJKtc-Regular.otf"
    if dest.exists() and dest.stat().st_size > 100_000:
        return dest
    try:
        import requests
        logger.info(f"Downloading NotoSansCJK TC from GitHub (~5MB)...")
        resp = requests.get(NOTO_FONT_URL, timeout=60, stream=True, verify=VERIFY_SSL)
        resp.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in resp.iter_content(65536):
                f.write(chunk)
        logger.info(f"Font downloaded to {dest}")
        return dest
    except Exception as e:
        logger.warning(f"NotoSansCJK download failed: {e}")
        return None


def get_font_name() -> str:
    """
    Ensure a Chinese-capable font is registered with ReportLab.
    Returns the registered font name (use in Paragraph styles, etc.).
    """
    global _REGISTERED_FONT_NAME
    if _REGISTERED_FONT_NAME:
        return _REGISTERED_FONT_NAME

    font_name = "ChineseFont"

    # 1. Try Windows system fonts
    for path, index in WINDOWS_FONT_PATHS:
        if os.path.exists(path):
            if _try_register(path, index, font_name):
                _REGISTERED_FONT_NAME = font_name
                return font_name

    # 2. Try project fonts/ directory
    for ext in ("*.otf", "*.ttf", "*.ttc"):
        for f in FONTS_DIR.glob(ext):
            if _try_register(str(f), 0 if f.suffix == ".ttc" else None, font_name):
                _REGISTERED_FONT_NAME = font_name
                return font_name

    # 3. Download NotoSansCJK TC
    noto_path = _download_noto()
    if noto_path and _try_register(str(noto_path), None, font_name):
        _REGISTERED_FONT_NAME = font_name
        return font_name

    # 4. Absolute fallback: use Helvetica (no CJK but won't crash)
    logger.warning("No Chinese font available — falling back to Helvetica (CJK will be garbled).")
    _REGISTERED_FONT_NAME = "Helvetica"
    return "Helvetica"
