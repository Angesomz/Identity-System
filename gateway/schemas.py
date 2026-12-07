from pydantic import BaseModel, Field, StringConstraints, ConfigDict
from typing import Annotated, List, Optional
from datetime import datetime
from enum import Enum


# ---------------------------------------------------------------------------
# Role system
# ---------------------------------------------------------------------------

class UserRole(str, Enum):
    OPERATOR = "operator"       # Can enroll, identify, verify
    AUDITOR  = "auditor"        # Read-only — list identities, view audit logs
    ADMIN    = "admin"          # Full access including deactivation


# ---------------------------------------------------------------------------
# Auth schemas
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int        # seconds until access token expires
    role: UserRole


class TokenRefreshRequest(BaseModel):
    refresh_token: str


# ---------------------------------------------------------------------------
# Shared base response
# ---------------------------------------------------------------------------

class BaseResponse(BaseModel):
    success: bool
    message: str = "Operation successful"


NationalId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
ImageData = Annotated[str, StringConstraints(min_length=1, max_length=8_400_000)]


class EnrollmentRequest(BaseModel):
    national_id: NationalId
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    image_base64: ImageData
    metadata: Optional[dict] = Field(default_factory=dict)


class SearchRequest(BaseModel):
    image_base64: ImageData
    top_k: int = Field(5, ge=1, le=20)
    threshold: None = Field(None, description="Thresholds are controlled by server policy")


class VerifyRequest(BaseModel):
    national_id: NationalId
    image_base64: ImageData


class IdentityMatch(BaseModel):
    national_id: str
    score: float
    confidence: str
    metadata: Optional[dict]


class SearchResponse(BaseResponse):
    matches: List[IdentityMatch]
    count: int


class EnrollmentResponse(BaseResponse):
    enrollment_id: str
    timestamp: Optional[datetime] = None


class IdentitySchema(BaseModel):
    id: int
    national_id: str
    full_name: str
    is_active: bool
    template_available: bool = False
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class IdentityListResponse(BaseResponse):
    identities: List[IdentitySchema]
    count: int  # total count (for pagination)


# ---------------------------------------------------------------------------
# OCR / Document Scanning
# ---------------------------------------------------------------------------

class OCRScanRequest(BaseModel):
    """Request body for the /ocr/scan-id endpoint."""
    image_base64: ImageData


class OCRScanResponse(BaseResponse):
    """Structured identity fields extracted from an ID document via OCR."""
    full_name: Optional[str] = None
    id_number: Optional[str] = None
    date_of_birth: Optional[str] = None
    nationality: Optional[str] = None
    sex: Optional[str] = None
    document_type: Optional[str] = None
    confidence_score: float = 0.0
    raw_ocr_text: str = ""
    extraction_method: str = "regex"  # "regex" | "llm"
