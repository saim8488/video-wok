from fastapi import APIRouter
from services import progress_service

router = APIRouter()


@router.get("/{job_id}")
def get_progress(job_id: str):
    """Current stage/percent for a job's in-flight step (polled by the frontend)."""
    return progress_service.get(job_id) or {"stage": None, "pct": None, "message": "", "elapsed": 0}
