import logging
import threading
from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, File, Form, Request, UploadFile
from pydantic import BaseModel, Field, ValidationError

from apps.main_api.config import MainSettings
from apps.main_api.errors import CARD_INVALID, CARD_UNAVAILABLE
from apps.main_api.services.card_llm import card_llm
from apps.main_api.services.generation import KnowledgeCard, KnowledgeResponse
from apps.main_api.services.identification import IdentificationService
from apps.main_api.services.manual_entry import ManualEntryService
from apps.main_api.services.session import require_role
from apps.main_api.services.knowledge import KnowledgeService
from apps.main_api.services.recognition_gate import RecognitionGate
from apps.main_api.services.reference_cards import fill_from_reference
from apps.main_api.services.verification import VerificationService

logger = logging.getLogger(__name__)

# Every route here is a plain `def`: each waits on the CV service, the database or
# a model, so FastAPI runs it whole in a worker thread and the event loop stays
# free for other requests. Each repository call opens and closes its own session
# in that thread and returns plain records, so none reaches another thread.

router = APIRouter(prefix="/api/v1/fish")
knowledge_router = APIRouter(prefix="/api/v1")

# ponytail: fallback limit when a complete fake bundle supplies no settings object;
# reads the configured default without constructing MainSettings (no env required).
DEFAULT_MAX_IMAGE_BYTES = MainSettings.model_fields["cv_max_image_bytes"].default


def _card_llm(request: Request, session_id: str):
    """The LLM for one card (see services/card_llm.py). None when no key is
    configured, in which case the job's experts claim nothing and the writer
    returns an empty card."""
    return card_llm(request.app.state.deps, getattr(request.app.state, "settings", None), session_id)


_GATE_LOCK = threading.Lock()


def _recognition_gate(request: Request) -> RecognitionGate:
    """One gate per app, made on first use: settings exist only after startup."""
    state = request.app.state
    with _GATE_LOCK:
        if getattr(state, "recognition_gate", None) is None:
            settings = state.settings
            defaults = MainSettings.model_fields
            state.recognition_gate = RecognitionGate(
                settings.cv_max_waiting if settings is not None else defaults["cv_max_waiting"].default,
                settings.cv_max_wait_seconds if settings is not None else defaults["cv_max_wait_seconds"].default,
            )
        return state.recognition_gate


class VerifyRequest(BaseModel):
    prediction_id: str
    verified_species_id: str


class SpeciesCandidate(BaseModel):
    species_id: str
    normalized_label: str
    confidence: float = Field(ge=0.0, le=1.0)


class IdentificationResponse(BaseModel):
    prediction_id: str
    model_version: str
    status: Literal["confident_prediction", "low_confidence_human_verification_required"]
    prediction: SpeciesCandidate
    top_candidates: list[SpeciesCandidate]
    threshold: float
    verification_status: Literal["pending"]


class ManualEntryResponse(BaseModel):
    prediction_id: str
    model_version: str
    verified_species_id: str
    normalized_label: str
    verification_status: Literal["confirmed", "corrected"]


class VerificationResponse(BaseModel):
    prediction_id: str
    predicted_species_id: str
    verified_species_id: str
    verification_status: Literal["confirmed", "corrected"]


@router.post("/identify", response_model=IdentificationResponse)
def identify(request: Request, file: UploadFile = File(...)):
    require_role(request, "operator")
    deps = request.app.state.deps
    settings = request.app.state.settings  # None when a complete fake bundle is injected
    service = IdentificationService(
        cv_client=deps.cv_client,
        species_repo=deps.species_repo,
        prediction_repo=deps.prediction_repo,
        image_store=deps.image_store,
        max_image_bytes=settings.cv_max_image_bytes if settings is not None else DEFAULT_MAX_IMAGE_BYTES,
        gate=_recognition_gate(request),
    )
    result = service.identify(
        file.file.read(),
        filename=file.filename or "image",
        content_type=file.content_type,
    )
    return IdentificationResponse(
        prediction_id=result.prediction_id,
        model_version=result.model_version,
        status=result.status,
        prediction=SpeciesCandidate(**asdict(result.prediction)),
        top_candidates=[SpeciesCandidate(**asdict(candidate)) for candidate in result.top_candidates],
        threshold=result.threshold,
        verification_status=result.verification_status,
    )


@router.post("/verify", response_model=VerificationResponse)
def verify(payload: VerifyRequest, request: Request, background_tasks: BackgroundTasks):
    require_role(request, "operator")
    deps = request.app.state.deps
    result = VerificationService(
        species_repo=deps.species_repo,
        prediction_repo=deps.prediction_repo,
    ).verify(payload.prediction_id, payload.verified_species_id)
    job_repo = getattr(deps, "job_repo", None)
    if job_repo is not None:
        # Verification has already succeeded; a scheduling failure must not undo
        # it, but it is logged instead of swallowed (W12).
        try:
            # Iteration 2: the writer-critic workflow won the 2x2 against the
            # 4-expert graph (evals/iteration2.py); run_graph stays for comparison.
            from apps.main_api.services.workflow import run_workflow

            job = job_repo.create(result.prediction_id, result.prediction_id, result.verified_species_id)
            llm = _card_llm(request, session_id=f"pelagis-card-{job.id}")
            background_tasks.add_task(
                run_workflow,
                job.id,
                result.verified_species_id,
                result.prediction_id,
                getattr(deps, "knowledge_repo", None),
                getattr(deps, "embedder", None),
                llm,
                llm,
                getattr(deps, "species_repo", None),
                job_repo,
            )
        except Exception:
            logger.exception("could not schedule the knowledge job for prediction %s", result.prediction_id)
    return VerificationResponse(
        prediction_id=result.prediction_id,
        predicted_species_id=result.predicted_species_id,
        verified_species_id=result.verified_species_id,
        verification_status=result.verification_status,
    )


@router.post("/manual", response_model=ManualEntryResponse)
def manual(
    request: Request,
    file: UploadFile = File(...),
    species_id: str = Form(...),
):
    """Operator names the species themselves. Used when identification is down."""
    require_role(request, "operator")
    deps = request.app.state.deps
    settings = request.app.state.settings
    result = ManualEntryService(
        species_repo=deps.species_repo,
        prediction_repo=deps.prediction_repo,
        image_store=deps.image_store,
        max_image_bytes=settings.cv_max_image_bytes if settings is not None else DEFAULT_MAX_IMAGE_BYTES,
    ).declare(
        file.file.read(),
        filename=file.filename or "image",
        content_type=file.content_type,
        species_id=species_id,
    )
    return ManualEntryResponse(
        prediction_id=result.prediction_id,
        model_version=result.model_version,
        verified_species_id=result.verified_species_id,
        normalized_label=result.normalized_label,
        verification_status=result.verification_status,
    )


@knowledge_router.get("/predictions/{prediction_id}/knowledge", response_model=KnowledgeResponse)
def knowledge_card(prediction_id: str, request: Request):
    from fastapi.responses import JSONResponse

    # Buyers read a card through the lot's knowledge snapshot, never this route.
    require_role(request, "operator")
    deps = request.app.state.deps
    # If async job exists, gate on its status (background LangGraph)
    job_repo = getattr(deps, "job_repo", None)
    if job_repo is not None:
        # Try direct job_id lookup, then fallback to latest job by prediction_id
        job = job_repo.get(prediction_id)
        if job is None and hasattr(job_repo, "list_by_prediction"):
            try:
                jobs = job_repo.list_by_prediction(prediction_id)
                if jobs:
                    # pick latest by created_at if available, else last
                    job = sorted(jobs, key=lambda j: getattr(j, "created_at", ""), reverse=True)[0] if hasattr(jobs[0], "created_at") else jobs[-1]
            except Exception:
                # Falls through to the synchronous path, which grades its own card.
                logger.exception("could not read knowledge jobs for prediction %s", prediction_id)
                job = None
        if job is not None:
            if job.status == "processing":
                return JSONResponse(status_code=202, content={"detail": "Agent orchestrating...", "job_id": job.id, "status": "processing"})
            if job.status == "completed":
                if job.final_card is not None:
                    try:
                        card = KnowledgeCard.model_validate(fill_from_reference(job.final_card, job.species_id))
                        return KnowledgeResponse(prediction_id=job.prediction_id, species_id=job.species_id, card=card)
                    except ValidationError:
                        logger.exception("knowledge job %s stored a card that fails validation", job.id)
                        return JSONResponse(status_code=502, content={"detail": CARD_INVALID, "job_id": job.id, "status": "failed"})
                return JSONResponse(status_code=502, content={"detail": CARD_UNAVAILABLE, "job_id": job.id, "status": "failed"})
            if job.status == "failed":
                # Never job.error: run_workflow logs the cause with the job id.
                return JSONResponse(status_code=502, content={"detail": CARD_UNAVAILABLE, "job_id": job.id, "status": "failed"})
    # No job (a manually declared catch): grade the card now, through the same
    # graph as the job (W19).
    service = KnowledgeService(
        prediction_repo=deps.prediction_repo,
        species_repo=deps.species_repo,
        knowledge_repo=deps.knowledge_repo,
        embedder=deps.embedder,
        llm=_card_llm(request, session_id=f"pelagis-card-sync-{prediction_id}"),
    )
    response = service.get_for_prediction(prediction_id)
    if job_repo is not None:
        # Kept as the completed job, so the next read, the lot published from
        # this catch and its QR card all show this card rather than a regenerated one.
        try:
            job_repo.create(prediction_id, prediction_id, response.species_id)
            job_repo.update(prediction_id, status="completed", final_card=response.card.model_dump(mode="json"))
        except Exception:
            logger.exception("could not keep the knowledge card for prediction %s", prediction_id)
    filled = fill_from_reference(response.card.model_dump(mode="json"), response.species_id)
    return response.model_copy(update={"card": KnowledgeCard.model_validate(filled)})
