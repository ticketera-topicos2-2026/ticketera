"""Router of the health endpoint (spec platform/service-health)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from recommendation.api.adapters import ServiceAdapters, get_adapters
from recommendation.application.health import check_health

SERVICE_NAME = "recommendation"

router = APIRouter()


# One route per method, so each gets its own OpenAPI operation id (health_health_get, health_health_head).
# An async route: the index store is asynchronous, and the check bounds its own wait (SR-07).
@router.get("/health")
@router.head("/health")
async def health(adapters: Annotated[ServiceAdapters, Depends(get_adapters)]) -> JSONResponse:
    """Reports the service status and whether the embedded index can be read; needs no credentials."""
    report = await check_health(SERVICE_NAME, adapters.index_store)
    return JSONResponse(
        status_code=200 if report.is_healthy else 503,
        content={"status": report.status, "service": report.service, "database": report.database},
    )
