from __future__ import annotations

import re
from typing import Optional

STRUCTURE_ALIASES: dict[str, str] = {
    "minor bridge": "minor_bridge",
    "mnb": "minor_bridge",
    "major bridge": "major_bridge",
    "mjb": "major_bridge",
    "box culvert": "box_culvert",
    "rcc box culvert": "box_culvert",
    "pipe culvert": "pipe_culvert",
    "hpc": "pipe_culvert",
    "hume pipe culvert": "pipe_culvert",
    "culvert": "culvert",
    "vup": "vup",
    "vehicular underpass": "vup",
    "lvup": "lvup",
    "light vehicular underpass": "lvup",
    "pup": "pup",
    "pedestrian underpass": "pup",
    "rob": "rob",
    "road over bridge": "rob",
    "rub": "rub",
    "road under bridge": "rub",
    "flyover": "flyover",
    "carriageway": "carriageway",
    "main carriageway": "carriageway",
}

STRUCTURE_DISPLAY: dict[str, str] = {
    "minor_bridge": "Minor Bridge",
    "major_bridge": "Major Bridge",
    "box_culvert": "Box Culvert",
    "pipe_culvert": "Pipe Culvert",
    "culvert": "Culvert",
    "vup": "VUP",
    "lvup": "LVUP",
    "pup": "PUP",
    "rob": "ROB",
    "rub": "RUB",
    "flyover": "Flyover",
    "carriageway": "Carriageway",
}

CHAINAGE_PLUS_RE = re.compile(r"(?:ch\.?|km\.?|chainage)?\s*(\d{1,4})\s*\+\s*(\d{1,3}(?:\.\d+)?)", re.IGNORECASE)
CHAINAGE_KM_DEC_RE = re.compile(r"(?:km\.?|chainage)\s*(\d{1,4}\.\d{1,4})\b", re.IGNORECASE)
CHAINAGE_METERS_RE = re.compile(r"(?:ch\.?|chainage)\s*(\d{3,7}(?:\.\d+)?)\s*m\b", re.IGNORECASE)

LENGTH_RE = re.compile(
    r"(?:(\d+)\s*[xX×]\s*)?(\d+(?:\.\d+)?)\s*(mm|cm|m|mtr|mtrs|meter|meters|metre|metres|km)\b",
    re.IGNORECASE,
)


def normalize_chainage(raw: Optional[str]) -> tuple[Optional[float], Optional[str]]:
    """Convert chainage strings like '12+450', 'Km 12.450', or '12450 m' to (meters, '12+450')."""
    if not raw:
        return None, None
    text = raw.strip()

    m = CHAINAGE_PLUS_RE.search(text)
    if m:
        km = int(m.group(1))
        meters = float(m.group(2))
        total_m = round(km * 1000.0 + meters, 3)
        return total_m, format_chainage(total_m)

    m = CHAINAGE_KM_DEC_RE.search(text)
    if m:
        km_val = float(m.group(1))
        total_m = round(km_val * 1000.0, 3)
        return total_m, format_chainage(total_m)

    m = CHAINAGE_METERS_RE.search(text)
    if m:
        total_m = round(float(m.group(1)), 3)
        return total_m, format_chainage(total_m)

    return None, None


def format_chainage(meters: Optional[float]) -> Optional[str]:
    if meters is None:
        return None
    km = int(meters // 1000)
    rem = meters - km * 1000
    if abs(rem - round(rem)) < 1e-6:
        return f"{km}+{int(round(rem)):03d}"
    return f"{km}+{rem:06.2f}".rstrip("0").rstrip(".")


def normalize_length_to_meters(raw: Optional[str]) -> Optional[float]:
    """Convert dimension strings like '7500 mm', '7.5 m', or '2 x 10 m' into meters."""
    if not raw:
        return None
    text = str(raw).strip()
    m = LENGTH_RE.search(text)
    if not m:
        # Bare numeric value (only if pure number, assume meters with caller awareness)
        bare = re.fullmatch(r"\d+(?:\.\d+)?", text)
        if bare:
            return round(float(bare.group(0)), 4)
        return None

    multiplier = int(m.group(1)) if m.group(1) else 1
    value = float(m.group(2))
    unit = m.group(3).lower()

    if unit == "mm":
        meters = value / 1000.0
    elif unit == "cm":
        meters = value / 100.0
    elif unit == "km":
        meters = value * 1000.0
    else:
        meters = value

    return round(multiplier * meters, 4)


def normalize_structure_type(raw: Optional[str], strict: bool = False) -> Optional[str]:
    if not raw:
        return None
    cleaned = re.sub(r"\s+", " ", raw.strip().lower())
    if cleaned in STRUCTURE_ALIASES:
        return STRUCTURE_ALIASES[cleaned]
    for alias, canonical in sorted(STRUCTURE_ALIASES.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(alias)}\b", cleaned):
            return canonical
    if strict:
        return None
    return re.sub(r"[^a-z0-9]+", "_", cleaned).strip("_") or None


def normalize_structure_id(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    cleaned = re.sub(r"\s+", "", raw.strip().upper())
    return cleaned or None


def display_structure_type(canonical: Optional[str]) -> str:
    if not canonical:
        return "Unknown Structure"
    return STRUCTURE_DISPLAY.get(canonical, canonical.replace("_", " ").title())
