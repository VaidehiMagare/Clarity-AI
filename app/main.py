
from fastapi import FastAPI
from app.api.health import router as health_router

app = FastAPI(
    title="ClarityAI",
    description="AI-Powered Document Intelligence Assistant",
    version="0.1.0"
)

# Register the health check endpoints.
app.include_router(health_router)
