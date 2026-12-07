"""Database-backed operator sessions with rotating refresh credentials."""
from datetime import datetime, timedelta, timezone
import secrets

import bcrypt
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from configs.settings import get_settings
from database.connection import get_db
from database.models import OperatorSession, SystemUser
from .rate_limit import check_rate_limit
from .schemas import LoginRequest, TokenRefreshRequest, TokenResponse, UserRole

settings = get_settings()
router = APIRouter(prefix="/auth", tags=["Authentication"])
security_scheme = HTTPBearer(auto_error=False)
COOKIE = "insa_refresh"
_DUMMY_HASH = bcrypt.hashpw(secrets.token_bytes(16), bcrypt.gensalt())


def _create_token(data, secret, expires_delta):
    now = datetime.now(timezone.utc)
    return jwt.encode({**data, "iat": now, "exp": now + expires_delta}, secret, algorithm=settings.ALGORITHM)


def create_access_token(sub, role, session_id=None):
    return _create_token({"sub": sub, "role": role, "sid": session_id, "type": "access"},
                         settings.SECRET_KEY, timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))


def _decode_token(token, secret, kind):
    try:
        payload = jwt.decode(token, secret, algorithms=[settings.ALGORITHM],
                             options={"require": ["exp", "sub", "sid", "type"]})
        if payload["type"] != kind:
            raise ValueError()
        return payload
    except (ValueError, jwt.PyJWTError) as exc:
        raise HTTPException(401, "Session expired. Please sign in.") from exc


def session_user(db, payload):
    user = db.scalar(select(SystemUser).join(OperatorSession).where(
        OperatorSession.id == payload["sid"], OperatorSession.expires_at > datetime.now(timezone.utc),
        SystemUser.username == payload["sub"], SystemUser.is_active.is_(True)))
    if user is None:
        raise HTTPException(401, "Session expired. Please sign in.")
    return user


def verify_token(credentials: HTTPAuthorizationCredentials = Security(security_scheme), db: Session = Depends(get_db)):
    if credentials is None:
        raise HTTPException(401, "Authentication required.")
    payload = _decode_token(credentials.credentials, settings.SECRET_KEY, "access")
    payload["role"] = session_user(db, payload).role
    return payload


def _require_role(*roles):
    def check(actor=Depends(verify_token)):
        if actor["role"] not in roles:
            raise HTTPException(403, "Your role does not allow this action.")
        return actor
    return check


require_operator = _require_role("operator", "admin")
require_admin = _require_role("admin")
require_auditor = _require_role("operator", "auditor", "admin")


def issue(user, session_id, refresh_id, expires_at, response):
    lifetime = expires_at.replace(tzinfo=timezone.utc) - datetime.now(timezone.utc)
    refresh = _create_token({"sub": user.username, "type": "refresh", "sid": session_id, "jti": refresh_id},
                            settings.REFRESH_SECRET_KEY, lifetime)
    response.set_cookie(COOKIE, refresh, httponly=True, secure=settings.ENV == "production",
                        samesite="strict", path="/", max_age=max(0, int(lifetime.total_seconds())))
    return TokenResponse(access_token=create_access_token(user.username, user.role, session_id),
                         refresh_token=refresh, role=UserRole(user.role),
                         expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60)


@router.post("/login", response_model=TokenResponse, dependencies=[Depends(check_rate_limit)])
def login(request: LoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(SystemUser).where(SystemUser.username == request.username))
    hashed = user.password_hash.encode() if user else _DUMMY_HASH
    try:
        correct = bcrypt.checkpw(request.password.encode(), hashed)
    except ValueError:
        correct = False
    if not correct or not user or not user.is_active:
        raise HTTPException(401, "Invalid username or password.")
    row = OperatorSession(id=secrets.token_hex(24), refresh_id=secrets.token_hex(24),
                          user_id=user.id, expires_at=datetime.utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS))
    user.last_login = datetime.utcnow()
    db.add(row)
    db.commit()
    return issue(user, row.id, row.refresh_id, row.expires_at, response)


@router.post("/refresh", response_model=TokenResponse, dependencies=[Depends(check_rate_limit)])
def refresh_token_endpoint(request: Request, response: Response, body: TokenRefreshRequest | None = None,
                           db: Session = Depends(get_db)):
    token = body.refresh_token if body else request.cookies.get(COOKIE)
    payload = _decode_token(token or "", settings.REFRESH_SECRET_KEY, "refresh")
    user = session_user(db, payload)
    new_id = secrets.token_hex(24)
    updated = db.execute(update(OperatorSession).where(OperatorSession.id == payload["sid"],
                        OperatorSession.refresh_id == payload.get("jti")).values(refresh_id=new_id))
    if updated.rowcount != 1:
        raise HTTPException(401, "Refresh credential already used.")
    expires_at = db.get(OperatorSession, payload["sid"]).expires_at
    db.commit()
    return issue(user, payload["sid"], new_id, expires_at, response)


@router.post("/logout")
def logout(response: Response, actor=Depends(verify_token), db: Session = Depends(get_db)):
    db.execute(delete(OperatorSession).where(OperatorSession.id == actor["sid"]))
    db.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"success": True}
