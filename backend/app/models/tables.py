from sqlalchemy import (
    Column, String, Text, Integer, Float, Boolean,
    DateTime, ForeignKey, Enum as SAEnum
)
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
import uuid, enum
from app.models.database import Base


def utcnow():
    return datetime.now(timezone.utc)

def new_uuid():
    return str(uuid.uuid4())


# ── Enums ─────────────────────────────────────────────────────

class CategoryEnum(str, enum.Enum):
    roads       = "roads"
    water       = "water"
    sanitation  = "sanitation"
    electricity = "electricity"
    safety      = "safety"
    drainage    = "drainage"
    parks       = "parks"
    building    = "building"
    health      = "health"
    transport   = "transport"

class SeverityEnum(str, enum.Enum):
    critical = "critical"
    high     = "high"
    medium   = "medium"
    low      = "low"

class StatusEnum(str, enum.Enum):
    submitted   = "submitted"
    verified    = "verified"
    classified  = "classified"
    assigned    = "assigned"
    in_progress = "in_progress"
    resolved    = "resolved"
    closed      = "closed"

class RoleEnum(str, enum.Enum):
    citizen  = "citizen"
    officer  = "officer"
    admin    = "admin"


# ── Users ─────────────────────────────────────────────────────

class User(Base):
    __tablename__ = "users"

    id            = Column(String, primary_key=True, default=new_uuid)
    name          = Column(String(120), nullable=False)
    mobile        = Column(String(15), unique=True, nullable=False, index=True)
    email         = Column(String(120), nullable=True)
    password_hash = Column(String(256), nullable=True)   # officers/admins only
    role          = Column(SAEnum(RoleEnum), default=RoleEnum.citizen, nullable=False)
    department    = Column(String(120), nullable=True)   # officers only
    zone          = Column(String(80), nullable=True)
    is_active     = Column(Boolean, default=True)
    created_at    = Column(DateTime(timezone=True), default=utcnow)

    complaints    = relationship("Complaint", back_populates="citizen",
                                 foreign_keys="Complaint.citizen_id")
    assignments   = relationship("Complaint", back_populates="officer",
                                 foreign_keys="Complaint.assigned_officer_id")
    lifecycle_logs = relationship("LifecycleLog", back_populates="updated_by_user")


# ── Complaints ────────────────────────────────────────────────

class Complaint(Base):
    __tablename__ = "complaints"

    id                   = Column(String, primary_key=True, default=new_uuid)
    complaint_number     = Column(String(20), unique=True, nullable=False, index=True)

    # Citizen
    citizen_id           = Column(String, ForeignKey("users.id"), nullable=False)
    citizen_name         = Column(String(120))   # denormalised for speed
    citizen_mobile       = Column(String(15))
    citizen_email        = Column(String(120), nullable=True)
    citizen_ward         = Column(String(80))

    # Complaint details
    category             = Column(SAEnum(CategoryEnum), nullable=False)
    department           = Column(String(120))
    title                = Column(String(200), nullable=False)
    description          = Column(Text, nullable=False)
    severity             = Column(SAEnum(SeverityEnum), default=SeverityEnum.medium)
    status               = Column(SAEnum(StatusEnum), default=StatusEnum.submitted)

    # Location
    location_name        = Column(String(200))
    address              = Column(Text)
    gps_lat              = Column(Float, nullable=True)
    gps_lng              = Column(Float, nullable=True)

    # AI outputs
    ai_category          = Column(String(40), nullable=True)
    ai_category_conf     = Column(Float, nullable=True)
    ai_severity          = Column(String(20), nullable=True)
    ai_image_verified    = Column(Boolean, nullable=True)
    ai_image_conf        = Column(Float, nullable=True)
    ai_summary           = Column(Text, nullable=True)   # LangChain generated

    # Assignment & SLA
    assigned_officer_id  = Column(String, ForeignKey("users.id"), nullable=True)
    sla_label            = Column(String(20))
    sla_deadline         = Column(DateTime(timezone=True), nullable=True)
    sla_breached         = Column(Boolean, default=False)

    # Resolution
    resolution_note      = Column(Text, nullable=True)
    resolution_verified  = Column(Boolean, nullable=True)

    # Timestamps
    submitted_at         = Column(DateTime(timezone=True), default=utcnow)
    updated_at           = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    resolved_at          = Column(DateTime(timezone=True), nullable=True)
    closed_at            = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    citizen              = relationship("User", back_populates="complaints",
                                        foreign_keys=[citizen_id])
    officer              = relationship("User", back_populates="assignments",
                                        foreign_keys=[assigned_officer_id])
    images               = relationship("ComplaintImage", back_populates="complaint",
                                        cascade="all, delete-orphan")
    voice_notes          = relationship("VoiceNote", back_populates="complaint",
                                        cascade="all, delete-orphan")
    lifecycle            = relationship("LifecycleLog", back_populates="complaint",
                                        order_by="LifecycleLog.timestamp",
                                        cascade="all, delete-orphan")
    sub_tasks            = relationship("SubTask", back_populates="complaint",
                                        cascade="all, delete-orphan")


# ── Images ────────────────────────────────────────────────────

class ComplaintImage(Base):
    __tablename__ = "complaint_images"

    id           = Column(String, primary_key=True, default=new_uuid)
    complaint_id = Column(String, ForeignKey("complaints.id"), nullable=False)
    file_path    = Column(String(300), nullable=False)
    file_name    = Column(String(200))
    is_resolution = Column(Boolean, default=False)   # True = officer's resolved photo
    uploaded_at  = Column(DateTime(timezone=True), default=utcnow)

    complaint    = relationship("Complaint", back_populates="images")


# ── Voice Notes ───────────────────────────────────────────────

class VoiceNote(Base):
    __tablename__ = "voice_notes"

    id           = Column(String, primary_key=True, default=new_uuid)
    complaint_id = Column(String, ForeignKey("complaints.id"), nullable=False)
    file_path    = Column(String(300), nullable=False)
    duration_sec = Column(Integer, nullable=True)
    uploaded_at  = Column(DateTime(timezone=True), default=utcnow)

    complaint    = relationship("Complaint", back_populates="voice_notes")


# ── Lifecycle Log ─────────────────────────────────────────────

class LifecycleLog(Base):
    __tablename__ = "lifecycle_logs"

    id              = Column(String, primary_key=True, default=new_uuid)
    complaint_id    = Column(String, ForeignKey("complaints.id"), nullable=False)
    status          = Column(SAEnum(StatusEnum), nullable=False)
    note            = Column(Text, nullable=True)
    updated_by      = Column(String, nullable=True)   # "system", "ai", or user id
    updated_by_user_id = Column(String, ForeignKey("users.id"), nullable=True)
    timestamp       = Column(DateTime(timezone=True), default=utcnow)

    complaint       = relationship("Complaint", back_populates="lifecycle")
    updated_by_user = relationship("User", back_populates="lifecycle_logs")


# ── Sub-Tasks (multi-issue decomposition) ─────────────────────

class SubTask(Base):
    __tablename__ = "sub_tasks"

    id           = Column(String, primary_key=True, default=new_uuid)
    complaint_id = Column(String, ForeignKey("complaints.id"), nullable=False)
    category     = Column(String(40))
    department   = Column(String(120))
    description  = Column(Text)
    status       = Column(SAEnum(StatusEnum), default=StatusEnum.submitted)
    created_at   = Column(DateTime(timezone=True), default=utcnow)

    complaint    = relationship("Complaint", back_populates="sub_tasks")