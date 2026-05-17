"""
pipeline.py — Full AI triage pipeline

Steps:
  1. Classify text — cross-verify vs citizen-selected category
  2. Verify image matches complaint text (CLIP)
  3. LangChain + Groq agent — summary, acknowledgement, sub-tasks, routing
  4. Update DB with all AI fields + mismatch flags
  5. Create sub-tasks if multi-issue
  6. Advance lifecycle: submitted → verified → classified
  7. If flagged — add review warning to lifecycle
  8. Send SMS acknowledgement
"""
import logging
import asyncio
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy.orm import Session
from datetime import datetime, timezone
import uuid

from app.ai.classifier import classify_complaint
from app.ai.image_verifier import verify_image_matches_complaint
from app.ai.agent import run_triage_agent
from app.services.complaint_service import update_ai_fields, update_status, _add_log, DEPT_MAP
from app.models.tables import Complaint, SubTask, ComplaintImage
from app.services.notification_service import send_sms
from app.config import get_settings

settings = get_settings()
logger = logging.getLogger(__name__)
executor = ThreadPoolExecutor(max_workers=4)


def run_pipeline_sync(complaint_id: str, db_factory):
    db: Session = db_factory()
    try:
        complaint: Complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
        if not complaint:
            logger.error(f"Pipeline: complaint {complaint_id} not found")
            return

        logger.info(f"Pipeline starting for {complaint.complaint_number}")

        # ── Step 1: Classify + cross-verify category ───────────
        clf = classify_complaint(
            complaint.title,
            complaint.description,
            citizen_category=complaint.category.value if hasattr(complaint.category, 'value') else str(complaint.category),  # pass what citizen selected
        )
        logger.info(f"Classification result: {clf}")

        # ── Step 2: Image verification (CLIP) ──────────────────
        images = db.query(ComplaintImage).filter(
            ComplaintImage.complaint_id == complaint_id,
            ComplaintImage.is_resolution == False,
        ).all()

        img_result = {"verified": None, "confidence": None, "reason": "No image provided"}
        if images:
            img_result = verify_image_matches_complaint(
                images[0].file_path,
                f"{complaint.title}. {complaint.description}"
            )
        logger.info(f"Image verification: {img_result}")

        # ── Step 3: LangChain + Groq agent ─────────────────────
        agent_result = run_triage_agent(
            complaint_number=complaint.complaint_number,
            citizen_name=complaint.citizen_name,
            title=complaint.title,
            description=complaint.description,
            category=clf["category"],
            severity=clf["severity"],
            location=complaint.location_name or complaint.address or "",
            sla_label=complaint.sla_label,
        )
        logger.info(f"Agent result: {agent_result}")

        # ── Step 4: Update DB with AI fields ───────────────────
        # If mismatch — correct the department routing
        if clf.get("category_mismatch") and clf["category"] != str(complaint.category):
            complaint.department = DEPT_MAP.get(clf["category"], complaint.department)
            db.flush()

        update_ai_fields(
            db, complaint,
            ai_category=clf["category"],
            ai_conf=clf["confidence"],
            ai_severity=clf["severity"],
            ai_image_verified=img_result.get("verified"),
            ai_image_conf=img_result.get("confidence"),
            ai_summary=agent_result.get("summary"),
        )

        # Store mismatch note as extra lifecycle entry if flagged
        if clf.get("flagged_for_review") and clf.get("mismatch_note"):
            _add_log(
                db, complaint.id, "verified",
                f"⚠️ FLAGGED FOR REVIEW: {clf['mismatch_note']}",
                "ai"
            )

        # Image mismatch flag
        if img_result.get("verified") is False:
            _add_log(
                db, complaint.id, "verified",
                f"⚠️ Image verification failed — uploaded image may not match complaint description. "
                f"Confidence: {img_result.get('confidence', 0)*100:.0f}%. Officer review required.",
                "ai"
            )

        # ── Step 5: Sub-tasks for multi-issue complaints ────────
        sub_issues = agent_result.get("sub_issues", [])
        if len(sub_issues) > 1:
            for issue in sub_issues:
                cat = issue.get("category", str(complaint.category))
                db.add(SubTask(
                    id=str(uuid.uuid4()),
                    complaint_id=complaint_id,
                    category=cat,
                    department=DEPT_MAP.get(cat, "General Department"),
                    description=issue.get("description", ""),
                    status="submitted",
                    created_at=datetime.now(timezone.utc),
                ))
            db.commit()
            logger.info(f"Created {len(sub_issues)} sub-tasks")

        # ── Step 6: Advance lifecycle ───────────────────────────
        verified_note = (
            f"AI verification complete. "
            f"Detected category: {clf['category']} ({clf['confidence']*100:.0f}% confidence). "
            f"Image: {'✓ matched' if img_result.get('verified') else '— no image / pending'}. "
            f"{agent_result.get('routing_note', '')}"
        )
        update_status(db, complaint, "verified", note=verified_note, updated_by="ai")

        classified_note = (
            f"Auto-classified as '{clf['category']}' | severity '{clf['severity']}' | "
            f"routed to: {complaint.department}"
            + (f" | ⚠️ Category mismatch detected — review required" if clf.get("category_mismatch") else "")
        )
        update_status(db, complaint, "classified", note=classified_note, updated_by="ai")

        # ── Step 7: Send SMS ────────────────────────────────────
        ack_msg = agent_result.get("acknowledgement", "")
        if ack_msg and complaint.citizen_mobile:
            send_sms(complaint.citizen_mobile, ack_msg)

        logger.info(f"Pipeline complete for {complaint.complaint_number}")

    except Exception as e:
        logger.exception(f"Pipeline failed for {complaint_id}: {e}")
        try:
            _add_log(db, complaint_id, "submitted", f"⚠️ AI pipeline error: {str(e)[:200]}", "system")
            db.commit()
        except Exception:
            pass
    finally:
        db.close()


async def trigger_pipeline(complaint_id: str, db_factory):
    loop = asyncio.get_event_loop()
    loop.run_in_executor(executor, run_pipeline_sync, complaint_id, db_factory)