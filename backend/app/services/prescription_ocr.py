"""Real OCR and PDF text extraction service for uploaded prescriptions."""

from difflib import SequenceMatcher
from io import BytesIO
import re
from typing import Any

from PIL import Image, ImageOps
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.medicine import Medicine

try:
    import winocr
except ImportError:
    winocr = None

try:
    import pytesseract
except ImportError:
    pytesseract = None


IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")

STRENGTH_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|ug|g|ml|iu|units/ml)(?:\s*/\s*\d+(?:\.\d+)?\s*(?:mg|ml))?\b",
    re.IGNORECASE,
)

FORM_KEYWORDS = {
    "tablet": "Tablet",
    "tablets": "Tablet",
    "tab": "Tablet",
    "tabs": "Tablet",
    "capsule": "Capsule",
    "capsules": "Capsule",
    "cap": "Capsule",
    "caps": "Capsule",
    "syrup": "Syrup",
    "suspension": "Syrup",
    "susp": "Syrup",
    "inhaler": "Inhaler",
    "evohaler": "Inhaler",
    "injection": "Injection",
    "inj": "Injection",
    "cream": "Cream",
    "ointment": "Ointment",
    "drops": "Drops",
}

FREQUENCY_PATTERNS = [
    re.compile(r"\b(?:1|one|2|two)?\s*(?:tab|tablet|cap|capsule)?s?\s*(?:every|q)\s*\d+\s*(?:hours?|hrs?|h)(?:\s*x\s*\d+\s*days?)?", re.IGNORECASE),
    re.compile(r"\b(?:\d+\s*)?(?:OD|BD|BID|TDS|TID|QID|QDS|HS|PRN|STAT)(?:\s+(?:PRN|PC|AC))?(?:\s*x\s*\d+\s*(?:days?|d|weeks?|wks?))?\b", re.IGNORECASE),
    re.compile(r"\b(?:once|twice|thrice)\s+daily(?:\s*x\s*\d+\s*days?)?\b", re.IGNORECASE),
    re.compile(r"\b\d+\s*[-x]\s*\d+\s*[-x]\s*\d+(?:\s*x\s*\d+\s*days?)?\b", re.IGNORECASE),
    re.compile(r"\b(?:before|after)\s+(?:breakfast|meals?|food|sleep)\b", re.IGNORECASE),
]

# Common prescription medicines outside the initial 24-item seed catalogue
COMMON_EXTRA_MEDICINES = [
    {"name": "Amoxicillin", "default_strength": "500mg", "default_form": "Capsule", "aliases": ["amoxicillin", "amoxil"]},
    {"name": "Paracetamol", "default_strength": "500mg", "default_form": "Tablet", "aliases": ["paracetamol", "acetaminophen", "panadol"]},
    {"name": "Omeprazole", "default_strength": "20mg", "default_form": "Capsule", "aliases": ["omeprazole", "losec"]},
    {"name": "Aspirin", "default_strength": "75mg", "default_form": "Tablet", "aliases": ["aspirin", "ecosprin"]},
    {"name": "Vitamin B12", "default_strength": "1000mcg", "default_form": "Tablet", "aliases": ["vitamin b12", "b12", "methylcobalamin", "cyanocobalamin"]},
    {"name": "Diclofenac Sodium", "default_strength": "50mg", "default_form": "Tablet", "aliases": ["diclofenac", "voltaren"]},
    {"name": "Prednisolone", "default_strength": "5mg", "default_form": "Tablet", "aliases": ["prednisolone"]},
    {"name": "Cefuroxime", "default_strength": "500mg", "default_form": "Tablet", "aliases": ["cefuroxime", "zinacef", "zinnat"]},
    {"name": "Salbutamol", "default_strength": "4mg", "default_form": "Tablet", "aliases": ["salbutamol"]},
    {"name": "Chlorpheniramine", "default_strength": "4mg", "default_form": "Tablet", "aliases": ["chlorpheniramine", "piriton"]},
    {"name": "Ranitidine", "default_strength": "150mg", "default_form": "Tablet", "aliases": ["ranitidine"]},
]


def _preprocess_image(img: Image.Image) -> Image.Image:
    """Normalize orientation and upscale small images to improve OCR accuracy."""
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGB")
    max_dim = max(img.width, img.height)
    if max_dim < 900 and max_dim > 0:
        scale = 900 / max_dim
        new_size = (max(1, int(img.width * scale)), max(1, int(img.height * scale)))
        img = img.resize(new_size, Image.Resampling.LANCZOS)
    return img


async def _ocr_pil_image(img: Image.Image) -> tuple[str, str]:
    """Run available OCR engine (Windows Media OCR or Tesseract) on a PIL image."""
    prepared = _preprocess_image(img)

    if winocr is not None:
        try:
            result = await winocr.recognize_pil(prepared, "en")
            lines = [line.text.strip() for line in getattr(result, "lines", []) if getattr(line, "text", "").strip()]
            text = "\n".join(lines) if lines else (getattr(result, "text", "") or "").strip()
            return text, "windows-ocr"
        except Exception:
            pass

    if pytesseract is not None:
        try:
            text = pytesseract.image_to_string(prepared).strip()
            return text, "tesseract-ocr"
        except Exception:
            pass

    return "", "none"


async def _ocr_image_bytes(contents: bytes) -> tuple[str, str]:
    """Decode image bytes with Pillow and extract text via OCR."""
    try:
        with Image.open(BytesIO(contents)) as img:
            return await _ocr_pil_image(img)
    except Exception as exc:
        raise ValueError("Unable to decode image file. Ensure it is a valid PNG, JPG, or WEBP image.") from exc


async def _extract_pdf_text(contents: bytes) -> tuple[str, str]:
    """Extract embedded text from PDF pages, falling back to OCR on embedded page images."""
    try:
        reader = PdfReader(BytesIO(contents))
    except Exception as exc:
        raise ValueError("Unable to read PDF document. The file may be corrupted or encrypted.") from exc

    page_texts: list[str] = []
    for page in reader.pages:
        txt = (page.extract_text() or "").strip()
        if txt:
            page_texts.append(txt)

    combined = "\n".join(page_texts).strip()
    if combined:
        return combined, "pdf-text"

    # Scanned/image-only PDF: extract embedded images and run OCR
    ocr_texts: list[str] = []
    engine_used = "pdf-ocr"
    for page in reader.pages:
        for img_file in getattr(page, "images", []):
            try:
                txt, engine = await _ocr_image_bytes(img_file.data)
                if txt:
                    ocr_texts.append(txt)
                    engine_used = f"pdf+{engine}"
            except Exception:
                continue

    return "\n".join(ocr_texts).strip(), engine_used


async def extract_prescription_text(contents: bytes, filename: str, content_type: str) -> tuple[str, str]:
    """Extract raw text from an uploaded image, PDF, or plain-text prescription."""
    lower_name = (filename or "").lower()
    lower_type = (content_type or "").lower()

    if contents.lstrip().startswith(b"%PDF") or lower_type == "application/pdf" or lower_name.endswith(".pdf"):
        if contents.lstrip().startswith(b"%PDF"):
            return await _extract_pdf_text(contents)
        # Allow plain-text slips saved with a .pdf filename (e.g. demo test slips)
        try:
            decoded = contents.decode("utf-8").strip()
            if decoded:
                return decoded, "text"
        except UnicodeDecodeError:
            pass
        return await _extract_pdf_text(contents)

    if lower_type.startswith("image/") or lower_name.endswith(IMAGE_EXTENSIONS):
        return await _ocr_image_bytes(contents)

    if lower_type.startswith("text/") or lower_name.endswith(".txt"):
        return contents.decode("utf-8", errors="ignore").strip(), "text"

    # Fallback: try decoding as image first, then plain text
    try:
        return await _ocr_image_bytes(contents)
    except ValueError:
        decoded = contents.decode("utf-8", errors="ignore").strip()
        if decoded:
            return decoded, "text"
        raise ValueError("Unsupported file format. Please upload PNG, JPG, WEBP, or PDF.")


def _extract_strength(text: str, default: str = "") -> str:
    match = STRENGTH_RE.search(text)
    if match:
        return re.sub(r"\s+", "", match.group(0))
    return default


def _extract_form(text: str, default: str = "Tablet") -> str:
    tokens = re.findall(r"[a-zA-Z]+", text.lower())
    for tok in tokens:
        if tok in FORM_KEYWORDS:
            return FORM_KEYWORDS[tok]
    return default


def _extract_frequency(text: str) -> str:
    for pattern in FREQUENCY_PATTERNS:
        match = pattern.search(text)
        if match:
            return match.group(0).strip()
    return "As directed by physician"


def _build_catalog_entries(db_medicines: list[Medicine]) -> list[dict[str, Any]]:
    """Build normalized alias dictionaries for DB medicines and common fallback drugs."""
    entries: list[dict[str, Any]] = []
    seen_aliases: set[str] = set()

    for med in db_medicines:
        generic_root = re.split(r"[\s&/+]+", med.generic_name.strip())[0]
        aliases = {
            med.brand_name.strip().lower(),
            med.generic_name.strip().lower(),
            generic_root.lower(),
        }
        # Also include multi-word brand prefixes (e.g. "Panadol", "Ventolin")
        brand_first = med.brand_name.strip().split()[0].lower()
        if len(brand_first) >= 4:
            aliases.add(brand_first)

        aliases = {a for a in aliases if len(a) >= 4}
        seen_aliases.update(aliases)
        entries.append(
            {
                "medicine_id": med.id,
                "display_name": med.brand_name if med.brand_name.lower() != med.generic_name.lower() else med.generic_name,
                "brand_name": med.brand_name,
                "generic_name": med.generic_name,
                "default_strength": med.strength or "",
                "default_form": med.dosage_form or "Tablet",
                "aliases": sorted(aliases, key=len, reverse=True),
            }
        )

    for extra in COMMON_EXTRA_MEDICINES:
        aliases = [a for a in extra["aliases"] if a not in seen_aliases]
        if not aliases:
            continue
        entries.append(
            {
                "medicine_id": None,
                "display_name": extra["name"],
                "brand_name": extra["name"],
                "generic_name": extra["name"],
                "default_strength": extra["default_strength"],
                "default_form": extra["default_form"],
                "aliases": aliases,
            }
        )

    return entries


def _match_line_against_catalog(line: str, catalog: list[dict[str, Any]]) -> tuple[dict[str, Any], int] | None:
    """Match a line of OCR text to a medicine entry using exact, substring, and fuzzy matching."""
    lower_line = line.lower()
    words = [w for w in re.findall(r"[a-zA-Z0-9]{4,}", lower_line)]

    best_entry: dict[str, Any] | None = None
    best_score = 0

    for entry in catalog:
        for alias in entry["aliases"]:
            # Whole-word or phrase substring match
            if re.search(rf"\b{re.escape(alias)}\b", lower_line):
                is_exact_primary = alias in (
                    entry["brand_name"].lower(),
                    entry["generic_name"].lower(),
                )
                score = 98 if is_exact_primary else (95 if len(alias) >= 6 else 91)
                if score > best_score:
                    best_score = score
                    best_entry = entry
                continue

            # Fuzzy match individual words against single-word aliases
            if " " not in alias:
                for word in words:
                    ratio = SequenceMatcher(None, word, alias).ratio()
                    if ratio >= 0.80:
                        score = int(round(ratio * 95))
                        if score > best_score:
                            best_score = score
                            best_entry = entry

    if best_entry and best_score >= 76:
        return best_entry, best_score
    return None


async def parse_prescribed_medicines(raw_text: str, db: AsyncSession) -> list[dict[str, Any]]:
    """Match extracted OCR/PDF text against the MedFind medicine catalogue."""
    if not raw_text.strip():
        return []

    res = await db.execute(select(Medicine).order_by(Medicine.id))
    db_medicines = list(res.scalars().all())
    catalog = _build_catalog_entries(db_medicines)

    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    matched_by_key: dict[str, dict[str, Any]] = {}

    for idx, line in enumerate(lines):
        match = _match_line_against_catalog(line, catalog)
        if not match:
            continue

        entry, confidence = match
        # Include immediate next line as context for strength/form/frequency (e.g., label wraps)
        next_line = lines[idx + 1] if idx + 1 < len(lines) else ""
        next_has_other_med = bool(next_line and _match_line_against_catalog(next_line, catalog))
        context = line if next_has_other_med else f"{line} {next_line}".strip()

        strength = _extract_strength(context, entry["default_strength"])
        form = _extract_form(context, entry["default_form"])
        frequency = _extract_frequency(context)

        dedupe_key = f"id:{entry['medicine_id']}" if entry["medicine_id"] is not None else f"name:{entry['display_name'].lower()}"
        candidate = {
            "id": str(len(matched_by_key) + 1),
            "name": entry["display_name"],
            "strength": strength,
            "form": form,
            "frequency": frequency,
            "confidence": confidence,
            "matched_medicine_id": entry["medicine_id"],
            "matched_brand_name": entry["brand_name"],
        }

        existing = matched_by_key.get(dedupe_key)
        if existing is None or candidate["confidence"] > existing["confidence"]:
            if existing is not None:
                candidate["id"] = existing["id"]
            matched_by_key[dedupe_key] = candidate

    return list(matched_by_key.values())
