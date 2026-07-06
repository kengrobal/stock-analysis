"""
Shared matplotlib Chinese font setup.
Works on Windows (Microsoft JhengHei) and Linux/Streamlit Cloud (Noto CJK).
"""

import matplotlib
import matplotlib.font_manager as fm

_configured = False


def setup():
    global _configured
    if _configured:
        return

    # Windows fonts
    windows_candidates = [
        "Microsoft JhengHei",
        "Microsoft YaHei",
        "SimHei",
    ]
    # Linux / Streamlit Cloud fonts (fonts-noto-cjk package)
    linux_candidates = [
        "Noto Sans CJK TC",
        "Noto Sans CJK SC",
        "Noto Sans CJK JP",
        "Noto CJK",
        "WenQuanYi Micro Hei",
        "AR PL UMing CN",
    ]

    available = {f.name for f in fm.fontManager.ttflist}

    for font in windows_candidates + linux_candidates:
        if font in available:
            matplotlib.rcParams["font.family"] = font
            matplotlib.rcParams["axes.unicode_minus"] = False
            _configured = True
            return

    # Last resort: scan for any CJK-capable font file on disk
    for f in fm.fontManager.ttflist:
        if any(k in f.name for k in ["CJK", "Noto", "WenQuan", "Ming", "Gothic"]):
            matplotlib.rcParams["font.family"] = f.name
            matplotlib.rcParams["axes.unicode_minus"] = False
            _configured = True
            return

    matplotlib.rcParams["axes.unicode_minus"] = False
    _configured = True
