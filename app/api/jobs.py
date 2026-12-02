from fastapi import APIRouter

router = APIRouter()

@router.get("/jobs/health")
def jobs_health():
    return {"status": "jobs router ready"}