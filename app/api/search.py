"""Authenticated semantic search endpoints for ClarityAI."""

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Response,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models import User
from app.providers.embeddings import (
    EmbeddingProvider,
    get_embedding_provider,
)
from app.schemas.search import (
    SearchRequest,
    SearchResponse,
    SearchResult,
)
from app.services.embeddings import EmbeddingError
from app.services.retrieval import retrieve_chunks

from app.api.rate_limit import limit_search


router = APIRouter(
    prefix="/search",
    tags=["Semantic Search"],
)


@router.post(
    "",
    response_model=SearchResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(limit_search)],
    responses={
        429: {"description": "Search rate limit exceeded"},
    },
)

async def search_documents(
    search_data: SearchRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    provider: EmbeddingProvider = Depends(
        get_embedding_provider
    ),
) -> SearchResponse:
    """Search the authenticated user's processed PDF documents."""

    try:
        # Retrieve passages using the authenticated identity.
        chunks = await retrieve_chunks(
            db=db,
            user_id=current_user.id,
            query=search_data.query,
            document_ids=search_data.document_ids,
            limit=search_data.limit,
            provider=provider,
        )

    except EmbeddingError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to generate the search embedding.",
        ) from exc

    # Convert internal retrieval objects into public API responses.
    results = [
        SearchResult.model_validate(chunk)
        for chunk in chunks
    ]

    # Search responses may contain confidential document content.
    response.headers["Cache-Control"] = "no-store"

    return SearchResponse(
        query=search_data.query,
        total_results=len(results),
        results=results,
    )