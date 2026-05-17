"""
classifier.py
- Classifies complaint text using HuggingFace zero-shot inference API
- Cross-verifies citizen-selected category against AI-detected category
- Detects severity from keywords
- Flags mismatches for officer review
"""
import requests
import logging
from app.config import get_settings

settings = get_settings()
logger = logging.getLogger(__name__)

HF_API_URL = "https://api-inference.huggingface.co/models/facebook/bart-large-mnli"

CATEGORIES = [
    "roads and potholes",
    "water supply problem",
    "sanitation and garbage collection",
    "electricity and street lighting",
    "public safety and encroachment",
    "drainage and flooding",
    "parks and gardens",
    "illegal construction",
    "public health and mosquito control",
    "city transport and bus",
]

CATEGORY_KEY_MAP = {
    "roads and potholes":                  "roads",
    "water supply problem":                "water",
    "sanitation and garbage collection":   "sanitation",
    "electricity and street lighting":     "electricity",
    "public safety and encroachment":      "safety",
    "drainage and flooding":               "drainage",
    "parks and gardens":                   "parks",
    "illegal construction":                "building",
    "public health and mosquito control":  "health",
    "city transport and bus":              "transport",
}

SEVERITY_KEYWORDS = {
    "critical": ["live wire", "exposed wire", "collapsed", "burst main", "sewage overflow",
                 "open manhole", "accident", "fatality", "fire", "gas leak", "flood",
                 "electrocution", "dangerous", "emergency", "urgent", "immediate"],
    "high":     ["no water", "pothole", "blocked drain", "power cut", "major leakage",
                 "broken pipe", "stray dog attack", "waterlogging", "road cave", "no supply"],
    "medium":   ["garbage", "overflowing bin", "broken light", "uneven road", "dirty water",
                 "mosquito", "smell", "noise", "irregular", "delay", "complaint"],
    "low":      ["crack", "paint", "minor", "overgrown", "slow", "footpath", "bench",
                 "park", "sign", "dustbin", "suggestion"],
}

# Keywords that strongly indicate each category
CATEGORY_KEYWORDS = {
    "roads":       ["road", "pothole", "footpath", "pavement", "tar", "divider", "speed breaker", "carriageway"],
    "water":       ["water", "pipe", "supply", "tap", "bore", "leakage", "valve", "tanker", "pressure"],
    "sanitation":  ["garbage", "waste", "bin", "litter", "trash", "cleaning", "sweeping", "dump", "solid waste"],
    "electricity": ["light", "wire", "electric", "power", "bulb", "street light", "transformer", "shock", "voltage"],
    "safety":      ["encroach", "hawker", "accident", "theft", "police", "unsafe", "danger", "vendor", "obstruct"],
    "drainage":    ["drain", "sewer", "flood", "waterlog", "manhole", "stormwater", "overflow", "nullah"],
    "parks":       ["park", "garden", "tree", "plant", "bench", "playground", "grass", "maintenance"],
    "building":    ["construction", "illegal", "building", "structure", "demolish", "unauthorized", "encroach"],
    "health":      ["mosquito", "dengue", "malaria", "fogging", "disease", "health", "rat", "pest", "stagnant"],
    "transport":   ["bus", "brts", "auto", "rickshaw", "transport", "route", "stop", "schedule"],
}


def classify_complaint(title: str, description: str, citizen_category: str = None) -> dict:
    """
    Returns:
        {
          "category":           "roads",          # AI-detected
          "confidence":         0.87,
          "severity":           "high",
          "category_mismatch":  True/False,        # True if citizen picked wrong category
          "mismatch_note":      "string or None",
          "flagged_for_review": True/False,
        }
    """
    text = f"{title}. {description}"

    # ── HuggingFace zero-shot ──────────────────────────────────
    try:
        headers = {"Authorization": f"Bearer {settings.HUGGINGFACE_API_KEY}"}
        payload = {"inputs": text, "parameters": {"candidate_labels": CATEGORIES}}
        resp = requests.post(HF_API_URL, headers=headers, json=payload, timeout=20)
        resp.raise_for_status()
        result = resp.json()
        labels = result.get("labels", [])
        scores = result.get("scores", [])
        top_label = labels[0] if labels else CATEGORIES[0]
        top_score = float(scores[0]) if scores else 0.5
        ai_category = CATEGORY_KEY_MAP.get(top_label, "roads")
    except Exception as e:
        logger.warning(f"HuggingFace API failed: {e} — keyword fallback")
        ai_category, top_score = _keyword_classify(text)

    severity = _detect_severity(text)

    # ── Cross-verify citizen-selected category ─────────────────
    mismatch = False
    mismatch_note = None
    flagged = False

    if citizen_category and citizen_category != ai_category:
        # Secondary check — does the text contain ANY keywords for citizen's category?
        citizen_kws = CATEGORY_KEYWORDS.get(citizen_category, [])
        text_lower = text.lower()
        citizen_kw_hits = sum(1 for kw in citizen_kws if kw in text_lower)

        ai_kws = CATEGORY_KEYWORDS.get(ai_category, [])
        ai_kw_hits = sum(1 for kw in ai_kws if kw in text_lower)

        if ai_kw_hits > citizen_kw_hits:
            # AI is more confident — flag mismatch
            mismatch = True
            flagged = True
            mismatch_note = (
                f"Citizen selected '{citizen_category}' but AI detected '{ai_category}' "
                f"({top_score*100:.0f}% confidence). Complaint text has {ai_kw_hits} keywords "
                f"matching '{ai_category}' vs {citizen_kw_hits} for '{citizen_category}'. "
                f"Officer should verify correct department routing."
            )
        else:
            # Citizen keywords still present — probably correct, keep citizen's choice
            ai_category = citizen_category
            mismatch_note = (
                f"Minor category difference detected. Citizen's selection '{citizen_category}' "
                f"retained as complaint text supports it."
            )

    # Flag low-confidence classifications regardless
    if top_score < 0.45 and not flagged:
        flagged = True
        mismatch_note = (
            f"Low classification confidence ({top_score*100:.0f}%). "
            f"Manual review recommended before routing."
        )

    return {
        "category":           ai_category,
        "confidence":         round(top_score, 3),
        "severity":           severity,
        "category_mismatch":  mismatch,
        "mismatch_note":      mismatch_note,
        "flagged_for_review": flagged,
    }


def _keyword_classify(text: str) -> tuple:
    text_lower = text.lower()
    scores = {k: sum(1 for kw in kws if kw in text_lower) for k, kws in CATEGORY_KEYWORDS.items()}
    best = max(scores, key=scores.get)
    return best, 0.6 if scores[best] > 0 else 0.35


def _detect_severity(text: str) -> str:
    text_lower = text.lower()
    for level in ["critical", "high", "medium", "low"]:
        if any(kw in text_lower for kw in SEVERITY_KEYWORDS[level]):
            return level
    return "medium"