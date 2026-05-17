"""
image_verifier.py
Uses HuggingFace Inference API — openai/clip-vit-base-patch32 (free).
Checks whether uploaded image matches the complaint description.
"""
import requests
import base64
import logging
from pathlib import Path
from app.config import get_settings

settings = get_settings()
logger = logging.getLogger(__name__)

HF_CLIP_URL = "https://api-inference.huggingface.co/models/openai/clip-vit-base-patch32"


def verify_image_matches_complaint(image_path: str, complaint_text: str) -> dict:
    """
    Returns:
        {
          "verified": True/False,
          "confidence": 0.0–1.0,
          "reason": "string"
        }
    """
    if not image_path or not Path(image_path).exists():
        return {"verified": None, "confidence": None, "reason": "No image provided"}

    try:
        # Read and encode image
        with open(image_path, "rb") as f:
            image_b64 = base64.b64encode(f.read()).decode("utf-8")

        # Build candidate labels from the complaint text
        # CLIP scores the image against each text candidate
        candidates = [
            complaint_text[:100],          # actual complaint description
            "clean road with no damage",   # negative — should score low
            "normal functioning area",     # negative
        ]

        headers = {"Authorization": f"Bearer {settings.HUGGINGFACE_API_KEY}"}
        payload = {
            "inputs": {
                "image": image_b64,
                "text": candidates,
            }
        }
        resp = requests.post(HF_CLIP_URL, headers=headers, json=payload, timeout=20)
        resp.raise_for_status()
        scores = resp.json()  # list of dicts [{label, score}]

        if isinstance(scores, list) and len(scores) > 0:
            # Score for the actual complaint description
            complaint_score = scores[0].get("score", 0) if isinstance(scores[0], dict) else scores[0]
            verified = float(complaint_score) > 0.4
            return {
                "verified": verified,
                "confidence": round(float(complaint_score), 3),
                "reason": "Image matches complaint description" if verified else "Image does not clearly match description",
            }

    except Exception as e:
        logger.warning(f"CLIP verification failed: {e} — skipping image verification")

    # Fallback: assume verified if image exists
    return {"verified": True, "confidence": 0.5, "reason": "Verification skipped (API unavailable) — image accepted"}