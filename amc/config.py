"""Central settings for the American Money Crisis video pipeline."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = Path(os.environ.get("AMC_WORK", ROOT / "work"))
OUTPUT = ROOT / "output"
TOPICS_CSV = ROOT / "topics.csv"

CHANNEL_NAME = "American Money Crisis"

# Voice: natural US male narrator. Alternatives: en-US-ChristopherNeural,
# en-US-BrianMultilingualNeural, en-US-AvaMultilingualNeural (female).
VOICE = os.environ.get("VOICE", "en-US-AndrewMultilingualNeural")
VOICE_RATE = os.environ.get("VOICE_RATE", "+10%")

# Script length: ~1,350-1,600 words is about 9-11 minutes of narration.
MIN_WORDS = int(os.environ.get("MIN_WORDS", "1400"))
MAX_WORDS = int(os.environ.get("MAX_WORDS", "1750"))

W, H, FPS = 1920, 1080, 30
SECONDS_PER_BEAT = 4.8  # a new visual roughly every 6-7 seconds keeps attention

# Brand colors
NAVY = "#0b1d33"
NAVY_2 = "#12294a"
RED = "#e63946"
GOLD = "#f4b400"
WHITE = "#ffffff"
GREY = "#9fb0c7"

FONTS_DIR = Path.home() / ".fonts"
HEAD_FONT_CANDIDATES = [
    FONTS_DIR / "Anton-Regular.ttf",
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]
BODY_FONT_CANDIDATES = [
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]


def first_existing(paths):
    for p in paths:
        if Path(p).exists():
            return str(p)
    raise FileNotFoundError(f"No font found in {paths}")


def env(name, required=True):
    val = os.environ.get(name, "").strip()
    if required and not val:
        raise SystemExit(f"Missing secret/env: {name}")
    return val


# FRED series the script writer is allowed to chart (prevents invented IDs).
FRED_SERIES = {
    "CPIAUCSL": ("Inflation rate (CPI, year over year)", "yoy"),
    "CUSR0000SEHA": ("Rent inflation (year over year)", "yoy"),
    "CUSR0000SETA02": ("Used car prices (year over year)", "yoy"),
    "CPIUFDSL": ("Food price inflation (year over year)", "yoy"),
    "FEDFUNDS": ("Federal funds rate (%)", "level"),
    "MORTGAGE30US": ("30-year mortgage rate (%)", "level"),
    "TERMCBCCALLNS": ("Average credit card interest rate (%)", "level"),
    "TERMCBAUTO48NS": ("48-month new car loan rate (%)", "level"),
    "DRCCLACBS": ("Credit card delinquency rate (%)", "level"),
    "REVOLSL": ("US revolving (credit card) debt, $ billions", "level"),
    "MSPUS": ("Median US home sale price ($)", "level"),
    "UNRATE": ("Unemployment rate (%)", "level"),
    "PSAVERT": ("Personal saving rate (%)", "level"),
    "MEHOINUSA672N": ("Real median household income ($)", "level"),
    "GASREGW": ("Average gas price ($ per gallon)", "level"),
    "CES0500000003": ("Average hourly earnings ($)", "level"),
    "TDSP": ("Household debt payments, % of income", "level"),
}
