"""Knowledge base ingestion endpoints."""
from fastapi import APIRouter, Depends
from api.auth import get_current_user
from api.schemas import IngestRequest, IngestResponse
from retrieval.retriever import ingest_documents

router = APIRouter(prefix="/knowledge", tags=["Knowledge"])


@router.post("/ingest", response_model=IngestResponse)
async def ingest(
    body: IngestRequest,
    user: dict = Depends(get_current_user),
) -> IngestResponse:
    """Ingest documents into the vector knowledge base."""
    count = await ingest_documents(body.documents)
    return IngestResponse(chunks_indexed=count)


@router.get("/stats")
async def stats(user: dict = Depends(get_current_user)) -> dict:
    """Return vector store statistics."""
    from retrieval.vector_store import get_vector_store
    vs = get_vector_store()
    return {"total_chunks": vs.count()}
