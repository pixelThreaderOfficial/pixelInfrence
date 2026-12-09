"""FastAPI application entrypoint."""

from fastapi import FastAPI

from gateway.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI gateway application."""
    resolved_settings = settings or get_settings()
    application = FastAPI(title="LLM Inference Gateway", version="0.1.0")
    application.state.settings = resolved_settings

    @application.get("/health")
    def health() -> dict[str, object]:
        return {
            "status": "ok",
            "providers": {
                "groq": {"active": 0, "cooldown": 0},
                "gemini": {"active": 0, "cooldown": 0},
                "nvidia": {"active": 0, "cooldown": 0},
            },
        }

    return application


app = create_app()
