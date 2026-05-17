"""
analytics.py
Analytics endpoints + SLA breach checker.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.models.database import get_db
from app.models.tables import Complaint, User
from app.models.schemas import AnalyticsSummary
from app.services.complaint_service import get_analytics, check_sla_breaches
from app.services.auth_service import require_officer, require_admin
from app.services.notification_service import send_sla_breach_sms

router = APIRouter(prefix="/api/analytics", tags=["Analytics"])


# ── PUBLIC SUMMARY (used by citizen dashboard) ────────────────
@router.get("/public")
def public_summary(db: Session = Depends(get_db)):
    data = get_analytics(db)
    # Strip sensitive fields for public view
    return {
        "total":              data["total"],
        "resolved":           data["resolved"],
        "in_progress":        data["in_progress"],
        "sla_breached":       data["sla_breached"],
        "by_status":          data["by_status"],
        "by_category":        data["by_category"],
        "by_severity":        data["by_severity"],
        "by_zone":            data["by_zone"],
        "resolution_rate_pct": data["resolution_rate_pct"],
    }


# ── FULL ANALYTICS (officer / admin) ─────────────────────────
@router.get("/summary", response_model=AnalyticsSummary)
def full_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_officer),
):
    data = get_analytics(db)
    return AnalyticsSummary(**data)


# ── DEPARTMENT PERFORMANCE (admin) ────────────────────────────
@router.get("/departments")
def department_performance(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    rows = (
        db.query(
            Complaint.department,
            func.count(Complaint.id).label("total"),
            func.sum(
                func.cast(Complaint.status.in_(["resolved", "closed"]), int)
            ).label("resolved"),
            func.sum(
                func.cast(Complaint.sla_breached == True, int)
            ).label("breached"),
        )
        .group_by(Complaint.department)
        .all()
    )
    return [
        {
            "department": r.department,
            "total": r.total,
            "resolved": r.resolved or 0,
            "breached": r.breached or 0,
            "resolution_rate": round((r.resolved or 0) / r.total * 100, 1) if r.total else 0,
        }
        for r in rows
    ]


# ── SLA BREACH CHECK (cron / manual trigger) ──────────────────
@router.post("/check-sla", tags=["Admin"])
def trigger_sla_check(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    count = check_sla_breaches(db)

    # Send breach SMS for newly breached complaints
    if count > 0:
        breached = db.query(Complaint).filter(
            Complaint.sla_breached == True,
            Complaint.status.notin_(["resolved", "closed"]),
        ).all()
        for c in breached:
            send_sla_breach_sms(c.citizen_mobile, c.complaint_number)

    return {"newly_breached": count, "message": f"{count} complaints marked as SLA breached"}


# ── OFFICER WORKLOAD (admin) ──────────────────────────────────
@router.get("/officers")
def officer_workload(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    officers = db.query(User).filter(User.role == "officer", User.is_active == True).all()
    result = []
    for o in officers:
        total = db.query(func.count(Complaint.id)).filter(
            Complaint.assigned_officer_id == o.id
        ).scalar() or 0
        open_count = db.query(func.count(Complaint.id)).filter(
            Complaint.assigned_officer_id == o.id,
            Complaint.status.notin_(["resolved", "closed"]),
        ).scalar() or 0
        result.append({
            "officer_id": o.id,
            "name": o.name,
            "department": o.department,
            "zone": o.zone,
            "total_assigned": total,
            "open": open_count,
            "resolved": total - open_count,
        })
    return result