from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, VectorParams, PointStruct, 
    Filter, FieldCondition, MatchValue, 
    FilterSelector, Range
)
from uuid import uuid5, NAMESPACE_URL

from app.core.config import settings

client = QdrantClient(url=settings.QDRANT_URL)

def create_collection() -> None:
    collections = [
        collection.name
        for collection in client.get_collections().collections
    ]

    if settings.QDRANT_COLLECTION not in collections:
        client.create_collection(
            collection_name=settings.QDRANT_COLLECTION,
            vectors_config=VectorParams(
                size=384,
                distance=Distance.COSINE
            )
        )

def store_embeddings(
        document_id: str,
        chunks: list[str],
        embeddings: list[list[float]]
) -> None:
    if len(chunks) != len(embeddings):
        raise ValueError("Chunks and embeddings count mismatch")

    points = []

    for index, (content, embedding) in enumerate(zip(chunks, embeddings)):
        point_id = str(
            uuid5(NAMESPACE_URL, f"{document_id}:{index}")
        )

        points.append(
            PointStruct(
                id=point_id,
                vector=embedding,
                payload={
                    "document_id": document_id,
                    "chunk_index": index,
                    "content": content
                }
            )
        )
    # Store the new/updated vectors first.
    if points:
        client.upsert(
            collection_name=settings.QDRANT_COLLECTION,
            points=points,
            wait=True
        )

    # Delete obsolete vectors belonging to this document.
    client.delete(
        collection_name=settings.QDRANT_COLLECTION,
        points_selector=FilterSelector(
            filter=Filter(
                must=[
                    FieldCondition(
                        key="document_id",
                        match=MatchValue(value=document_id)
                    ),
                    FieldCondition(
                        key="chunk_index",
                        range=Range(gte=len(chunks))
                    )
                ]
            )
        ),
        wait=True
    )
    

def search_similar_chunks(
        query_embedding: list[float],
        limit: int = 5,
        document_id: str | None = None
) -> list[dict]:

    query_filter = None

    if document_id:
        query_filter = Filter(
            must=[
                FieldCondition(
                    key="document_id",
                    match=MatchValue(value=document_id)
                )
            ]
        )

    response = client.query_points(
        collection_name=settings.QDRANT_COLLECTION,
        query=query_embedding,
        query_filter=query_filter,
        limit=limit,
        with_payload=True
    )

    return [
        {
            "document_id": point.payload["document_id"],
            "chunk_index": point.payload["chunk_index"],
            "content": point.payload["content"],
            "score": point.score
        }
        for point in response.points
    ]

def count_document_vectors(document_id: str) -> int:
    response = client.count(
        collection_name=settings.QDRANT_COLLECTION,
        count_filter=Filter(
            must=[
                FieldCondition(
                    key="document_id",
                    match=MatchValue(value=document_id)
                )
            ]
        ),
        exact=True

    )

    return response.count

def delete_document_vectors(document_id: str) -> None:
    client.delete(
        collection_name=settings.QDRANT_COLLECTION,
        points_selector=FilterSelector(
            filter=Filter(
                must=[
                    FieldCondition(
                        key="document_id",
                        match=MatchValue(value=document_id)
                    )
                ]
            )
        ),
        wait=True
    )