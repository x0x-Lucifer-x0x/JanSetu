from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
from app.models.tables import CategoryEnum, SeverityEnum, StatusEnum, RoleEnum


class GPSCoords(BaseModel):
    lat: Optional[float] = None
    lng: Optional[float] = None


# ── User ──────────────────────────────────────────────────────

class UserOut(BaseModel):
    id: str
    name: str
    mobile: str
    email: Optional[str] = None
    role: RoleEnum
    department: Optional[str] = None
    zone: Optional[str] = None
    is_active: bool

    class Config:
        from_attributes = True


# ── Images & Voice ────────────────────────────────────────────

class ImageOut(BaseModel):
    id: str
    file_name: Optional[str] = None
    is_resolution: bool
    uploaded_at: datetime

    class Config:
        from_attributes = True


# ── Lifecycle ─────────────────────────────────────────────────

class LifecycleOut(BaseModel):
    status: StatusEnum
    note: Optional[str] = None
    updated_by: Optional[str] = None
    timestamp: datetime

    class Config:
        from_attributes = True


# ── Sub Tasks ─────────────────────────────────────────────────

class SubTaskOut(BaseModel):
    id: str
    category: Optional[str] = None
    department: Optional[str] = None
    description: Optional[str] = None
    status: StatusEnum

    class Config:
        from_attributes = True


# ── Complaint responses ───────────────────────────────────────

class ComplaintBrief(BaseModel):
    id: str
    complaint_number: str
    citizen_name: str
    citizen_ward: str
    category: CategoryEnum
    title: str
    severity: SeverityEnum
    status: StatusEnum
    location_name: Optional[str] = None
    sla_label: Optional[str] = None
    sla_deadline: Optional[datetime] = None
    sla_breached: bool
    submitted_at: datetime

    class Config:
        from_attributes = True


class ComplaintDetail(ComplaintBrief):
    citizen_mobile: str
    citizen_email: Optional[str] = None
    department: Optional[str] = None
    description: str
    address: Optional[str] = None
    gps_lat: Optional[float] = None
    gps_lng: Optional[float] = None

    ai_category: Optional[str] = None
    ai_category_conf: Optional[float] = None
    ai_severity: Optional[str] = None
    ai_image_verified: Optional[bool] = None
    ai_image_conf: Optional[float] = None
    ai_summary: Optional[str] = None

    assigned_officer_id: Optional[str] = None
    resolution_note: Optional[str] = None
    resolution_verified: Optional[bool] = None

    updated_at: datetime
    resolved_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None

    images: List[ImageOut] = []
    lifecycle: List[LifecycleOut] = []
    sub_tasks: List[SubTaskOut] = []

    class Config:
        from_attributes = True


# ── Submit response ───────────────────────────────────────────

class SubmitResponse(BaseModel):
    success: bool
    complaint_id: str
    complaint_number: str
    status: str
    department: str
    sla: str
    message: str


# ── Status update ─────────────────────────────────────────────

class StatusUpdateRequest(BaseModel):
    status: StatusEnum
    note: Optional[str] = None


# ── Assign officer ────────────────────────────────────────────

class AssignRequest(BaseModel):
    officer_id: str


# ── Resolve ───────────────────────────────────────────────────

class ResolveRequest(BaseModel):
    resolution_note: str


# ── Analytics ─────────────────────────────────────────────────

class AnalyticsSummary(BaseModel):
    total: int
    resolved: int
    in_progress: int
    sla_breached: int
    by_status: dict
    by_category: dict
    by_severity: dict
    by_zone: dict
    resolution_rate_pct: float


# ── Filters ───────────────────────────────────────────────────

class ComplaintFilters(BaseModel):
    status: Optional[str] = None
    category: Optional[str] = None
    severity: Optional[str] = None
    ward: Optional[str] = None
    department: Optional[str] = None
    sla_breached: Optional[bool] = None
    limit: int = 50
    offset: int = 0