"""API interna para el servicio de voz (CONTRATOS.md 5.2 y 5.2.1). Exige `X-Clave-Interna`."""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator

from app.core.auth import clave_interna
from app.services import llamadas

router = APIRouter(dependencies=[Depends(clave_interna)])


class LlamadaNueva(BaseModel):
    negocio_id: str


class Turno(BaseModel):
    texto: str

    @field_validator("texto")
    @classmethod
    def _no_vacio(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            raise ValueError("vacío")
        return v[:2000]


@router.post("/llamadas")
def iniciar_llamada(cuerpo: LlamadaNueva):
    return llamadas.iniciar(cuerpo.negocio_id.strip())


@router.post("/llamadas/{conversacion_id}/turno")
def turno(conversacion_id: str, cuerpo: Turno):
    return llamadas.turno(conversacion_id, cuerpo.texto)


@router.post("/llamadas/{conversacion_id}/terminar")
def terminar(conversacion_id: str):
    return llamadas.terminar(conversacion_id)


# --- Gemini Live (CONTRATOS.md 5.2.1) ---

class MensajeLive(Turno):
    rol: Literal["cliente", "asistente"]


class HerramientaLive(BaseModel):
    nombre: str = Field(min_length=1, max_length=64)
    args: dict = Field(default_factory=dict)


class UsoLive(BaseModel):
    modelo: str = Field(min_length=1, max_length=80)
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo_usd: float = 0.0


@router.post("/llamadas/{conversacion_id}/live")
def preparar_live(conversacion_id: str):
    return llamadas.preparar_live(conversacion_id)


@router.post("/llamadas/{conversacion_id}/live/mensaje")
def mensaje_live(conversacion_id: str, cuerpo: MensajeLive):
    return llamadas.mensaje_live(conversacion_id, cuerpo.rol, cuerpo.texto)


@router.post("/llamadas/{conversacion_id}/live/herramienta")
def herramienta_live(conversacion_id: str, cuerpo: HerramientaLive):
    return llamadas.herramienta_live(conversacion_id, cuerpo.nombre, cuerpo.args)


@router.post("/llamadas/{conversacion_id}/live/uso")
def uso_live(conversacion_id: str, cuerpo: UsoLive):
    return llamadas.uso_live(conversacion_id, cuerpo.modelo, cuerpo.tokens_entrada, cuerpo.tokens_salida,
                             cuerpo.costo_usd)
