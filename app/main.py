
# from fastapi import FastAPI
# from app.api.health import router as health_router

# app = FastAPI(
#     title="ClarityAI",
#     description="AI-Powered Document Intelligence Assistant",
#     version="0.1.0"
# )

# # Register the health check endpoints.
# app.include_router(health_router)

"""Main FastAPI application for ClarityAI."""

from fastapi import FastAPI, Request
from fastapi.exception_handlers import (
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.conversations import router as conversations_router
from app.api.pdf_preview import router as pdf_preview_router
from app.api.documents import router as documents_router
from app.api.health import router as health_router
from app.api.search import router as search_router
from app.api.document_versions import (
    router as document_versions_router,
)

app = FastAPI(
    title="ClarityAI",
    description="AI-Powered Document Intelligence Assistant",
    version="0.1.0",
)

# Register application endpoints.
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(documents_router)
app.include_router(search_router)
app.include_router(document_versions_router)
app.include_router(chat_router)
app.include_router(conversations_router)
app.include_router(pdf_preview_router)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request,
    exc: RequestValidationError,
):
    """Prevent authentication errors from exposing submitted values."""

    if request.url.path.startswith("/auth/"):
        errors = [
            {
                "loc": error["loc"],
                "msg": error["msg"],
                "type": error["type"],
            }
            for error in exc.errors()
        ]

        return JSONResponse(
            status_code=422,
            content={"detail": errors},
        )

    # Preserve FastAPI's default validation for other endpoints.
    return await request_validation_exception_handler(request, exc)