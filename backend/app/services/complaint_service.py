"""
complaint_service.py
All database operations for complaints — create, read, update, query.
"""
from sqlalchemy.orm import Session
from sqlalchemy import func, and_
from datetime import datetime, timezone, timedelta
from typing import Optional
import uuid, os, shutil

from app.models.tables import (
    Complaint, ComplaintImage, VoiceNote, LifecycleLog,
    CategoryEnum, SeverityEnum, StatusEnum, User
)
from app.config import get_settings

settings = get_settings()

# ── Department map ────────────────────────────────────────────
DEPT_MAP = {
    "roads":       "PWD — Roads & Footpaths Department",
    "water":       "Water Works Department",
    "sanitation":  "Solid Waste Management Department",
    "electricity": "Street Lighting & Electrical Department",
    "safety":      "Encroachment & Public Safety Wing",
    "drainage":    "Drainage & Stormwater Department",
    "parks":       "Parks & Gardens Department",
    "building":    "Town Planning & Building Regulation",
    "health":      "Public Health & Vector Control Department",
    "transport":   "Surat BRTS & City Transport",
}

# ── SLA deadlines ─────────────────────────────────────────────
SLA_HOURS = {
    "critical": 4,
    "high":     24,
    "medium":   72,
    "low":      168,
}
SLA_LABELS = {
    "critical": "4 hours",
    "high":     "24 hours",
    "medium":   "3 days",
    "low":      "7 days",
}


def generate_complaint_number(db: Session) -> str:
    year = datetime.now().year
    count = db.query(func.count(Complaint.id)).scalar() or 0
    return f"SMC-{year}-{str(count + 1).zfill(6)}"


def get_or_create_citizen(db: Session, name: str, mobile: str, email: Optional[str]) -> User:
    user = db.query(User).filter(User.mobile == mobile).first()
    if not user:
        user = User(
            id=str(uuid.uuid4()),
            name=name,
            mobile=mobile,
            email=email,
            role="citizen",
        )
        db.add(user)
        db.flush()
    return user


def create_complaint(
    db: Session,
    name: str, mobile: str, email: Optional[str],
    ward: str, category: str, title: str, description: str,
    severity: str, location_name: str, address: str,
    gps_lat: Optional[str], gps_lng: Optional[str],
) -> Complaint:
    citizen = get_or_create_citizen(db, name, mobile, email)
    dept = DEPT_MAP.get(category, "General Department")
    sla_hrs = SLA_HOURS.get(severity, 72)
    now = datetime.now(timezone.utc)

    complaint = Complaint(
        id=str(uuid.uuid4()),
        complaint_number=generate_complaint_number(db),
        citizen_id=citizen.id,
        citizen_name=name,
        citizen_mobile=mobile,
        citizen_email=email,
        citizen_ward=ward,
        category=category,
        department=dept,
        title=title,
        description=description,
        severity=severity,
        status="submitted",
        location_name=location_name,
        address=address,
        gps_lat=float(gps_lat) if gps_lat else None,
        gps_lng=float(gps_lng) if gps_lng else None,
        sla_label=SLA_LABELS.get(severity, "3 days"),
        sla_deadline=now + timedelta(hours=sla_hrs),
        submitted_at=now,
        updated_at=now,
    )
    db.add(complaint)
    db.flush()

    # Initial lifecycle log
    _add_log(db, complaint.id, "submitted", "Complaint received by JanSetu system", "system")
    db.commit()
    db.refresh(complaint)
    return complaint


def save_image(db: Session, complaint_id: str, file, is_resolution: bool = False) -> ComplaintImage:
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    ext = os.path.splitext(file.filename)[1] if file.filename else ".jpg"
    fname = f"{complaint_id}_{uuid.uuid4().hex[:8]}{'_resolved' if is_resolution else ''}{ext}"
    fpath = os.path.join(settings.UPLOAD_DIR, fname)
    with open(fpath, "wb") as f:
        shutil.copyfileobj(file.file, f)
    img = ComplaintImage(
        id=str(uuid.uuid4()),
        complaint_id=complaint_id,
        file_path=fpath,
        file_name=fname,
        is_resolution=is_resolution,
    )
    db.add(img)
    return img


def save_voice(db: Session, complaint_id: str, file) -> VoiceNote:
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    fname = f"{complaint_id}_voice_{uuid.uuid4().hex[:8]}.webm"
    fpath = os.path.join(settings.UPLOAD_DIR, fname)
    with open(fpath, "wb") as f:
        shutil.copyfileobj(file.file, f)
    vn = VoiceNote(id=str(uuid.uuid4()), complaint_id=complaint_id, file_path=fpath)
    db.add(vn)
    return vn


def get_complaint_by_number(db: Session, number: str) -> Optional[Complaint]:
    return db.query(Complaint).filter(Complaint.complaint_number == number).first()


def get_complaint_by_id(db: Session, cid: str) -> Optional[Complaint]:
    return db.query(Complaint).filter(Complaint.id == cid).first()


def list_complaints(
    db: Session,
    status: Optional[str] = None,
    category: Optional[str] = None,
    severity: Optional[str] = None,
    ward: Optional[str] = None,
    department: Optional[str] = None,
    sla_breached: Optional[bool] = None,
    limit: int = 50,
    offset: int = 0,
):
    q = db.query(Complaint)
    if status:      q = q.filter(Complaint.status == status)
    if category:    q = q.filter(Complaint.category == category)
    if severity:    q = q.filter(Complaint.severity == severity)
    if ward:        q = q.filter(Complaint.citizen_ward.ilike(f"%{ward}%"))
    if department:  q = q.filter(Complaint.department.ilike(f"%{department}%"))
    if sla_breached is not None:
        q = q.filter(Complaint.sla_breached == sla_breached)
    total = q.count()
    items = q.order_by(Complaint.submitted_at.desc()).offset(offset).limit(limit).all()
    return total, items


def update_status(
    db: Session, complaint: Complaint, new_status: str,
    note: Optional[str] = None, updated_by: str = "system"
) -> Complaint:
    complaint.status = new_status
    complaint.updated_at = datetime.now(timezone.utc)
    if new_status == "resolved":
        complaint.resolved_at = datetime.now(timezone.utc)
    if new_status == "closed":
        complaint.closed_at = datetime.now(timezone.utc)
    _add_log(db, complaint.id, new_status, note or f"Status updated to {new_status}", updated_by)
    db.commit()
    db.refresh(complaint)
    return complaint


def assign_officer(db: Session, complaint: Complaint, officer: User) -> Complaint:
    complaint.assigned_officer_id = officer.id
    complaint.status = "assigned"
    complaint.updated_at = datetime.now(timezone.utc)
    _add_log(db, complaint.id, "assigned", f"Assigned to officer {officer.name}", officer.id)
    db.commit()
    db.refresh(complaint)
    return complaint


def update_ai_fields(
    db: Session, complaint: Complaint,
    ai_category: Optional[str] = None,
    ai_conf: Optional[float] = None,
    ai_severity: Optional[str] = None,
    ai_image_verified: Optional[bool] = None,
    ai_image_conf: Optional[float] = None,
    ai_summary: Optional[str] = None,
):
    if ai_category:       complaint.ai_category = ai_category
    if ai_conf:           complaint.ai_category_conf = ai_conf
    if ai_severity:       complaint.ai_severity = ai_severity
    if ai_image_verified is not None: complaint.ai_image_verified = ai_image_verified
    if ai_image_conf:     complaint.ai_image_conf = ai_image_conf
    if ai_summary:        complaint.ai_summary = ai_summary
    complaint.updated_at = datetime.now(timezone.utc)
    db.commit()


def check_sla_breaches(db: Session):
    """Called periodically — mark overdue complaints."""
    now = datetime.now(timezone.utc)
    overdue = db.query(Complaint).filter(
        Complaint.sla_deadline < now,
        Complaint.sla_breached == False,
        Complaint.status.notin_(["resolved", "closed"]),
    ).all()
    for c in overdue:
        c.sla_breached = True
        _add_log(db, c.id, c.status, "⚠️ SLA deadline breached — escalated to supervisor", "system")
    if overdue:
        db.commit()
    return len(overdue)


def get_analytics(db: Session) -> dict:
    total     = db.query(func.count(Complaint.id)).scalar() or 0
    resolved  = db.query(func.count(Complaint.id)).filter(Complaint.status == "resolved").scalar() or 0
    closed    = db.query(func.count(Complaint.id)).filter(Complaint.status == "closed").scalar() or 0
    in_prog   = db.query(func.count(Complaint.id)).filter(Complaint.status == "in_progress").scalar() or 0
    breached  = db.query(func.count(Complaint.id)).filter(Complaint.sla_breached == True).scalar() or 0

    by_status   = _count_by(db, Complaint.status)
    by_category = _count_by(db, Complaint.category)
    by_severity = _count_by(db, Complaint.severity)
    by_zone     = _count_by(db, Complaint.citizen_ward)

    resolution_rate = round((resolved + closed) / total * 100, 1) if total else 0.0

    return {
        "total": total,
        "resolved": resolved + closed,
        "in_progress": in_prog,
        "sla_breached": breached,
        "by_status": by_status,
        "by_category": by_category,
        "by_severity": by_severity,
        "by_zone": by_zone,
        "resolution_rate_pct": resolution_rate,
    }


def _count_by(db: Session, column) -> dict:
    rows = db.query(column, func.count(Complaint.id)).group_by(column).all()
    return {str(k): v for k, v in rows if k is not None}


def _add_log(db: Session, complaint_id: str, status: str, note: str, updated_by: str):
    log = LifecycleLog(
        id=str(uuid.uuid4()),
        complaint_id=complaint_id,
        status=status,
        note=note,
        updated_by=updated_by,
        timestamp=datetime.now(timezone.utc),
    )
    db.add(log)