from sqlalchemy import Column, Integer, String, Boolean, DateTime, Float, LargeBinary, ForeignKey, Index, text, CheckConstraint
from sqlalchemy.orm import relationship
from datetime import datetime
from database.connection import Base

class UserIdentity(Base):
    __tablename__ = "identities"

    id = Column(Integer, primary_key=True, index=True)
    national_id = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    is_active = Column(Boolean, default=True)
    
    # Encrypted Metadata
    metadata_blob = Column(LargeBinary, nullable=True) 

    # Relationships
    embeddings = relationship("Embedding", back_populates="identity")
    audit_logs = relationship("AuditLog", back_populates="identity")

# Composite indexes for nation-scale, is_active-filtered queries:
# ix_identities_active_national_id — used by verify (WHERE is_active AND national_id = ?)
# ix_identities_active_created    — used by the list endpoint (ORDER BY created_at WHERE is_active)
Index("ix_identities_active_national_id", UserIdentity.is_active, UserIdentity.national_id)
Index("ix_identities_active_created",     UserIdentity.is_active, UserIdentity.created_at)

class Embedding(Base):
    __tablename__ = "embeddings"
    
    id = Column(Integer, primary_key=True, index=True)
    identity_id = Column(Integer, ForeignKey("identities.id"))
    
    # Store reference to vector cluster ID, not the vector itself (security)
    vector_index_id = Column(Integer, nullable=False)
    
    # Hash of the vector for integrity checking
    vector_hash = Column(String, nullable=False)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    
    identity = relationship("UserIdentity", back_populates="embeddings")

class AuditLog(Base):
    __tablename__ = "audit_logs"
    
    id = Column(Integer, primary_key=True, index=True)
    action = Column(String, nullable=False) # ENROLL, SEARCH, VERIFY
    identity_id = Column(Integer, ForeignKey("identities.id"), nullable=True)
    
    request_ip = Column(String, nullable=False)
    confidence_score = Column(Float, nullable=True)
    status = Column(String, nullable=False) # SUCCESS, FAILURE, SUSPICIOUS
    timestamp = Column(DateTime, default=datetime.utcnow)
    
    identity = relationship("UserIdentity", back_populates="audit_logs")


class SystemUser(Base):
    """
    SystemUser — DB-backed operator/admin/auditor accounts.

    Replaces the old hardcoded settings.OPERATOR_USERNAME approach.
    Passwords are stored as bcrypt hashes — NEVER in plaintext.
    Roles are constrained to the three valid values: operator, admin, auditor.
    """
    __tablename__ = "system_users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('operator', 'admin', 'auditor')",
            name="ck_system_users_role",
        ),
    )

    id           = Column(Integer, primary_key=True, index=True)
    username     = Column(String(64), unique=True, nullable=False, index=True)
    # bcrypt hash of the password — 60 chars for $2b$ hashes
    password_hash = Column(String(128), nullable=False)
    role         = Column(String(16), nullable=False, default="operator")
    is_active    = Column(Boolean, default=True, nullable=False)
    created_at   = Column(DateTime, default=datetime.utcnow)
    updated_at   = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    # Optional display name / notes for the operator record
    display_name = Column(String(128), nullable=True)
    last_login   = Column(DateTime, nullable=True)


# Index used by login: WHERE username = ? AND is_active = TRUE
Index("ix_system_users_active_username", SystemUser.is_active, SystemUser.username)

class FaceTemplate(Base):
    """One approved, authenticated biometric template per identity."""
    __tablename__ = "face_templates"
    identity_id = Column(Integer, ForeignKey("identities.id"), primary_key=True)
    digest = Column(String(64), unique=True, nullable=False)
    ciphertext = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class OperatorSession(Base):
    __tablename__ = "operator_sessions"
    id = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey("system_users.id"), nullable=False, index=True)
    refresh_id = Column(String(64), nullable=False)
    expires_at = Column(DateTime, nullable=False)


class DecisionRecord(Base):
    __tablename__ = "biometric_decisions"
    request_id = Column(String(36), primary_key=True)
    operator = Column(String(64), nullable=False)
    operation = Column(String(16), nullable=False)
    identity_id = Column(Integer, ForeignKey("identities.id"))
    reason = Column(String(40), nullable=False)
    score = Column(Float)
    runner_up = Column(Float)
    policy = Column(String(255), nullable=False)
    model_id = Column(String(100))
    gallery_digest = Column(String(64))
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    reviewer = Column(String(64))
    disposition = Column(String(32))
