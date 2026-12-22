"""REST API — availability, bookings, patient history and admin.

All endpoints are tenant-scoped; data comes from the repository interface.
"""
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from ..core.availability import get_slots
from ..core.booking import BookingService
from ..core.errors import NotFoundError
from ..core.repository import Repository
from ..core.models import CallRecord
from ..core.orchestrator import TurnOrchestrator
from ..core.session import InMemorySessionStore
from .deps import get_booking, get_orchestrator, get_repo, get_sessions
from .schemas import BookingCreate, CallCreate, CancelRequest, RescheduleRequest

router = APIRouter(prefix="/v1", tags=["ClinicAI"])


class TurnRequest(BaseModel):
    call_id: str
    transcript: str = ""
    from_number: str = ""


class HandoffRequest(BaseModel):
    reason: str = "explicit"
    summary: str = ""


def _tenant_or_404(repo: Repository, tenant_id: str):
    t = repo.get_tenant(tenant_id)
    if not t:
        raise NotFoundError("Tenant not found")
    return t


# ---- Conversation turn (telephony-agnostic; LLM adapter is placeholder) ----
@router.post("/turn")
async def conversation_turn(body: TurnRequest, orch: TurnOrchestrator = Depends(get_orchestrator)):
    result = await orch.handle(body.call_id, body.transcript, body.from_number)
    return {"reply": result.reply, "state": result.state.value, "lang": result.lang,
            "llm_called": result.llm_called, "tokens_used": result.tokens_used,
            "handoff": result.handoff, "booking": result.booking}


# ---- Admin: tenants & config ----
@router.get("/tenants")
def list_tenants(repo: Repository = Depends(get_repo)):
    return [{"id": t.id, "name": t.name, "phone_number": t.phone_number,
             "timezone": t.timezone, "slot_minutes": t.slot_minutes,
             "agent_name": t.agent_name, "languages": t.languages} for t in repo.list_tenants()]


@router.patch("/tenants/{tenant_id}/config")
def update_tenant_config(tenant_id: str, payload: dict, repo: Repository = Depends(get_repo)):
    t = _tenant_or_404(repo, tenant_id)
    allowed = {"name", "slot_minutes", "agent_name", "fallback_number", "prompt_version", "timezone"}
    for k, v in payload.items():
        if k in allowed:
            setattr(t, k, v)
    return {"id": t.id, "name": t.name, "slot_minutes": t.slot_minutes,
            "agent_name": t.agent_name, "fallback_number": t.fallback_number}


# ---- Availability ----
@router.get("/availability")
def availability(tenant_id: str = "t_demo", doctor_id: Optional[str] = None,
                 day: Optional[str] = None, preferred_time: Optional[str] = None,
                 lang: str = "hi", limit: int = Query(3, ge=1, le=20),
                 repo: Repository = Depends(get_repo)):
    tenant = _tenant_or_404(repo, tenant_id)
    target_day = date.fromisoformat(day) if day else date.today()
    slots = get_slots(repo, tenant, target_day, doctor_id=doctor_id,
                      preferred_time=preferred_time, lang=lang, limit=limit)
    return {"tenant_id": tenant_id, "date": target_day.isoformat(), "lang": lang,
            "slots": [{"iso": s.iso, "doctor_id": s.doctor_id, "doctor_name": s.doctor_name,
                       "label_hi": s.label_hi, "label_en": s.label_en} for s in slots]}


# ---- Appointments ----
@router.get("/appointments")
def list_appointments(tenant_id: str = "t_demo", doctor_id: Optional[str] = None,
                      svc: BookingService = Depends(get_booking),
                      repo: Repository = Depends(get_repo)):
    _tenant_or_404(repo, tenant_id)
    rows = repo.list_appointments(tenant_id, doctor_id=doctor_id)
    return {"items": [svc._serialize(a) for a in rows]}


@router.get("/handoffs")
def handoff_queue(tenant_id: str = "t_demo",
                  svc: BookingService = Depends(get_booking),
                  repo: Repository = Depends(get_repo)):
    _tenant_or_404(repo, tenant_id)
    rows = [c for c in repo.list_calls(tenant_id, limit=200) if c.outcome == "handoff"]
    return {"items": [svc._serialize_call(c) for c in rows]}


@router.post("/appointments", status_code=201)
def create_appointment(body: BookingCreate, svc: BookingService = Depends(get_booking)):
    return svc.book(body.tenant_id, body.doctor_id, body.starts_at,
                    body.patient_name, body.patient_phone, body.language,
                    body.call_id, body.idempotency_key)


@router.get("/appointments/{appointment_id}")
def get_appointment(tenant_id: str = "t_demo", appointment_id: str = "",
                    svc: BookingService = Depends(get_booking),
                    repo: Repository = Depends(get_repo)):
    appt = svc.repo.get_appointment(tenant_id, appointment_id)
    if not appt:
        raise NotFoundError("Appointment not found")
    return svc._serialize(appt)


@router.patch("/appointments/{appointment_id}/reschedule")
def reschedule_appointment(appointment_id: str, body: RescheduleRequest,
                           tenant_id: str = "t_demo", svc: BookingService = Depends(get_booking)):
    return svc.reschedule(tenant_id, appointment_id, body.new_starts_at, body.call_id, body.actor)


@router.post("/appointments/{appointment_id}/cancel")
def cancel_appointment(appointment_id: str, body: CancelRequest,
                       tenant_id: str = "t_demo", svc: BookingService = Depends(get_booking)):
    return svc.cancel(tenant_id, appointment_id, body.call_id, body.actor)


# ---- Patient & history ----
@router.get("/patients")
def get_patient(tenant_id: str = "t_demo", phone: str = "",
                repo: Repository = Depends(get_repo)):
    if not phone:
        raise HTTPException(422, "phone is required")
    p = repo.get_or_create_patient(tenant_id, phone)
    return {"id": p.id, "tenant_id": p.tenant_id, "phone": p.phone,
            "name": p.name, "preferred_lang": p.preferred_lang,
            "consent": p.consent_at is not None}


@router.get("/history")
def history_by_phone(tenant_id: str = "t_demo", phone: str = "",
                     svc: BookingService = Depends(get_booking)):
    if not phone:
        raise HTTPException(422, "phone is required")
    return svc.history(tenant_id, phone)


@router.get("/patients/{patient_id}/history")
def patient_history(patient_id: str, tenant_id: str = "t_demo",
                    svc: BookingService = Depends(get_booking),
                    repo: Repository = Depends(get_repo)):
    p = repo.get_patient(tenant_id, patient_id)
    if not p:
        raise NotFoundError("Patient not found")
    return svc.history(tenant_id, p.phone)


@router.get("/patients/{patient_id}/calls")
def patient_calls(patient_id: str, tenant_id: str = "t_demo",
                  limit: int = Query(50, ge=1, le=200), cursor: Optional[str] = None,
                  svc: BookingService = Depends(get_booking),
                  repo: Repository = Depends(get_repo)):
    if not repo.get_patient(tenant_id, patient_id):
        raise NotFoundError("Patient not found")
    rows = repo.list_calls(tenant_id, patient_id=patient_id, limit=limit, cursor=cursor)
    return {"items": [svc._serialize_call(c) for c in rows], "next_cursor": None}


@router.get("/patients/{patient_id}/appointments")
def patient_appointments(patient_id: str, tenant_id: str = "t_demo",
                         svc: BookingService = Depends(get_booking),
                         repo: Repository = Depends(get_repo)):
    p = repo.get_patient(tenant_id, patient_id)
    if not p:
        raise NotFoundError("Patient not found")
    appts = [a for a in repo.list_appointments(tenant_id) if a.patient_id == p.id]
    return {"items": [svc._serialize(a) for a in appts]}


# ---- Call records (for history & analytics) ----
@router.post("/calls", status_code=201)
def create_call(body: CallCreate, repo: Repository = Depends(get_repo)):
    _tenant_or_404(repo, body.tenant_id)
    patient = repo.get_or_create_patient(body.tenant_id, body.from_number) if body.from_number else None
    call = CallRecord(
        id=body.call_id, tenant_id=body.tenant_id, direction=body.direction,
        from_number=body.from_number, patient_id=patient.id if patient else None,
        language=body.language, intent=body.intent, outcome=body.outcome,
        turns=body.turns, tokens_in=body.tokens_in, tokens_out=body.tokens_out,
        cost_inr=body.cost_inr, duration_s=body.duration_s, summary=body.summary,
        consent_at=datetime.now(timezone.utc) if body.consent else None,
    )
    call = repo.add_call(call)
    return {"id": call.id, "tenant_id": call.tenant_id, "patient_id": call.patient_id,
            "language": call.language, "outcome": call.outcome, "created_at": call.created_at.isoformat()}


@router.post("/calls/{call_id}/handoff")
def request_handoff(call_id: str, body: HandoffRequest,
                    repo: Repository = Depends(get_repo)):
    call = repo.get_call(call_id)
    if not call:
        raise NotFoundError("Call not found")
    call.outcome = "handoff"
    call.intent = call.intent or body.reason
    call.summary = body.summary
    repo.add_call(call)
    return {"call_id": call.id, "tenant_id": call.tenant_id,
            "outcome": "handoff", "reason": body.reason,
            "summary": call.summary, "fallback_number": repo.get_tenant(call.tenant_id).fallback_number}


@router.get("/calls")
def list_calls(tenant_id: str = "t_demo", patient_id: Optional[str] = None,
               limit: int = Query(50, ge=1, le=200), cursor: Optional[str] = None,
               svc: BookingService = Depends(get_booking),
               repo: Repository = Depends(get_repo)):
    _tenant_or_404(repo, tenant_id)
    rows = repo.list_calls(tenant_id, patient_id=patient_id, limit=limit, cursor=cursor)
    return {"items": [svc._serialize_call(c) for c in rows]}


# ---- Dashboard overview ----
@router.get("/analytics/overview")
def analytics_overview(tenant_id: str = "t_demo",
                       svc: BookingService = Depends(get_booking),
                       repo: Repository = Depends(get_repo)):
    _tenant_or_404(repo, tenant_id)
    appts = repo.list_appointments(tenant_id)
    calls = repo.list_calls(tenant_id, limit=10000)
    confirmed = sum(1 for a in appts if a.status == "confirmed")
    return {
        "tenant_id": tenant_id,
        "total_appointments": len(appts),
        "confirmed_appointments": confirmed,
        "cancelled_appointments": sum(1 for a in appts if a.status == "cancelled"),
        "total_calls": len(calls),
        "booked_calls": sum(1 for c in calls if c.outcome == "booked"),
        "handoff_calls": sum(1 for c in calls if c.outcome == "handoff"),
        "tokens_in": sum(c.tokens_in for c in calls),
        "tokens_out": sum(c.tokens_out for c in calls),
        "cost_inr": round(sum(c.cost_inr for c in calls), 4),
        "language_mix": {lang: sum(1 for c in calls if c.language == lang)
                         for lang in {c.language for c in calls}},
    }
