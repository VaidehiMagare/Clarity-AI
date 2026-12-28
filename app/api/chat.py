"""Authenticated RAG-based document question answering."""

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Response,
    status,
)
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models import User
from app.providers.embeddings import (
    EmbeddingProvider,
    get_embedding_provider,
)
from app.providers.llm import (
    LLMError,
    LLMProvider,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
    get_llm_provider,
)
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
)
from app.services.conversations import check_history, save_turn
from app.services.embeddings import EmbeddingError
from app.services.followup import contextual_query
from app.services.rag import generate_rag_answer
from app.services.streaming import stream_answer

from app.api.rate_limit import limit_chat

router = APIRouter(
    prefix="/chat",
    tags=["Chat"],
)


@router.post(
    "",
    response_model=ChatResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(limit_chat)],
    responses={
        429: {"description": "Chat rate limit exceeded"},
    },
)

async def chat_with_documents(
    request: ChatRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    embedding_provider: EmbeddingProvider = Depends(
        get_embedding_provider
    ),
    llm_provider: LLMProvider = Depends(
        get_llm_provider
    ),
) -> ChatResponse:
    """Answer a question using the user's authorized documents."""
    await check_history(db, current_user.id, request)

    try:
        result = await generate_rag_answer(
            db=db,
            user_id=current_user.id,
            query=await contextual_query(db, current_user.id, request, llm_provider),
            document_ids=request.document_ids,
            mode=request.mode,
            as_of=request.as_of,
            comparison_start=request.comparison_start,
            comparison_end=request.comparison_end,
            embedding_provider=embedding_provider,
            llm_provider=llm_provider,
            **({"read_selected": True} if request.read_selected else {}),
        )

    except EmbeddingError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to process the question at this time.",
        ) from exc

    except LLMTimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="The answer generation service timed out.",
        ) from exc

    except LLMRateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The answer generation service is busy. Try again later.",
            headers={"Retry-After": str(exc.retry_after)} if exc.retry_after else None,
        ) from exc

    except LLMResponseError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The answer generation service returned an invalid response.",
        ) from exc

    except LLMError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The answer generation service is temporarily unavailable.",
        ) from exc

    # Prevent caching of private questions and document answers.
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"

    answer = ChatResponse.model_validate(result)
    await save_turn(db, current_user.id, request, answer)
    return answer



@router.post(
    "/stream",
    response_class=StreamingResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(limit_chat)],
    responses={
        200: {
            "description": "Streaming document answer",
            "content": {
                "text/event-stream": {
                    "schema": {
                        "type": "string",
                    }
                }
            },
        },
        429: {
            "description": "Chat rate limit exceeded",
        },
    },
)
async def stream_chat_with_documents(
    request: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    embedding_provider: EmbeddingProvider = Depends(
        get_embedding_provider
    ),
    llm_provider: LLMProvider = Depends(
        get_llm_provider
    ),
) -> StreamingResponse:
    """Stream a grounded answer using authorized documents."""

    user_id = current_user.id
    await check_history(db, user_id, request)

    async def generate():
        """Reuse the existing version-aware RAG pipeline."""

        result = await generate_rag_answer(
            db=db,
            user_id=user_id,
            query=await contextual_query(db, user_id, request, llm_provider),
            document_ids=request.document_ids,
            mode=request.mode,
            as_of=request.as_of,
            comparison_start=request.comparison_start,
            comparison_end=request.comparison_end,
            embedding_provider=embedding_provider,
            llm_provider=llm_provider,
            **({"read_selected": True} if request.read_selected else {}),
        )

        await save_turn(db, user_id, request, ChatResponse.model_validate(result))
        return result

    return StreamingResponse(
        stream_answer(generate),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store, no-transform",
            "X-Accel-Buffering": "no",
            "Pragma": "no-cache",
        },
    )