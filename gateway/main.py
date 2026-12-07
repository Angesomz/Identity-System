"""HTTP entry point for the identity operator application."""
from contextlib import asynccontextmanager
import asyncio
import logging
from time import perf_counter
from .request_limits import RequestSizeLimit
from dataclasses import asdict
from threading import BoundedSemaphore

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from configs.settings import get_settings
from database.connection import get_db
from database.models import DecisionRecord, FaceTemplate, OperatorSession, SystemUser, UserIdentity
from database.encryption import get_encryption_service
from services.matching.gallery import active_templates
from monitoring.metrics import metrics_endpoint, record_request, REQUEST_LATENCY
from services.identity_resolver.identifiers import canonical_id, find_identity
from services.face_processing.capture import decode_image
from services.ocr.id_extractor import IDExtractor
from .auth import require_admin, require_auditor, require_operator, router as auth_router, verify_token
from .biometrics import components, record, router as biometric_router
from .national_id import get_registry_adapter
from .rate_limit import check_rate_limit
from .schemas import IdentityListResponse, OCRScanRequest, OCRScanResponse

settings = get_settings()
logger = logging.getLogger(__name__)
@asynccontextmanager
async def lifespan(app):
    get_encryption_service()
    if settings.ENV == "development":
        from database.migrations.init_db import init_db
        await asyncio.to_thread(init_db)
    yield


app = FastAPI(lifespan=lifespan, title=settings.APP_NAME, version="3.0.0", docs_url="/docs" if settings.DEBUG else None,
              redoc_url=None)
app.add_middleware(RequestSizeLimit)
app.add_middleware(CORSMiddleware, allow_origins=settings.CORS_ORIGINS, allow_credentials=True,
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=["Authorization", "Content-Type"],
                   expose_headers=["X-Request-ID"])
app.include_router(auth_router)
app.include_router(biometric_router)
ocr_extractor = IDExtractor()
ocr_slot = BoundedSemaphore(1)


@app.exception_handler(RequestValidationError)
async def validation_error(request, error):
    # Validation errors can contain the entire submitted image or credentials.
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": list(item["loc"]), "msg": item["msg"]} for item in error.errors()
    ]})


@app.middleware("http")
async def measure_requests(request, call_next):
    start = perf_counter()
    response = await call_next(request)
    route = request.scope.get("route")
    REQUEST_LATENCY.labels(endpoint=getattr(route, "path", "unmapped")).observe(perf_counter() - start)
    record_request(request.method, getattr(route, "path", "unmapped"), str(response.status_code))
    return response


@app.get("/health")
def health():
    return {"status": "healthy", "service": "gateway", "version": app.version}


@app.get("/")
def root():
    return {"service": settings.APP_NAME, "version": app.version, "health": "/health"}


def coverage(db):
    query = select(func.count(UserIdentity.id), func.count(FaceTemplate.identity_id)).select_from(
        UserIdentity).outerjoin(FaceTemplate).where(UserIdentity.is_active.is_(True))
    active, available = db.execute(query).one()
    return {"active": active, "with_template": available, "pending_review": active - available}


@app.get("/service-ready")
def service_ready(db: Session = Depends(get_db)):
    try:
        db.execute(select(FaceTemplate.identity_id).limit(1))
        db.execute(select(SystemUser.id).limit(1))
        db.execute(select(OperatorSession.id).limit(1))
        db.execute(select(DecisionRecord.model_id).limit(1))
    except SQLAlchemyError as exc:
        raise HTTPException(503, "Database or schema unavailable.") from exc
    return {"status": "ready"}


@app.get("/ready")
def readiness(db: Session = Depends(get_db)):
    try:
        counts = coverage(db)
    except SQLAlchemyError as exc:
        raise HTTPException(503, "Database or schema unavailable.") from exc
    if counts["pending_review"]:
        raise HTTPException(503, "Gallery recovery pending.")
    if counts["active"]:
        try:
            _, embedder = components()
            for _ in active_templates(db, embedder.engine.model_id, get_encryption_service()):
                pass
        except (OSError, RuntimeError, AssertionError, SQLAlchemyError) as exc:
            raise HTTPException(503, "Gallery validation unavailable.") from exc
    return {"status": "ready"}


@app.get("/gallery/status")
def gallery_status(db: Session = Depends(get_db), actor=Depends(require_auditor)):
    return coverage(db)


@app.get("/metrics", dependencies=[Depends(require_admin)])
def metrics():
    return metrics_endpoint()


@app.get("/identities", response_model=IdentityListResponse)
def list_identities(skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
                    search: str = Query("", max_length=200), active: bool | None = None,
                    db: Session = Depends(get_db), actor=Depends(require_auditor)):
    query = db.query(UserIdentity)
    if active is not None:
        query = query.filter(UserIdentity.is_active == active)
    if search.strip():
        term = "%" + search.strip() + "%"
        query = query.filter(UserIdentity.full_name.ilike(term) | UserIdentity.national_id.ilike(term))
    total = query.count()
    rows = (query.outerjoin(FaceTemplate).add_columns(FaceTemplate.identity_id)
            .order_by(UserIdentity.created_at.desc(), UserIdentity.id.desc()).offset(skip).limit(limit))
    return {"success": True, "count": total, "identities": [
        {"id": p.id, "national_id": p.national_id, "full_name": p.full_name, "is_active": p.is_active,
         "created_at": p.created_at, "template_available": template_id is not None}
        for p, template_id in rows
    ]}


@app.delete("/identities/{national_id:path}")
def deactivate(national_id: str, req: Request, db: Session = Depends(get_db), actor=Depends(require_admin)):
    person = find_identity(db, national_id, lock=True)
    if person is None:
        raise HTTPException(404, "Identity was not found.")
    if not person.is_active:
        raise HTTPException(409, "Identity already deactivated.")
    person.is_active = False
    record(db, req, actor, "DEACTIVATE", "SUCCESS", person=person)
    return {"success": True, "message": "Identity deactivated."}


@app.get("/auth/me")
def current_user(token=Depends(verify_token), db: Session = Depends(get_db)):
    user = db.scalar(select(SystemUser).where(SystemUser.username == token["sub"]))
    return {"username": user.username, "role": user.role, "display_name": user.display_name,
            "last_login": user.last_login}


@app.get("/national-id/{national_id:path}", dependencies=[Depends(check_rate_limit)])
async def lookup_national_id(national_id: str, db: Session = Depends(get_db), actor=Depends(require_operator)):
    result = await get_registry_adapter(db).lookup(canonical_id(national_id))
    if result is None:
        raise HTTPException(404, "National ID was not found in the selected registry.")
    return asdict(result)


@app.post("/ocr/scan-id", response_model=OCRScanResponse, dependencies=[Depends(check_rate_limit)])
def scan_document(request: OCRScanRequest, actor=Depends(require_operator)):
    if not ocr_slot.acquire(blocking=False):
        raise HTTPException(429, "Scanner is busy. Please retry.", headers={"Retry-After": "2"})
    try:
        result = ocr_extractor.extract(decode_image(request.image_base64))
    finally:
        ocr_slot.release()
    if not result.raw_ocr_text.strip():
        raise HTTPException(422, "No readable document text. Retake the photo or enter the ID manually.")
    fields = asdict(result)
    fields.pop("raw_ocr_text")
    return {"success": True, "message": "Review the extracted fields.", **fields}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
