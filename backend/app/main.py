"""Backend de la recepcionista de IA. Un solo proceso: `uvicorn app.main:app --port 8000` desde `backend/`.

(El agrupador de mensajes y la tarea de recordatorios viven en memoria: no usar --workers.)
"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.admin import router as admin_router
from app.api.v1.interno import router as interno_router
from app.api.v1.webhooks import router as webhooks_router
from app.core.config import settings
from app.services import recordatorios
from app.services.errores import ErrorAPI

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("recepcionista")


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    if not settings.SUPABASE_URL or not settings.SUPABASE_KEY:
        logger.warning("Faltan SUPABASE_URL o SUPABASE_KEY en backend/.env: nada que use la base va a funcionar")
    tarea = asyncio.create_task(recordatorios.bucle()) if settings.RECORDATORIOS_ACTIVOS else None
    yield
    if tarea:
        tarea.cancel()


app = FastAPI(title="Recepcionista API", version="1.0.0", lifespan=ciclo_de_vida)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.lista_cors,
    allow_origin_regex=settings.patron_cors,
    allow_credentials=False,  # El panel manda el JWT en el header, no en cookies
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(ErrorAPI)
async def _error_api(_: Request, e: ErrorAPI):
    return JSONResponse(status_code=e.status, content={"detail": e.detalle})


@app.exception_handler(RequestValidationError)
async def _datos_invalidos(_: Request, e: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": "Faltan datos o no son válidos"})


app.include_router(webhooks_router, prefix="/api/v1/webhooks", tags=["WhatsApp"])
app.include_router(interno_router, prefix="/api/v1/interno", tags=["Interna (voz)"])
app.include_router(admin_router, prefix="/api/v1/admin", tags=["Panel"])


@app.get("/")
def salud():
    return {"estado": "activo", "servicio": "Recepcionista API"}
