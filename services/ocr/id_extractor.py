"""
services/ocr/id_extractor.py — Robust Multi-Strategy OCR Engine

OVERHAUL RATIONALE (Why the previous version gave 17% confidence):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 1. SINGLE PREPROCESS STRATEGY: Applied adaptive threshold only.
    On blurry/dark/uneven-lit photos, adaptive threshold destroys text.
    FIX: 5 preprocessing strategies → vote on the best OCR result.

 2. OCR ON PREPROCESSED ONLY: Raw image skipped entirely.
    FIX: Run OCR on raw + all preprocessed variants, merge all results.

 3. NO UPSCALING: Small/compressed images give EasyOCR very little to work with.
    FIX: Upscale images < 800px wide to 1600px before preprocessing.

 4. BILATERAL FILTER BEFORE THRESHOLD: Bilateral filter introduces ringing
    artifacts on compressed JPEGs that confuse thresholding.
    FIX: Gaussian blur (safer for lossy photos) before threshold.

 5. DEDUPLICATION LOST CONTEXT: De-duplicating OCR lines removed near-duplicate
    lines that might contain different parts of the same field.
    FIX: Keep all lines, deduplicate only exact matches.
"""
import base64
import json
import logging
import os
import re
import traceback
from dataclasses import dataclass, field
from typing import Optional, List

import cv2
import numpy as np

from .fayda_parser import parse_fields

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Gemini LLM prompt
# ─────────────────────────────────────────────────────────────────────────────

OCR_PROMPT_TEMPLATE = """You are an expert in identity document recognition, specializing in Ethiopian Fayda National ID cards.

The following text was extracted by OCR from a physical ID card. It may contain:
- Noise, garbled characters, and OCR errors
- Mixed English and Amharic text
- Missing spaces or extra spaces

Your task:
1. Identify key identity fields from the text below
2. Correct OCR errors intelligently (e.g. "0" vs "O", "1" vs "I", "5" vs "S")
3. Return ONLY valid JSON — no markdown fences, no explanation

Fields to extract:
- full_name        (string or null — first + last name from the card)
- id_number        (string or null — Ethiopian format: ET-XXXX-XXXX or numeric)
- date_of_birth    (string or null — format DD/MM/YYYY)
- nationality      (string or null — default "Ethiopian" for Ethiopian cards)
- sex              (string or null — "M" or "F" or "Male" or "Female")
- document_type    (string or null — e.g. "National ID")
- confidence_score (float 0.0–1.0 — your overall confidence in extraction quality)

OCR TEXT:
\"\"\"
{ocr_text}
\"\"\"

Return ONLY a JSON object:
{{
  "full_name": "...",
  "id_number": "...",
  "date_of_birth": "...",
  "nationality": "...",
  "sex": "...",
  "document_type": "...",
  "confidence_score": 0.85
}}"""


# ─────────────────────────────────────────────────────────────────────────────
# Data model
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class OCRResult:
    full_name: Optional[str] = None
    id_number: Optional[str] = None
    date_of_birth: Optional[str] = None
    nationality: Optional[str] = None
    sex: Optional[str] = None
    document_type: Optional[str] = None
    confidence_score: float = 0.0
    raw_ocr_text: str = ""
    extraction_method: str = "regex"


# ─────────────────────────────────────────────────────────────────────────────
# IDExtractor
# ─────────────────────────────────────────────────────────────────────────────

class IDExtractor:
    """
    Multi-strategy OCR engine for Ethiopian Fayda National ID cards.
    Handles blurry, dark, poorly-lit, and compressed images.
    """

    def __init__(self):
        self._reader = None
        from configs.settings import get_settings
        settings = get_settings()
        self._gemini_key = (settings.GEMINI_API_KEY or "").strip() if settings.ALLOW_EXTERNAL_OCR else ""

        self._gemini_model = None
        if self._gemini_key:
            self._init_gemini()

    # ── Init helpers ──────────────────────────────────────────────────────────

    def _init_gemini(self):
        try:
            import google.generativeai as genai
            genai.configure(api_key=self._gemini_key)
            self._gemini_model = genai.GenerativeModel("gemini-1.5-flash")
            logger.info("[IDExtractor] Gemini LLM ready.")
        except Exception as exc:
            logger.warning(f"[IDExtractor] Gemini init failed: {exc}. Using regex fallback.")
            self._gemini_model = None

    def _get_reader(self):
        if self._reader is None:
            try:
                import easyocr
                try:
                    self._reader = easyocr.Reader(["en", "am"], gpu=False, verbose=False)
                    logger.info("[IDExtractor] EasyOCR loaded (en+am).")
                except Exception:
                    self._reader = easyocr.Reader(["en"], gpu=False, verbose=False)
                    logger.info("[IDExtractor] EasyOCR loaded (en only).")
            except ImportError:
                raise RuntimeError("EasyOCR not installed. Run: pip install easyocr")
        return self._reader

    # ── Image preprocessing strategies ───────────────────────────────────────

    @staticmethod
    def _upscale(image: np.ndarray, target_w: int = 1600) -> np.ndarray:
        """Upscale small images so EasyOCR has enough pixels to work with."""
        h, w = image.shape[:2]
        if w < target_w:
            scale = target_w / w
            scale = min(scale, (12_000_000 / (w * h)) ** 0.5)
            new_w, new_h = max(1, int(w * scale)), max(1, int(h * scale))
            image = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
            logger.debug(f"[IDExtractor] Upscaled {w}×{h} → {new_w}×{new_h}")
        return image

    @staticmethod
    def _deskew(image: np.ndarray) -> np.ndarray:
        """Rotate the image to fix minor tilts using the projection-profile method."""
        try:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
            thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
            coords = np.column_stack(np.where(thresh > 0))
            if len(coords) < 10:
                return image
            angle = cv2.minAreaRect(coords)[-1]
            if angle < -45:
                angle = -(90 + angle)
            else:
                angle = -angle
            if abs(angle) < 0.5 or abs(angle) > 20:  # ignore extreme / no-op rotations
                return image
            (h, w) = image.shape[:2]
            M = cv2.getRotationMatrix2D((w // 2, h // 2), angle, 1.0)
            return cv2.warpAffine(image, M, (w, h),
                                  flags=cv2.INTER_CUBIC,
                                  borderMode=cv2.BORDER_REPLICATE)
        except Exception:
            return image

    @classmethod
    def _build_variants(cls, image: np.ndarray) -> List[np.ndarray]:
        """
        Generate 5 preprocessing variants from the raw image.
        Running OCR on all of them and merging gives the highest recall.

        Variant 0: raw colour (baseline — sometimes best for EasyOCR)
        Variant 1: grayscale + CLAHE (good general contrast boost)
        Variant 2: grayscale + Gaussian blur + Otsu threshold (clean binarisation)
        Variant 3: grayscale + sharpening kernel (helps soft/blurry photos)
        Variant 4: grayscale + morphological closing (joins broken characters)
        """
        # Always upscale first
        img = cls._upscale(image)
        img = cls._deskew(img)

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if len(img.shape) == 3 else img

        # CLAHE contrast enhancement
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        clahe_img = clahe.apply(gray)

        # Otsu binarisation (Gaussian smooth first to reduce JPEG noise)
        blur = cv2.GaussianBlur(clahe_img, (3, 3), 0)
        _, otsu = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        # Sharpening kernel — recovers detail lost to blur/compression
        kernel_sharp = np.array([[0, -1, 0],
                                  [-1, 5, -1],
                                  [0, -1, 0]])
        sharpened = cv2.filter2D(clahe_img, -1, kernel_sharp)

        # Morphological closing — reconnects gaps in thin strokes
        kernel_close = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
        closed = cv2.morphologyEx(otsu, cv2.MORPH_CLOSE, kernel_close)

        return [img, clahe_img, otsu, sharpened, closed]

    # ── OCR engine ───────────────────────────────────────────────────────────

    def _ocr_image(self, img: np.ndarray) -> List[str]:
        """Run EasyOCR on a single image variant. Returns list of text strings."""
        reader = self._get_reader()
        try:
            results = reader.readtext(img, detail=1, paragraph=False)
            # Filter very low-confidence detections (< 15%)
            lines = [text for (_, text, conf) in results if conf > 0.15 and text.strip()]
            return lines
        except Exception as exc:
            logger.warning(f"[IDExtractor] EasyOCR variant failed: {exc}")
            return []

    def _run_ocr(self, image: np.ndarray) -> str:
        """
        Run OCR on all preprocessing variants, merge all unique lines.
        This significantly improves recall on blurry / dark images.
        """
        variants = self._build_variants(image)
        all_lines: List[str] = []
        seen_norm: set = set()

        for i, variant in enumerate(variants):
            lines = self._ocr_image(variant)
            for line in lines:
                norm = re.sub(r'\s+', '', line.lower())
                if norm and norm not in seen_norm:
                    seen_norm.add(norm)
                    all_lines.append(line.strip())
            logger.debug(f"[IDExtractor] Variant {i}: {len(lines)} lines extracted.")

        merged = "\n".join(all_lines)
        logger.info(f"[IDExtractor] Total unique OCR lines: {len(all_lines)}")
        return merged

    # ── LLM extraction ───────────────────────────────────────────────────────

    def _extract_with_llm(self, ocr_text: str) -> Optional[dict]:
        if not self._gemini_model or not ocr_text.strip():
            return None
        try:
            prompt = OCR_PROMPT_TEMPLATE.format(ocr_text=ocr_text)
            response = self._gemini_model.generate_content(prompt)
            raw = response.text.strip()
            raw = re.sub(r'^```[a-z]*\n?', '', raw, flags=re.MULTILINE)
            raw = re.sub(r'```$', '', raw.strip())
            data = json.loads(raw)
            if not isinstance(data, dict) or any(
                value is not None and not isinstance(value, str)
                for key, value in data.items() if key != "confidence_score"
            ):
                return None
            if not 0 <= float(data.get("confidence_score", 0)) <= 1:
                return None
            return data
        except Exception as exc:
            logger.warning(f"[IDExtractor] Gemini extraction failed: {exc}. Using regex.")
            return None

    # ── Public API ────────────────────────────────────────────────────────────

    def extract(self, image: np.ndarray) -> OCRResult:
        """Full pipeline: multi-strategy preprocess → OCR → LLM or regex."""
        raw_ocr_text = ""
        try:
            raw_ocr_text = self._run_ocr(image)
        except Exception as exc:
            logger.error(f"[IDExtractor] OCR pipeline failed: {exc}\n{traceback.format_exc()}")
            return OCRResult(raw_ocr_text="", confidence_score=0.0)

        # Try LLM first (if Gemini key is set)
        data = self._extract_with_llm(raw_ocr_text)
        method = "llm" if data else "regex"

        if data is None:
            data = parse_fields(raw_ocr_text)

        def _clean(key: str) -> Optional[str]:
            v = data.get(key)
            if not v:
                return None
            s = str(v).strip()
            if s.lower() in ("null", "none", "n/a", ""):
                return None
            return s

        return OCRResult(
            full_name=_clean("full_name"),
            id_number=_clean("id_number"),
            date_of_birth=_clean("date_of_birth"),
            nationality=_clean("nationality"),
            sex=_clean("sex"),
            document_type=_clean("document_type"),
            confidence_score=float(data.get("confidence_score") or 0.0),
            raw_ocr_text=raw_ocr_text,
            extraction_method=method,
        )

    def extract_from_base64(self, b64_string: str) -> OCRResult:
        """Convenience: decode base64 image then run extract()."""
        try:
            if "," in b64_string:
                b64_string = b64_string.split(",", 1)[1]
            decoded = base64.b64decode(b64_string)
            np_arr = np.frombuffer(decoded, np.uint8)
            image = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError("cv2.imdecode returned None — not a valid image.")
            return self.extract(image)
        except Exception as exc:
            logger.error(f"[IDExtractor] base64 decode failed: {exc}")
            return OCRResult(raw_ocr_text="", confidence_score=0.0)
