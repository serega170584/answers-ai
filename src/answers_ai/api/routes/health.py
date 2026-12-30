from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from answers_ai.api.dependencies import get_readiness_check
from answers_ai.domain.ports import ReadinessCheck

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, str]:
    """Liveness: процесс жив. Внешние системы не опрашиваются."""
    return {"status": "ok"}


@router.get("/ready")
async def ready(
    readiness: Annotated[ReadinessCheck, Depends(get_readiness_check)],
) -> JSONResponse:
    """Readiness: модель доступна. Langfuse в проверку намеренно не входит."""
    result = await readiness.check()
    if result.ready:
        return JSONResponse(status_code=200, content={"status": "ready"})
    # В теле только код причины, без адреса Ollama и текстов исключений.
    return JSONResponse(status_code=503, content={"status": "not_ready", "reason": result.reason})
