"""Recordatorios de cita (CONTRATOS.md 6.4). Única excepción a "el bot nunca inicia conversaciones".

Cada 10 minutos se buscan citas AGENDADA sin recordatorio que:
- empiezan en 2 a 24 horas, y
- se agendaron con más de 24 horas de anticipación.
Ventana de 24 h abierta → texto libre. Cerrada → plantilla WHATSAPP_PLANTILLA_RECORDATORIO; si está vacía, no se manda.
"""
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Optional

from fastapi.concurrency import run_in_threadpool

from app.core.config import settings
from app.services import avisos, conversaciones, reloj, whatsapp_cloud
from app.services.datos import bd
from app.services.telefonos import numero_de_telefono_10

logger = logging.getLogger(__name__)

ENVIADO, NO_AGENDADA, SIN_VENTANA, SIN_WHATSAPP, FALLO = "ENVIADO", "NO_AGENDADA", "SIN_VENTANA", "SIN_WHATSAPP", "FALLO"
CADA_SEGUNDOS = 600
MINIMO_ANTES = timedelta(hours=2)
MAXIMO_ANTES = timedelta(hours=24)
ANTICIPACION_MINIMA = timedelta(hours=24)

_ya_anotadas: set[str] = set()  # Citas que no se pudieron recordar (para no llenar el registro cada 10 minutos)


def seleccionar(citas: list[dict], ahora: datetime) -> list[dict]:
    elegidas = []
    for c in citas:
        inicio, creada = reloj.a_fecha(c.get("inicio")), reloj.a_fecha(c.get("created_at"))
        if c.get("estado") != "AGENDADA" or c.get("recordatorio_enviado_en") or not inicio or not creada:
            continue
        if MINIMO_ANTES <= inicio - ahora <= MAXIMO_ANTES and inicio - creada > ANTICIPACION_MINIMA:
            elegidas.append(c)
    return elegidas


def _platica(cita: dict) -> Optional[dict]:
    if cita.get("conversacion_id"):
        conv = bd().conversacion(cita["conversacion_id"])
        if conv and conv.get("canal") == "whatsapp":
            return conv
    return avisos.platica_de_telefono(cita["negocio_id"], cita.get("telefono") or "")


def enviar(cita: dict, negocio: Optional[dict] = None) -> str:
    """Manda el recordatorio de una cita en este momento. Devuelve ENVIADO o el motivo por el que no se mandó."""
    if cita.get("estado") != "AGENDADA":
        return NO_AGENDADA
    negocio = negocio or bd().negocio(cita["negocio_id"])
    cuenta = whatsapp_cloud.cuenta_de_negocio(cita["negocio_id"])
    if not negocio or not cuenta:
        return SIN_WHATSAPP
    conv = _platica(cita)
    texto = avisos.texto_recordatorio(negocio, cita)
    plantilla = settings.WHATSAPP_PLANTILLA_RECORDATORIO.strip()

    if conv and conversaciones.ventana_abierta(conv):
        wamid = whatsapp_cloud.enviar_texto(cuenta, conv["contacto"], texto)
        guardado = texto
    elif plantilla:
        para = conv["contacto"] if conv else numero_de_telefono_10(cita.get("telefono") or "")
        if not para:
            return FALLO
        wamid = whatsapp_cloud.enviar_plantilla(cuenta, para, plantilla, settings.WHATSAPP_PLANTILLA_IDIOMA.strip(),
                                                avisos.parametros_plantilla(negocio, cita))
        guardado = f"(Recordatorio con la plantilla {plantilla}) {texto}"
    else:
        return SIN_VENTANA

    if wamid is None:
        return FALLO
    if conv:
        conversaciones.guardar(conv, "asistente", guardado, wa_message_id=wamid or None)
    bd().actualizar_cita(cita["id"], {"recordatorio_enviado_en": reloj.iso(reloj.ahora())})
    return ENVIADO


def revisar() -> int:
    """Una pasada: manda los recordatorios que tocan. Devuelve cuántos se mandaron."""
    ahora = reloj.ahora()
    citas = bd().citas_sin_recordatorio(reloj.iso(ahora + MINIMO_ANTES), reloj.iso(ahora + MAXIMO_ANTES))
    negocios: dict[str, Optional[dict]] = {}
    enviados = 0
    for cita in seleccionar(citas, ahora):
        nid = cita["negocio_id"]
        if nid not in negocios:
            negocios[nid] = bd().negocio(nid)
        negocio = negocios[nid]
        if not negocio or not negocio.get("bot_activo"):
            continue
        resultado = enviar(cita, negocio)
        if resultado == ENVIADO:
            enviados += 1
            logger.info("Recordatorio enviado: cita %s", cita.get("folio"))
        elif cita["id"] not in _ya_anotadas:
            _ya_anotadas.add(cita["id"])
            motivo = {SIN_VENTANA: "pasaron más de 24 h desde el último mensaje del cliente y no hay plantilla",
                      SIN_WHATSAPP: "el negocio no tiene WhatsApp conectado",
                      FALLO: "Meta no aceptó el mensaje"}.get(resultado, resultado)
            logger.warning("No se mandó el recordatorio de la cita %s: %s", cita.get("folio"), motivo)
    return enviados


async def bucle() -> None:
    await asyncio.sleep(30)  # Deja que el servidor termine de encender
    while True:
        try:
            await run_in_threadpool(revisar)
        except Exception:  # noqa: BLE001 - el bucle nunca se detiene por una falla
            logger.exception("Falló la revisión de recordatorios")
        await asyncio.sleep(CADA_SEGUNDOS)
