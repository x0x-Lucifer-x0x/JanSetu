"""
complaints.py
Public + officer complaint routes.
"""
from fastapi import APIRouter, Depends, File, Form, UploadFile, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from typing import Optional, List

from app.models.database import get_db, SessionLocal
from app.models.schemas import SubmitResponse, ComplaintDetail, ComplaintBrief, StatusUpdateRequest, AssignRequest
from app.models.tables import User
from app.services import complaint_service as cs
from app.services.auth_service import require_officer, require_admin, get_current_user
from app.services.notification_service import send_submission_sms, send_assignment_sms, send_resolution_sms
from app.ai.pipeline import trigger_pipeline

router = APIRouter(prefix="/api/complaints", tags=["Complaints"])


# ── SUBMIT (public) ───────────────────────────────────────────
@router.post("/submit", response_model=SubmitResponse)
async def submit_complaint(
    background_tasks: BackgroundTasks,
    name:          str           = Form(...),
    mobile:        str           = Form(...),
    email:         Optional[str] = Form(None),
    ward:          str           = Form(...),
    category:      str           = Form(...),
    title:         str           = Form(...),
    description:   str           = Form(...),
    severity:      str           = Form("medium"),
    location_name: str           = Form(...),
    address:       str           = Form(...),
    gps_lat:       Optional[str] = Form(None),
    gps_lng:       Optional[str] = Form(None),
    images:        List[UploadFile] = File(default=[]),
    voice:         Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    # Validate category
    valid_categories = ["roads","water","sanitation","electricity","safety",
                        "drainage","parks","building","health","transport"]
    if category not in valid_categories:
        raise HTTPException(400, f"Invalid category. Must be one of: {valid_categories}")

    # Create complaint
    complaint = cs.create_complaint(
        db, name, mobile, email, ward, category, title, description,
        severity, location_name, address, gps_lat, gps_lng,
    )

    # Save images (max 3)
    for img in images[:3]:
        if img.filename:
            cs.save_image(db, complaint.id, img)

    # Save voice note
    if voice and voice.filename:
        cs.save_voice(db, complaint.id, voice)

    # Send immediate submission SMS (sync — fast)
    send_submission_sms(mobile, complaint.complaint_number, complaint.sla_label, name)

    # Trigger AI pipeline in background (non-blocking)
    background_tasks.add_task(trigger_pipeline, complaint.id, SessionLocal)

    return SubmitResponse(
        success=True,
        complaint_id=complaint.id,
        complaint_number=complaint.complaint_number,
        status="submitted",
        department=complaint.department,
        sla=complaint.sla_label,
        message="Complaint submitted. SMS acknowledgement sent. AI triage in progress.",
    )


# ── TRACK BY NUMBER (public) ──────────────────────────────────
@router.get("/track/{complaint_number}", response_model=ComplaintDetail)
def track_complaint(complaint_number: str, db: Session = Depends(get_db)):
    complaint = cs.get_complaint_by_number(db, complaint_number.upper())
    if not complaint:
        raise HTTPException(404, "Complaint not found")
    return complaint


# ── LIST (officer / admin) ────────────────────────────────────
@router.get("/", response_model=dict)
def list_complaints(
    status:       Optional[str]  = None,
    category:     Optional[str]  = None,
    severity:     Optional[str]  = None,
    ward:         Optional[str]  = None,
    department:   Optional[str]  = None,
    sla_breached: Optional[bool] = None,
    limit:        int = 50,
    offset:       int = 0,
    db:           Session = Depends(get_db),
    current_user: User = Depends(require_officer),
):
    # Officers only see their assigned department
    dept_filter = department
    if current_user.role == "officer" and current_user.department:
        dept_filter = current_user.department

    total, items = cs.list_complaints(
        db, status=status, category=category, severity=severity,
        ward=ward, department=dept_filter, sla_breached=sla_breached,
        limit=limit, offset=offset,
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "complaints": [ComplaintBrief.model_validate(c) for c in items],
    }


# ── GET SINGLE (officer / admin) ──────────────────────────────
@router.get("/{complaint_id}", response_model=ComplaintDetail)
def get_complaint(
    complaint_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_officer),
):
    complaint = cs.get_complaint_by_id(db, complaint_id)
    if not complaint:
        raise HTTPException(404, "Complaint not found")
    return complaint


# ── UPDATE STATUS (officer) ───────────────────────────────────
@router.patch("/{complaint_id}/status")
def update_status(
    complaint_id: str,
    body: StatusUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_officer),
):
    complaint = cs.get_complaint_by_id(db, complaint_id)
    if not complaint:
        raise HTTPException(404, "Complaint not found")
    cs.update_status(db, complaint, body.status, body.note, updated_by=current_user.id)
    return {"success": True, "complaint_number": complaint.complaint_number, "status": body.status}


# ── ASSIGN OFFICER (admin only) ───────────────────────────────
@router.patch("/{complaint_id}/assign")
def assign_officer(
    complaint_id: str,
    body: AssignRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    complaint = cs.get_complaint_by_id(db, complaint_id)
    if not complaint:
        raise HTTPException(404, "Complaint not found")

    officer = db.query(User).filter(User.id == body.officer_id).first()
    if not officer or officer.role not in ("officer", "admin"):
        raise HTTPException(404, "Officer not found")

    cs.assign_officer(db, complaint, officer)
    send_assignment_sms(complaint.citizen_mobile, complaint.complaint_number, complaint.department)
    return {"success": True, "assigned_to": officer.name}


# ── RESOLVE with image (officer) ──────────────────────────────
@router.post("/{complaint_id}/resolve")
async def resolve_complaint(
    complaint_id: str,
    resolution_note: str = Form(...),
    resolution_image: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_officer),
):
    from app.ai.image_verifier import verify_image_matches_complaint

    complaint = cs.get_complaint_by_id(db, complaint_id)
    if not complaint:
        raise HTTPException(404, "Complaint not found")

    img_path = None
    if resolution_image and resolution_image.filename:
        img = cs.save_image(db, complaint_id, resolution_image, is_resolution=True)
        db.flush()
        img_path = img.file_path

    # AI re-verify resolution
    verify_result = {"verified": True, "confidence": 1.0, "reason": "No image provided"}
    if img_path:
        verify_result = verify_image_matches_complaint(
            img_path,
            f"resolved: {complaint.title}. {complaint.description}"
        )

    complaint.resolution_note = resolution_note
    complaint.resolution_verified = verify_result.get("verified", True)
    db.commit()

    cs.update_status(
        db, complaint, "resolved",
        note=f"Officer resolution note: {resolution_note}. "
             f"AI re-verification: {'✓ confirmed' if verify_result.get('verified') else '⚠ uncertain'}.",
        updated_by=current_user.id,
    )

    send_resolution_sms(complaint.citizen_mobile, complaint.complaint_number, complaint.citizen_name)
    return {
        "success": True,
        "complaint_number": complaint.complaint_number,
        "resolution_verified": verify_result.get("verified"),
        "verification_confidence": verify_result.get("confidence"),
    }


# ── CLOSE (admin / supervisor) ────────────────────────────────
@router.patch("/{complaint_id}/close")
def close_complaint(
    complaint_id: str,
    note: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    complaint = cs.get_complaint_by_id(db, complaint_id)
    if not complaint:
        raise HTTPException(404, "Complaint not found")
    cs.update_status(db, complaint, "closed", note or "Complaint closed by admin", current_user.id)
    return {"success": True, "complaint_number": complaint.complaint_number}