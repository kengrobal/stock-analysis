"""
Shared matplotlib Chinese font setup.
Works on Windows (Microsoft JhengHei) and Linux/Streamlit Cloud (downloads NotoSansCJK).
"""

import logging
import matplotlib
import matplotlib.font_manager as fm
from pathlib import Path

logger = logging.getLogger(__name__)
_configured = False

# 字型下載 URL（Google Fonts CDN，穩定）
_FONT_URL = "https://github.com/googlefonts/noto-cjk/raw/main/Sans/SubsetOTF/TC/NotoSansCJKtc-Regular.otf"
_FONT_PATH = Path(__file__).parent.parent / "fonts" / "NotoSansCJKtc-Regular.otf"


def _download_font() -> Path | None:
    if _FONT_PATH.exists() and _FONT_PATH.stat().st_size > 100_000:
        return _FONT_PATH
    try:
        import requests
        _FONT_PATH.parent.mkdir(exist_ok=True)
        logger.info("Downloading NotoSansCJK for matplotlib...")
        resp = requests.get(_FONT_URL, timeout=60, stream=True, verify=False)
        resp.raise_for_status()
        with open(_FONT_PATH, "wb") as f:
            for chunk in resp.iter_content(65536):
                f.write(chunk)
        return _FONT_PATH
    except Exception as e:
        logger.warning(f"Font download failed: {e}")
        return None


def setup():
    global _configured
    if _configured:
        return

    matplotlib.rcParams["axes.unicode_minus"] = False

    # 1. Windows 系統字型
    available = {f.name for f in fm.fontManager.ttflist}
    for font in ["Microsoft JhengHei", "Microsoft YaHei", "SimHei"]:
        if font in available:
            matplotlib.rcParams["font.family"] = font
            _configured = True
            return

    # 2. Linux 系統已安裝的 CJK 字型
    for font in ["Noto Sans CJK TC", "Noto Sans CJK SC", "Noto Sans CJK JP",
                 "WenQuanYi Micro Hei", "AR PL UMing CN"]:
        if font in available:
            matplotlib.rcParams["font.family"] = font
            _configured = True
            return

    # 3. 掃描已知 CJK 字型檔案
    for f in fm.fontManager.ttflist:
        if any(k in f.name for k in ["CJK", "Noto", "WenQuan"]):
            matplotlib.rcParams["font.family"] = f.name
            _configured = True
            return

    # 4. 載入專案內建字型檔（msjh.ttc 或 NotoSansCJK）
    fonts_dir = Path(__file__).parent.parent / "fonts"
    for fname in ["msjh.ttc", "NotoSansCJKtc-Regular.otf"]:
        fpath = fonts_dir / fname
        if fpath.exists():
            try:
                fm.fontManager.addfont(str(fpath))
                prop = fm.FontProperties(fname=str(fpath))
                matplotlib.rcParams["font.family"] = prop.get_name()
                _configured = True
                return
            except Exception as e:
                logger.warning(f"Font load failed ({fname}): {e}")

    # 5. 下載 NotoSansCJK
    font_path = _download_font()
    if font_path and font_path.exists():
        try:
            fm.fontManager.addfont(str(font_path))
            prop = fm.FontProperties(fname=str(font_path))
            matplotlib.rcParams["font.family"] = prop.get_name()
            _configured = True
            return
        except Exception as e:
            logger.warning(f"Font load failed: {e}")

    _configured = True
