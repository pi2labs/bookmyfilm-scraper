import re
from datetime import date, time
from decimal import Decimal
from urllib.parse import urljoin


TIME_RE = re.compile(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?!\d)")
PRICE_RE = re.compile(r"(?:ab|from)?\s*([0-9]+[,.][0-9]{2})\s*€?", re.I)


def clean_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def parse_time(value: str) -> time | None:
    m = TIME_RE.search(value or "")
    if not m:
        return None
    return time(int(m.group(1)), int(m.group(2)))


def parse_price(value: str) -> Decimal | None:
    m = PRICE_RE.search(value or "")
    if not m:
        return None
    return Decimal(m.group(1).replace(",", "."))


def absolute_url(base: str, href: str | None) -> str:
    return urljoin(base, href or "")


def parse_date_from_iso(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def language_from_marker(marker: str) -> tuple[str, bool]:
    marker = clean_text(marker).upper()
    if "OMU" in marker:
        return "OmU", True
    if "OMEU" in marker:
        return "OmeU", True
    if re.search(r"\bOV\b", marker):
        return "OV", True
    if re.search(r"\bDF\b", marker):
        return "Deutsch", False
    return "Deutsch", False


def normalize_screen(value: str) -> str:
    value = clean_text(value)
    value = re.sub(r"\s+", " ", value)
    return value


def unique_by(items, key):
    seen = set()
    result = []
    for item in items:
        k = key(item)
        if k in seen:
            continue
        seen.add(k)
        result.append(item)
    return result


GERMAN_MONTHS = {
    "januar": 1, "februar": 2, "märz": 3, "april": 4,
    "mai": 5, "juni": 6, "juli": 7, "august": 8,
    "september": 9, "oktober": 10, "november": 11, "dezember": 12,
}

DATE_RE = re.compile(
    r"\b(?:Mo|Di|Mi|Do|Fr|Sa|So)\.?\s+(\d{1,2})\.(\d{1,2})\.?(?:\s*(\d{2,4}))?\b",
    re.I,
)

ISO_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")


def extract_dates(text: str, fallback_year: int) -> list[date]:
    found = []
    for m in ISO_DATE_RE.finditer(text or ""):
        try:
            found.append(date.fromisoformat(m.group(1)))
        except ValueError:
            pass
    for m in DATE_RE.finditer(text or ""):
        day = int(m.group(1))
        month = int(m.group(2))
        year = int(m.group(3)) if m.group(3) else fallback_year
        if year < 100:
            year += 2000
        try:
            found.append(date(year, month, day))
        except ValueError:
            pass
    return sorted(set(found))


def all_dates_between(start: date, end: date) -> list[date]:
    from datetime import timedelta
    out = []
    cur = start
    while cur <= end:
        out.append(cur)
        cur += timedelta(days=1)
    return out


