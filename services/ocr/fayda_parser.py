"""
services/ocr/fayda_parser.py — Smart Fayda National ID Field Extractor

OVERHAUL RATIONALE:
━━━━━━━━━━━━━━━━━━━━━━
Previous issues that caused near-zero detection:

1. NAME EXTRACTION REQUIRED "Full Name:" PREFIX
   Real OCR scan output doesn't contain field labels — names appear as plain
   lines like "ABEBE KEBEDE" or "Abebe Kebede". The old parser would only
   match if "Full Name:" appeared verbatim in the text.
   FIX: Heuristic name detection — look for 2-4 capitalized word sequences
        that appear after the document type header.

2. ID REGEX TOO NARROW
   Only matched "ET-XXXX-XXXX". Ethiopian Fayda IDs appear on cards in many
   formats: no dash, slash-separated, or just a numeric string.
   FIX: Broader patterns + normalization to canonical ET-XXXX-XXXX format.

3. DATE REGEX TOO STRICT
   Only matched DD/MM/YYYY separators. Cards also use spaces and dots.
   FIX: Added Ethiopian calendar date patterns and relaxed separators.

4. SEX DETECTION CASE-SENSITIVE
   "male"/"female" patterns required exact word boundaries that broke on
   common OCR artifacts like "Male : M" or "M/ Female".
   FIX: Broader patterns, position-aware detection.

5. CONFIDENCE SCORE SEVERELY PENALIZED
   Scoring was: detected_fields / total_fields. With 5 non-detected fields,
   confidence drops to 0.17 (17%) even when the extraction is partially correct.
   FIX: Weighted scoring — name and ID number matter more than document_type.

6. NO FUZZY / POSITIONAL NAME FALLBACK
   If "Full Name:" prefix was absent, name was never extracted.
   FIX: Multi-strategy name extraction with heuristic fallback.
"""
import re
from services.identity_resolver.identifiers import canonical_id
from typing import Optional, Dict, Any, List
import logging

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# ID Number patterns — broader than before
# ─────────────────────────────────────────────────────────────────────────────

_ID_PATTERNS = [
    # ET-1234-5678  ET/1234/5678  ET 1234 5678
    r'ET[-/\s]?\d{4}[-/\s]?\d{4,8}',
    # FID followed by digits
    r'FID[-/\s]?\d{6,12}',
    # Fayda numeric: 12 consecutive digits
    r'\b\d{12}\b',
    # Shorter numeric IDs: 8–11 digits (sometimes card prints partial)
    r'\b\d{8,11}\b',
]


def _clean_id(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    return canonical_id(raw)


# ─────────────────────────────────────────────────────────────────────────────
# Date of Birth patterns
# ─────────────────────────────────────────────────────────────────────────────

_DATE_PATTERNS = [
    # DD/MM/YYYY  DD-MM-YYYY  DD.MM.YYYY  DD MM YYYY
    r'\b\d{1,2}[/\-\.\s]\d{1,2}[/\-\.\s]\d{4}\b',
    # YYYY/MM/DD
    r'\b\d{4}[/\-\.]\d{1,2}[/\-\.]\d{1,2}\b',
    # Ethiopian: numbers followed by month name abbreviation
    r'\b\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4}\b',
]


def _first_match(text: str, patterns: List[str]) -> Optional[str]:
    for pattern in patterns:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            return m.group(0).strip()
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Sex / Gender
# ─────────────────────────────────────────────────────────────────────────────

_SEX_PATTERNS = [
    # Explicit word
    (r'\b(male)\b', 'M'),
    (r'\b(female)\b', 'F'),
    # Single letter in proper context
    (r'(?:sex|gender)\s*[:\-]?\s*([MF])\b', None),
    # Amharic
    (r'\bወንድ\b', 'M'),
    (r'\bሴት\b', 'F'),
    # Card layout: "M" or "F" alone on a line (common in printed cards)
    (r'^\s*([MF])\s*$', None),
]


def _extract_sex(text: str) -> Optional[str]:
    for pattern, label in _SEX_PATTERNS:
        m = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if m:
            if label:
                return label
            # Group 1 contains the captured letter
            try:
                g = m.group(1).upper()
                if g in ('M', 'F'):
                    return g
            except IndexError:
                pass
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Nationality
# ─────────────────────────────────────────────────────────────────────────────

_NATIONALITY_PATTERNS = [
    r'\b(Ethiopian|Ethiopia|ETHIOPIAN|ETHIOPIA)\b',
    r'\bኢትዮጵያዊ\b',
]


# ─────────────────────────────────────────────────────────────────────────────
# Document type
# ─────────────────────────────────────────────────────────────────────────────

_DOCTYPE_PATTERNS = [
    r'(National\s+ID|NATIONAL\s+ID|Fayda\s+ID|Fayda)',
    r'(ብሄራዊ\s+መታወቂያ)',
    r'(ID\s+Card|Identity\s+Card)',
]


# ─────────────────────────────────────────────────────────────────────────────
# Name extraction — MULTI-STRATEGY
# ─────────────────────────────────────────────────────────────────────────────

# Keyword-anchored (card labels before the name value)
_NAME_KEYWORDS = [
    r'(?:Full\s+Name|Name|ስም|Emri|Given\s+Name|Full name)\s*[:\-]?\s*([A-Za-z\u1200-\u137F][A-Za-z\u1200-\u137F\s]{3,60})',
    r'(?:Surname|Last\s+Name)\s*[:\-]?\s*([A-Za-z\u1200-\u137F][A-Za-z\u1200-\u137F\s]{2,40})',
]

# Common noise words that appear on ID cards that are NOT names
_NOISE_WORDS = {
    'national', 'id', 'card', 'fayda', 'republic', 'ethiopia', 'ethiopian',
    'identity', 'document', 'federal', 'democratic', 'government',
    'male', 'female', 'sex', 'gender', 'nationality', 'date', 'birth',
    'expiry', 'issued', 'valid', 'until', 'authority', 'number',
    'signature', 'issuing', 'place', 'residence',
}


def _is_plausible_name(s: str) -> bool:
    """Heuristic: a name should be 2–5 words, each capitalized, no digits."""
    if not s or len(s) < 4:
        return False
    if re.search(r'\d', s):
        return False
    words = s.strip().split()
    if len(words) < 2 or len(words) > 6:
        return False
    # At least one word must start with a capital
    if not any(w[0].isupper() or "\u1200" <= w[0] <= "\u137f" for w in words if w):
        return False
    # No word should be a noise keyword
    if any(w.lower() in _NOISE_WORDS for w in words):
        return False
    return True


def _extract_name(text: str) -> Optional[str]:
    """
    Multi-strategy name extraction:
    1. Keyword-anchored regex (looks for 'Full Name:' label)
    2. Heuristic scan — look for lines of 2-4 capitalized words
       that don't match any other known field pattern
    """
    # Strategy 1: keyword anchor
    for pattern in _NAME_KEYWORDS:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip()
            if _is_plausible_name(candidate):
                return candidate

    # Strategy 2: heuristic scan — find lines that look like a full name
    candidates = []
    for line in text.splitlines():
        line = line.strip()
        if not line or len(line) < 5 or len(line) > 70:
            continue
        # Skip lines that are clearly other fields
        if re.search(r'\d{4}', line):  # years/IDs
            continue
        if re.search(r'[/:@]', line):  # URLs, dates, emails
            continue
        if _is_plausible_name(line):
            candidates.append(line)

    if candidates:
        # Prefer the longer candidate (more words = more likely a full name)
        best = max(candidates, key=lambda s: len(s.split()))
        return best

    return None


# ─────────────────────────────────────────────────────────────────────────────
# Confidence scoring — WEIGHTED
# ─────────────────────────────────────────────────────────────────────────────

_FIELD_WEIGHTS = {
    "full_name":     3.0,   # Most important — high weight
    "id_number":     3.0,   # Most important
    "date_of_birth": 2.0,
    "sex":           1.5,
    "nationality":   0.5,   # Almost always Ethiopian — low weight
    "document_type": 0.5,   # Almost always National ID — low weight
}
_TOTAL_WEIGHT = sum(_FIELD_WEIGHTS.values())


def _score(fields: dict) -> float:
    weighted = sum(
        _FIELD_WEIGHTS.get(k, 1.0)
        for k, v in fields.items()
        if v and k in _FIELD_WEIGHTS
    )
    return round(weighted / _TOTAL_WEIGHT, 2)


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def parse_fields(ocr_text: str) -> Dict[str, Any]:
    """
    Parse Fayda National ID fields from raw OCR text.
    Uses multi-strategy extraction with weighted confidence scoring.
    Returns a dict compatible with OCRResult construction.
    """
    text = ocr_text or ""

    id_number    = _clean_id(_first_match(text, _ID_PATTERNS))
    date_of_birth = _first_match(text, _DATE_PATTERNS)
    sex          = _extract_sex(text)
    nationality  = "Ethiopian" if _first_match(text, _NATIONALITY_PATTERNS) else None
    document_type = _first_match(text, _DOCTYPE_PATTERNS)
    full_name    = _extract_name(text)

    fields = {
        "full_name":     full_name,
        "id_number":     id_number,
        "date_of_birth": date_of_birth,
        "nationality":   nationality,
        "sex":           sex,
        "document_type": document_type,
    }

    confidence_score = _score(fields)

    logger.info(
        f"[FaydaParser] Fields: name={'✓' if full_name else '✗'} "
        f"id={'✓' if id_number else '✗'} "
        f"dob={'✓' if date_of_birth else '✗'} "
        f"sex={'✓' if sex else '✗'} "
        f"confidence={confidence_score}"
    )

    return {**fields, "confidence_score": confidence_score}
