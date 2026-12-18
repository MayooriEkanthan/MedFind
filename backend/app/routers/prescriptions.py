"""Prescription upload and OCR parsing router."""

from typing import List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.services.prescription_ocr import extract_prescription_text, parse_prescribed_medicines

router = APIRouter(prefix="/prescriptions", tags=["Prescriptions"])


class ExtractedMedicineItem(BaseModel):
    id: str
    name: str
    strength: str
    form: str
    frequency: str
    confidence: int
    matched_medicine_id: Optional[int] = None
    matched_brand_name: Optional[str] = None


class PrescriptionUploadResponse(BaseModel):
    status: str
    filename: str
    file_size_kb: float
    content_type: str
    ocr_engine: str
    raw_text: str
    extracted_medicines: List[ExtractedMedicineItem]
    message: str


SAMPLE_PRESCRIPTION_TEXT = (
    "Dr. Nihal Perera (SLMC 18422) - Colombo General Clinic\n"
    "Rx:\n"
    "1. Amoxil (Amoxicillin) 500mg Capsule - 1 cap every 8 hours x 5 days\n"
    "2. Panadol Extra (Paracetamol) 500mg Tablet - 1 tab TDS PRN for fever\n"
    "3. Losec (Omeprazole) 20mg Capsule - 1 daily before breakfast\n"
)


@router.post("/upload", response_model=PrescriptionUploadResponse)
async def upload_prescription(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """Upload prescription image or PDF, run OCR/text extraction, and match against DB medicines."""
    contents = await file.read()
    file_size = len(contents)

    if file_size > 10 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File size exceeds maximum limit of 10MB.",
        )

    if file_size == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    filename = file.filename or "uploaded_prescription"
    content_type = file.content_type or "application/octet-stream"

    try:
        raw_text, ocr_engine = await extract_prescription_text(contents, filename, content_type)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    parsed_items = await parse_prescribed_medicines(raw_text, db)
    extracted = [ExtractedMedicineItem(**item) for item in parsed_items]

    if extracted:
        message = f"Extracted {len(extracted)} medicine(s) using {ocr_engine} and matched against the MedFind registry."
    elif raw_text.strip():
        message = f"OCR read text via {ocr_engine}, but no known medicines matched automatically. Please review or add items manually."
    else:
        message = "No readable text could be detected in this file. Try a clearer, well-lit photo or add medicines manually."

    return PrescriptionUploadResponse(
        status="success",
        filename=filename,
        file_size_kb=round(file_size / 1024, 1),
        content_type=content_type,
        ocr_engine=ocr_engine,
        raw_text=raw_text,
        extracted_medicines=extracted,
        message=message,
    )


@router.get("/sample", response_model=PrescriptionUploadResponse)
async def get_sample_prescription(db: AsyncSession = Depends(get_db)):
    """Parse and return a sample Sri Lankan hospital prescription using the live matcher."""
    parsed_items = await parse_prescribed_medicines(SAMPLE_PRESCRIPTION_TEXT, db)
    extracted = [ExtractedMedicineItem(**item) for item in parsed_items]

    return PrescriptionUploadResponse(
        status="success",
        filename="Dr_Perera_Hospital_Prescription.pdf",
        file_size_kb=184.5,
        content_type="application/pdf",
        ocr_engine="sample-parser",
        raw_text=SAMPLE_PRESCRIPTION_TEXT.strip(),
        extracted_medicines=extracted,
        message="Sample Sri Lankan prescription parsed against live MedFind medicine registry.",
    )
