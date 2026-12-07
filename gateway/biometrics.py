"""Biometric routes share capture validation, transactional storage and policy."""
import hashlib
from functools import lru_cache
from threading import BoundedSemaphore
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database.connection import get_db
from database.encryption import get_encryption_service
from database.models import AuditLog, DecisionRecord, FaceTemplate
from services.embedding.arcface_engine import ArcFaceEngine
from services.enrollment.engine import enroll
from services.face_processing.capture import capture_template, decode_image
from services.face_processing.detector import FaceDetector
from services.matching.decision_engine import DecisionEngine
from services.identity_resolver.identifiers import find_identity
from services.matching.gallery import identify, make_template, similarity, unpack
from .auth import require_admin, require_auditor, require_operator
from .rate_limit import check_biometric_rate_limit, check_verify_rate_limit
from .schemas import EnrollmentRequest, EnrollmentResponse, SearchRequest, VerifyRequest

router = APIRouter(tags=["Biometrics"])
policy = DecisionEngine()
_capture_slots = BoundedSemaphore(2)


@lru_cache(maxsize=1)
def components():
    return FaceDetector(), ArcFaceEngine()


def capture(encoded):
    if not _capture_slots.acquire(blocking=False):
        raise HTTPException(429, "Face processor busy. Please retry.", headers={"Retry-After": "1"})
    try:
        image = decode_image(encoded)
        try:
            detector, embedder = components()
        except (RuntimeError, OSError, AssertionError) as exc:
            raise HTTPException(503, "Recognition model unavailable.") from exc
        return capture_template(image, detector, embedder), embedder.engine.model_id
    finally:
        _capture_slots.release()


def active_claim(db, national_id):
    person = find_identity(db, national_id)
    if person is None:
        raise HTTPException(404, "National ID is not enrolled.")
    if not person.is_active:
        raise HTTPException(403, "This identity is deactivated.")
    return person


def record(db, req, actor, operation, reason, *, status=None, person=None, score=None,
           runner_up=None, gallery=None, model=None):
    request_id = str(uuid4())
    identity_id = person.id if person else None
    db.add(DecisionRecord(request_id=request_id, operator=actor["sub"], operation=operation,
                          identity_id=identity_id, reason=reason, score=score, runner_up=runner_up,
                          policy=policy.version, gallery_digest=gallery, model_id=model))
    db.add(AuditLog(action=operation, status=status or reason, identity_id=identity_id,
                    request_ip=req.client.host if req.client else "unknown", confidence_score=score))
    db.commit()
    return {"request_id": request_id, "reason": reason, "policy_version": policy.version}


def failed(db, req, actor, operation, error):
    db.rollback()
    reason = {503: "UNAVAILABLE", 400: "RETAKE", 403: "INACTIVE", 404: "UNKNOWN_ID",
              409: "CONFLICT"}.get(error.status_code, "ERROR")
    evidence = record(db, req, actor, operation, reason)
    error.headers = {**(error.headers or {}), "X-Request-ID": evidence["request_id"]}


def profile(person, cipher):
    import json
    metadata = json.loads(cipher.decrypt(person.metadata_blob)) if person.metadata_blob else {}
    return {"national_id": person.national_id, "full_name": person.full_name, "metadata": metadata}


@router.post("/enroll", response_model=EnrollmentResponse, dependencies=[Depends(check_biometric_rate_limit)])
def enroll_identity(request: EnrollmentRequest, req: Request, db: Session = Depends(get_db),
                    actor=Depends(require_operator)):
    try:
        vector, model = capture(request.image_base64)
        person = enroll(db, request.national_id, request.full_name, request.metadata, vector,
                        model, get_encryption_service())
        record(db, req, actor, "ENROLL", "SUCCESS", person=person, model=model)
        return {"success": True, "message": "Identity enrolled.", "enrollment_id": str(person.id),
                "timestamp": person.created_at}
    except HTTPException as error:
        failed(db, req, actor, "ENROLL", error)
        raise


@router.post("/search/identify", dependencies=[Depends(check_biometric_rate_limit)])
def identify_face(request: SearchRequest, req: Request, db: Session = Depends(get_db),
                  actor=Depends(require_operator)):
    cipher = get_encryption_service()
    try:
        probe, model = capture(request.image_base64)
        ranked, gallery = identify(db, probe, model, cipher, request.top_k)
    except HTTPException as error:
        failed(db, req, actor, "SEARCH", error)
        raise
    if not ranked:
        info = record(db, req, actor, "SEARCH", "EMPTY_GALLERY", gallery=gallery, model=model)
        return {**info, "status": "No reliable match", "confidence": None}
    score, _, best = ranked[0]
    runner_up = ranked[1][0] if len(ranked) > 1 else None
    decision, reason = policy.decide(score, identification=True, runner_up=runner_up)
    info = record(db, req, actor, "SEARCH", reason, status=decision, score=score, runner_up=runner_up,
                  person=best if decision == "MATCH_FOUND" else None, gallery=gallery, model=model)
    result = {**info, "confidence": score, "verified": decision == "MATCH_FOUND"}
    if decision == "MATCH_FOUND":
        return {**result, "status": "Match Found", "person": profile(best, cipher)}
    if decision == "UNCERTAIN":
        candidates = [{"id": person.id, "full_name": person.full_name, "national_id": person.national_id,
                       "score": value} for value, _, person in ranked[:request.top_k]
                      if value >= policy.settings.MATCH_THRESHOLD]
        return {**result, "status": "Uncertain", "candidates": candidates}
    return {**result, "status": "No reliable match"}


@router.post("/verify", dependencies=[Depends(check_verify_rate_limit)])
def verify_identity(request: VerifyRequest, req: Request, db: Session = Depends(get_db),
                    actor=Depends(require_operator)):
    cipher = get_encryption_service()
    try:
        person = active_claim(db, request.national_id)
        probe, model = capture(request.image_base64)
        template = db.get(FaceTemplate, person.id)
        score = similarity(probe, unpack(person, template, model, cipher))
    except HTTPException as error:
        failed(db, req, actor, "VERIFY", error)
        raise
    decision, reason = policy.decide(score)
    verified = decision == "MATCH_FOUND"
    status = {"MATCH_FOUND": "VERIFIED", "UNCERTAIN": "UNCERTAIN", "NO_MATCH": "NOT_VERIFIED"}[decision]
    info = record(db, req, actor, "VERIFY", reason, status=status, person=person, score=score,
                  model=model, gallery=hashlib.sha256((model + template.digest).encode()).hexdigest())
    return {**info, "status": status, "verified": verified, "confidence": score,
            "person": profile(person, cipher) if verified else None}


@router.post("/identities/recover-template", dependencies=[Depends(check_biometric_rate_limit)])
def recover_template(request: VerifyRequest, req: Request, db: Session = Depends(get_db),
                     actor=Depends(require_admin)):
    """Bind an independently reviewed source or fresh capture to an existing active record."""
    person = active_claim(db, request.national_id)
    if db.get(FaceTemplate, person.id):
        raise HTTPException(409, "An approved template already exists.")
    vector, model = capture(request.image_base64)
    db.add(make_template(person, model, vector, get_encryption_service()))
    try:
        info = record(db, req, actor, "RECOVER", "ADMIN_REVIEWED", person=person, model=model)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "This identity or exact template already has a binding.") from exc
    return {**info, "success": True}


class Review(BaseModel):
    disposition: Literal["insufficient_evidence", "referred_for_reenrollment", "independently_resolved"]


@router.post("/decisions/{request_id}/review")
def review_decision(request_id: str, review: Review, actor=Depends(require_operator),
                    db: Session = Depends(get_db)):
    updated = db.execute(update(DecisionRecord).where(
        DecisionRecord.request_id == request_id, DecisionRecord.disposition.is_(None),
        DecisionRecord.reason.in_(["CLOSE_CANDIDATES", "REVIEW_BAND"])
    ).values(disposition=review.disposition, reviewer=actor["sub"]))
    if updated.rowcount != 1:
        raise HTTPException(409, "Decision is unavailable for review or already reviewed.")
    db.commit()
    return {"request_id": request_id, "disposition": review.disposition}


@router.get("/decisions/{request_id}")
def get_decision(request_id: str, actor=Depends(require_auditor), db: Session = Depends(get_db)):
    entry = db.get(DecisionRecord, request_id)
    if entry is None:
        raise HTTPException(404, "Decision was not found.")
    return {key: getattr(entry, key) for key in ("request_id", "operation", "reason", "score",
            "runner_up", "policy", "model_id", "gallery_digest", "created_at", "disposition", "reviewer")}
