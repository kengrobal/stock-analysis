import os
import ssl
import urllib3
from pathlib import Path

# Windows SSL certificate workaround
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
ssl._create_default_https_context = ssl._create_unverified_context
os.environ.setdefault("CURL_CA_BUNDLE", "")
os.environ.setdefault("REQUESTS_CA_BUNDLE", "")

BASE_DIR = Path(__file__).parent
FONTS_DIR = BASE_DIR / "fonts"
OUTPUT_DIR = BASE_DIR / "output"

FONTS_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/json,*/*;q=0.9",
    "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
}

REQUEST_TIMEOUT = 20
VERIFY_SSL = False  # Windows SSL cert workaround
MAX_NEWS_PER_SOURCE = 10
MAX_RATINGS_RESULTS = 15

FINMIND_API = "https://api.finmindtrade.com/api/v4/data"

NOTO_FONT_URL = (
    "https://github.com/notofonts/noto-cjk/raw/main/"
    "Sans/SubsetOTF/TC/NotoSansCJKtc-Regular.otf"
)

WINDOWS_FONT_PATHS = [
    ("C:/Windows/Fonts/msjh.ttc", 0),
    ("C:/Windows/Fonts/msjhbd.ttc", 0),
    ("C:/Windows/Fonts/mingliu.ttc", 0),
    ("C:/Windows/Fonts/kaiu.ttf", None),
]

DISCLAIMER = (
    "【投資免責聲明】本報告所有內容僅供參考，"
    "不構成任何投資建議或買賣依據。"
    "投資人應自行評估投資風險，本報告不對任何投資損失負責。"
    "過去績效不代表未來表現，投資有風險，入市需謹慎。"
)
