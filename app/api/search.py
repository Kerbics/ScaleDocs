from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.search_service import hybrid_search

router = APIRouter(tags=["Search"])


class SearchRequest(BaseModel):
    query: str = Field(min_length=1)
    limit: int = Field(default=5, ge=1, le=50)
    document_id: str | None = None


@router.post("/search")
def search_documents(request: SearchRequest):

    try:
        results = hybrid_search(
            query=request.query,
            limit=request.limit,
            document_id=request.document_id
        )

        return {
            "query": request.query,
            "total_results": len(results),
            "results": results
        }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Search failed: {str(e)}"
        )
