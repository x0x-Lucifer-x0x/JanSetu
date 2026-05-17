"""
auth.py
Login + user management routes.
"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional
import uuid

from app.models.database import get_db
from app.models.tables import User, RoleEnum
from app.models.schemas import UserOut
from app.services.auth_service import (
    authenticate_user, create_access_token, hash_password,
    require_admin, get_current_user,
)

router = APIRouter(prefix="/api/auth", tags=["Auth"])


class CreateUserRequest(BaseModel):
    name: str
    mobile: str
    email: Optional[str] = None
    password: str
    role: str = "officer"       # "officer" or "admin"
    department: Optional[str] = None
    zone: Optional[str] = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ── LOGIN ─────────────────────────────────────────────────────
@router.post("/login", response_model=TokenResponse)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = authenticate_user(db, form.username, form.password)
    if not user:
        raise HTTPException(401, "Incorrect mobile number or password")
    token = create_access_token({"sub": user.id, "role": user.role})
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


# ── ME ────────────────────────────────────────────────────────
@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return current_user


# ── CREATE OFFICER / ADMIN (admin only) ───────────────────────
@router.post("/users", response_model=UserOut)
def create_user(
    body: CreateUserRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    existing = db.query(User).filter(User.mobile == body.mobile).first()
    if existing:
        raise HTTPException(400, "Mobile number already registered")

    if body.role not in ("officer", "admin"):
        raise HTTPException(400, "Role must be 'officer' or 'admin'")

    user = User(
        id=str(uuid.uuid4()),
        name=body.name,
        mobile=body.mobile,
        email=body.email,
        password_hash=hash_password(body.password),
        role=body.role,
        department=body.department,
        zone=body.zone,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


# ── LIST OFFICERS (admin only) ────────────────────────────────
@router.get("/users", response_model=list[UserOut])
def list_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    return db.query(User).filter(User.role.in_(["officer", "admin"])).all()


# ── SEED ADMIN (dev only — run once) ─────────────────────────
@router.post("/seed-admin", tags=["Dev"])
def seed_admin(db: Session = Depends(get_db)):
    """
    Creates a default admin account for first-time setup.
    DELETE this endpoint before production.
    Mobile: 9000000000 | Password: admin@smc123
    """
    existing = db.query(User).filter(User.mobile == "9000000000").first()
    if existing:
        return {"message": "Admin already exists", "mobile": "9000000000"}

    admin = User(
        id=str(uuid.uuid4()),
        name="SMC Admin",
        mobile="9000000000",
        email="admin@suratmunicipal.gov.in",
        password_hash=hash_password("admin@smc123"),
        role="admin",
        department="All Departments",
        zone="All Zones",
        is_active=True,
    )
    db.add(admin)

    # Seed one officer per major dept
    officers = [
        ("Rajesh Patel",  "9100000001", "PWD — Roads & Footpaths Department",         "West Zone"),
        ("Meena Shah",    "9100000002", "Water Works Department",                      "Central Zone"),
        ("Anil Desai",    "9100000003", "Solid Waste Management Department",           "East Zone"),
        ("Priya Mehta",   "9100000004", "Street Lighting & Electrical Department",     "North Zone"),
        ("Suresh Kumar",  "9100000005", "Drainage & Stormwater Department",            "South Zone"),
        ("Anita Joshi",   "9100000006", "Public Health & Vector Control Department",   "South-West Zone"),
    ]
    for name, mobile, dept, zone in officers:
        db.add(User(
            id=str(uuid.uuid4()), name=name, mobile=mobile,
            email=None, password_hash=hash_password("officer@smc123"),
            role="officer", department=dept, zone=zone, is_active=True,
        ))

    db.commit()
    return {
        "message": "Admin + 6 officers seeded",
        "admin": {"mobile": "9000000000", "password": "admin@smc123"},
        "officer_password": "officer@smc123",
        "officers": [o[0] for o in officers],
    }