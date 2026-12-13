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
    "vehicle underpass": "vup",
    "lvup": "lvup",
    "light vehicular underpass": "lvup",
    "light vehicle underpass": "lvup",
    "svup": "svup",
    "small vehicular underpass": "svup",
    "small vehicle underpass": "svup",
    "pup": "pup",
    "pedestrian underpass": "pup",
    "cattle/ pedestrian underpass": "pup",
    "rob": "rob",
    "road over bridge": "rob",
    "rub": "rub",
    "road under bridge": "rub",
    "flyover": "flyover",
    "fob": "fob",
    "foot over bridge": "fob",
    "canal syphon": "canal_syphon",
    "carriageway": "carriageway",
    "main carriageway": "carriageway",
}

_GENERIC_ROAD_TYPES = {"carriageway"}

STRUCTURE_DISPLAY: dict[str, str] = {
    "minor_bridge": "Minor Bridge",
    "major_bridge": "Major Bridge",
    "box_culvert": "Box Culvert",
    "pipe_culvert": "Pipe Culvert",
    "culvert": "Culvert",
    "vup": "VUP",
    "lvup": "LVUP",
    "svup": "SVUP",
    "pup": "PUP",
    "rob": "ROB",
    "rub": "RUB",
    "flyover": "Flyover",
    "fob": "FOB",
    "canal_syphon": "Canal Syphon",
    "carriageway": "Carriageway",
}

CHAINAGE_PLUS_RE = re.compile(r"(?:ch\.?|km\.?|chainage)?\s*(\d{1,4})\s*\+\s*(\d{1,3}(?:\.\d+)?)", re.IGNORECASE)
CHAINAGE_KM_DEC_RE = re.compile(r"(?:km\.?|chainage)\s*(\d{1,4}\.\d{1,4})\b", re.IGNORECASE)
CHAINAGE_METERS_RE = re.compile(r"(?:ch\.?|chainage)\s*(\d{3,7}(?:\.\d+)?)\s*m\b", re.IGNORECASE)

LENGTH_RE = re.compile(
    r"(?:(\d+)\s*[xX×]\s*)?(\d+(?:\.\d+)?)\s*(mm|cm|m|mtr|mtrs|meter|meters|metre|metres|km)\b",
    re.IGNORECASE,
)

_WIDTH_KINDS = (
    ("footpath", r"foot\s*path|sidewalk|pedestrian\s+walkway"),
    ("shoulder", r"shoulder"),
    ("median", r"median"),
    ("service road", r"service\s+road"),
    ("carriageway", r"carriageway|mcw|cw"),
    ("roadway", r"roadway"),
    ("deck", r"deck"),
    ("slab", r"slab"),
    ("overall", r"overall"),
)
_WIDTH_SIDES = (("left", r"left|lhs"), ("right", r"right|rhs"))


def width_scope(label: str, width_raw: str | None = None) -> tuple[str, str, str, bool] | None:
    """Identify comparable width measurements from the original source label."""
    kinds = [kind for kind, pattern in _WIDTH_KINDS if re.search(rf"\b(?:{pattern})\b", label, re.I)]
    # "Overall deck width" is a deck measurement. "Overall" is also used alone.
    if "overall" in kinds and len(kinds) > 1:
        kinds.remove("overall")
    sides = [side for side, pattern in _WIDTH_SIDES if re.search(rf"\b(?:{pattern})\b", label, re.I)]
    stages = re.findall(r"\b(?:existing|proposed)\b", label.lower())
    if len(kinds) != 1 or len(sides) > 1 or len(set(stages)) > 1:
        return None
    multiplier = re.match(r"\s*(\d+)\s*[xX×]", width_raw or "")
    combined = bool(re.search(r"\b(?:total|combined|overall)\b", label, re.I)) or (
        multiplier is not None and int(multiplier[1]) > 1
    )
    return kinds[0], next(iter(sides), ""), next(iter(stages), ""), combined


WIDTH_INLINE_RE = re.compile(
    r"\b(?P<label>(?:(?:existing|proposed|total|combined|overall|clear|left|right|lhs|rhs|"
    r"carriageway|roadway|deck|slab|foot\s*path|sidewalk|pedestrian\s+walkway|shoulder|median|"
    r"main|service\s+road|mcw|cw)\s+)*width)"
    r"(?:\s*\((?:m|cm|mm)\))?\s*[:\-=]?\s*"
    r"(?P<value>(?:\d+\s*[xX×]\s*)?\d+(?:\.\d+)?\s*(?:mm|cm|mtrs?|meters?|metres?|m)\b)",
    re.IGNORECASE,
)


def width_label_from_evidence(snippet: str, width_raw: str | None) -> str:
    """Recover a width label when older extracted records have only source text."""
    if not width_raw:
        return ""
    raw_value = width_raw.strip().casefold()
    labels = set()
    for part in snippet.split("|"):
        header, _, value = part.partition(":")
        if value.strip().casefold() == raw_value and re.search(r"\b(?:width|carriageway|mcw|cw)\b", header, re.I):
            labels.add(header.strip())
    labels.update(
        match["label"]
        for match in WIDTH_INLINE_RE.finditer(snippet)
        if match["value"].strip().casefold() == raw_value
    )
    scopes = {width_scope(label) for label in labels}
    return min(labels, key=len) if len(scopes) == 1 and None not in scopes else ""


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


BARE_LENGTH_PART_RE = re.compile(
    r"^\s*(?:(\d+)\s*[xX×]\s*)?(\d+(?:\.\d+)?)\s*(mm|cm|m|mtr|mtrs|meter|meters|metre|metres|km)?\s*$",
    re.IGNORECASE,
)


def _unit_to_meters(multiplier: float, value: float, unit: str) -> float:
    u = unit.lower()
    if u == "mm":
        meters = value / 1000.0
    elif u == "cm":
        meters = value / 100.0
    elif u == "km":
        meters = value * 1000.0
    else:
        meters = value
    return multiplier * meters


def normalize_length_to_meters(
    raw: Optional[str], default_unit: Optional[str] = None
) -> Optional[float]:
    """Convert dimensions like '7500 mm', '7.5 m', or compound '4x30 + 4x35 + 4x30' into meters."""
    if not raw:
        return None
    text = str(raw).strip()
    if not text or text in {"-", "NA", "N/A", "Nil"}:
        return None

    # Support compound '+'-separated span arrangements such as '4x30 + 4x35 + 4x30'
    if "+" in text:
        parts = [p.strip() for p in text.split("+") if p.strip()]
        if len(parts) >= 2:
            total = 0.0
            for part in parts:
                pm = BARE_LENGTH_PART_RE.match(part)
                if not pm:
                    total = -1.0
                    break
                unit = pm.group(3) or default_unit or "m"
                cnt = float(pm.group(1)) if pm.group(1) else 1.0
                total += _unit_to_meters(cnt, float(pm.group(2)), unit)
            if total > 0:
                return round(total, 4)

    m = LENGTH_RE.search(text)
    if m:
        multiplier = float(m.group(1)) if m.group(1) else 1.0
        return round(_unit_to_meters(multiplier, float(m.group(2)), m.group(3)), 4)

    if default_unit:
        pm = BARE_LENGTH_PART_RE.match(text)
        if pm:
            multiplier = float(pm.group(1)) if pm.group(1) else 1.0
            return round(_unit_to_meters(multiplier, float(pm.group(2)), pm.group(3) or default_unit), 4)

    # Bare numeric value (only if pure number, assume meters with caller awareness)
    bare = re.fullmatch(r"\d+(?:\.\d+)?", text)
    if bare:
        return round(float(bare.group(0)), 4)
    return None


def normalize_structure_type(raw: Optional[str], strict: bool = False) -> Optional[str]:
    if not raw:
        return None
    cleaned = re.sub(r"\s+", " ", raw.strip().lower())
    if cleaned in STRUCTURE_ALIASES:
        return STRUCTURE_ALIASES[cleaned]
    specific = [(a, c) for a, c in STRUCTURE_ALIASES.items() if c not in _GENERIC_ROAD_TYPES]
    generic = [(a, c) for a, c in STRUCTURE_ALIASES.items() if c in _GENERIC_ROAD_TYPES]
    for group in (specific, generic):
        for alias, canonical in sorted(group, key=lambda kv: -len(kv[0])):
            if re.search(rf"\b{re.escape(alias)}(?:es|s)?\b", cleaned):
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
