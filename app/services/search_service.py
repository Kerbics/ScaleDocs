from sqlalchemy import text

from app.db.database import SessionLocal
from app.models.document import Document

from app.services.embedding_service import generate_embedding
from app.services.vector_service import search_similar_chunks




def keyword_search(
        query: str,
        limit: int = 5,
        document_id: str | None = None
    ) -> list[dict]:
        
        db = SessionLocal()

        try:
            sql = """
                SELECT
                    dc.document_id,
                    dc.chunk_index,
                    dc.content,
                    ts_rank(
                        dc.search_vector,
                        plainto_tsquery('english', :query)
                    ) AS score
                
                FROM document_chunks dc
                JOIN documents d
                    ON d.id = dc.document_id

                WHERE 
                    d.status = 'completed'
                    AND dc.search_vector @@ plainto_tsquery('english', :query)
                """

            params = {
                 "query": query,
                 "limit": limit
            }

            if document_id:
                 sql += " AND dc.document_id = :document_id"
                 params["document_id"] = document_id

            sql += " ORDER BY score DESC LIMIT :limit"

            results = db.execute(
                text(sql), 
                params
            ).mappings().all()

            return [dict(result) for result in results]

        finally:
            db.close()

def filter_completed_documents(results: list[dict]) -> list[dict]:

    if not results:
        return []

    document_ids = {
        result["document_id"]
        for result in results
    }

    db = SessionLocal()

    try:
        completed_ids = {
            str(document_id)
            for document_id, in db.query(Document.id).filter(
                Document.id.in_(document_ids),
                Document.status == "completed"
            ).all()
        }

        return [
            result
            for result in results
            if str(result["document_id"]) in completed_ids
        ]

    finally:
        db.close()
          

def hybrid_search(
        query: str,
        limit: int = 5,
        document_id: str | None = None,
        candidate_limit: int = 10
) -> list[dict]:

    query_embedding = generate_embedding(query)

    semantic_results = search_similar_chunks(
        query_embedding=query_embedding,
        limit=candidate_limit,
        document_id=document_id
    )

    # Remove semantic results belonging to incomplete documents.
    semantic_results = filter_completed_documents(semantic_results)
    
    keyword_results = keyword_search(
        query=query,
        limit=candidate_limit,
        document_id=document_id
    )

    rrf_scores = {}
    chunk_data = {}

    k = 60

    for results in [semantic_results, keyword_results]:
        for rank, result in enumerate(results, start=1):
            key = (result["document_id"], result["chunk_index"])

            rrf_scores[key] = rrf_scores.get(key, 0) + 1 / (k + rank)
            chunk_data[key] = result

    ranked_results = sorted(
        rrf_scores.items(),
        key=lambda item: item[1],
        reverse=True
    )

    return [
        {
            **chunk_data[key],
            "rrf_score": score
        }
        for key, score in ranked_results[:limit]
    ]