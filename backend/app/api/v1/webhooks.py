"""Webhook de la WhatsApp Cloud API (CONTRATOS.md 5.1)."""
import json
import logging

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse

from app.core.config import limpiar_llave, settings
from app.services import atencion_whatsapp, whatsapp_cloud
from app.services.agrupador import AgrupadorMensajes
from app.services.datos import bd

logger = logging.getLogger(__name__)
router = APIRouter()


async def _procesar_lote(clave, eventos: list) -> None:
    phone_number_id, wa_id = clave
    cuenta = await run_in_threadpool(whatsapp_cloud.cuenta_por_phone_number_id, phone_number_id)
    if cuenta:
        await run_in_threadpool(atencion_whatsapp.atender, cuenta, wa_id, eventos)


# Junta los mensajes que el cliente manda seguidos y los atiende como uno solo (vive en memoria: un solo proceso)
agrupador = AgrupadorMensajes(settings.BOT_ESPERA_SEGUNDOS, _procesar_lote)


@router.get("/whatsapp")
def verificar_webhook(
    modo: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    reto: str = Query("", alias="hub.challenge"),
):
    """Meta llama a este GET una vez, al registrar el webhook."""
    esperado = limpiar_llave(settings.WHATSAPP_VERIFY_TOKEN)
    if modo == "subscribe" and esperado and token == esperado:
        return PlainTextResponse(reto)
    raise HTTPException(status_code=403, detail="Token de verificación incorrecto")


@router.post("/whatsapp")
async def recibir_webhook(request: Request, tareas: BackgroundTasks):
    cuerpo = await request.body()
    if not whatsapp_cloud.firma_valida(cuerpo, request.headers.get("X-Hub-Signature-256")):
        logger.warning("Webhook rechazado: firma inválida")
        raise HTTPException(status_code=401, detail="Firma inválida")
    try:
        payload = json.loads(cuerpo)
    except ValueError:
        raise HTTPException(status_code=400, detail="El cuerpo no es JSON válido")
    # Se responde 200 de inmediato; el trabajo sigue en segundo plano para que Meta no reintente
    tareas.add_task(_procesar_payload, payload)
    return {"status": "ok"}


async def _procesar_payload(payload: dict) -> None:
    try:
        for entrada in payload.get("entry") or []:
            for cambio in entrada.get("changes") or []:
                valor = cambio.get("value") or {}
                phone_number_id = (valor.get("metadata") or {}).get("phone_number_id")
                if not phone_number_id or not valor.get("messages"):
                    continue  # Confirmaciones de entrega y lectura, etc.
                await _encolar(str(phone_number_id), valor)
    except Exception:  # noqa: BLE001 - un webhook raro no debe tumbar nada
        logger.exception("Error procesando el webhook de WhatsApp")


async def _encolar(phone_number_id: str, valor: dict) -> None:
    cuenta = await run_in_threadpool(whatsapp_cloud.cuenta_por_phone_number_id, phone_number_id)
    if not cuenta:
        logger.warning("Mensaje para un número que no está en whatsapp_cuentas (o inactivo): %s", phone_number_id)
        return
    nombres = {c.get("wa_id"): (c.get("profile") or {}).get("name") for c in valor.get("contacts") or []}
    for msg in valor.get("messages") or []:
        wa_id = msg.get("from")
        evento = atencion_whatsapp.desde_meta(msg, nombres.get(wa_id))
        if not evento or not wa_id:
            continue
        es_nuevo = await run_in_threadpool(bd().registrar_mensaje_procesado, evento.wa_message_id, cuenta.negocio_id)
        if not es_nuevo:
            logger.info("Mensaje repetido de Meta, se ignora: %s", evento.wa_message_id)
            continue
        agrupador.agregar((phone_number_id, str(wa_id)), evento)
