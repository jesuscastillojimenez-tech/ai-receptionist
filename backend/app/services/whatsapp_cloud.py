"""Cliente de la WhatsApp Cloud API oficial de Meta (adaptado del commit 3c29f26 de CocinaEnOrden).

Las pruebas cambian el cliente HTTP con `usar_http(httpx.Client(transport=httpx.MockTransport(...)))`.
"""
import hashlib
import hmac
import logging
import threading
import time
from dataclasses import dataclass
from typing import Optional

import httpx

from app.core.config import limpiar_llave, settings
from app.services.datos import bd
from app.services.telefonos import numero_para_enviar

logger = logging.getLogger(__name__)

GRAPH_URL = "https://graph.facebook.com"


@dataclass
class CuentaWhatsApp:
    negocio_id: str
    phone_number_id: str
    access_token: str
    numero_visible: str = ""


def firma_valida(cuerpo: bytes, firma_header: Optional[str]) -> bool:
    """Meta firma cada webhook con HMAC-SHA256 usando la clave secreta de la app."""
    secreto = limpiar_llave(settings.WHATSAPP_APP_SECRET)
    if not secreto:
        return not settings.es_produccion  # Sin secreto solo se acepta en desarrollo
    if not firma_header or not firma_header.startswith("sha256="):
        return False
    esperada = hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperada, firma_header.removeprefix("sha256="))


def _cuenta(fila: Optional[dict], exigir_activa: bool = True) -> Optional[CuentaWhatsApp]:
    if not fila or (exigir_activa and not fila.get("activo")):
        return None
    token = limpiar_llave(fila.get("access_token") or settings.WHATSAPP_ACCESS_TOKEN)
    if not token:
        logger.error("La cuenta de WhatsApp %s no tiene token de acceso", fila.get("phone_number_id"))
        return None
    return CuentaWhatsApp(str(fila["negocio_id"]), str(fila["phone_number_id"]), token, fila.get("numero_visible") or "")


def cuenta_por_phone_number_id(phone_number_id: str) -> Optional[CuentaWhatsApp]:
    return _cuenta(bd().cuenta_por_phone_number_id(phone_number_id))


def cuenta_de_negocio(negocio_id: str) -> Optional[CuentaWhatsApp]:
    return _cuenta(bd().cuenta_de_negocio(negocio_id))


# --- HTTP ---

_http: Optional[httpx.Client] = None
_candado = threading.Lock()


def http() -> httpx.Client:
    global _http
    with _candado:
        if _http is None:
            _http = httpx.Client(timeout=15)
        return _http


def usar_http(cliente: Optional[httpx.Client]) -> None:
    global _http
    _http = cliente


def _url(ruta: str) -> str:
    return f"{GRAPH_URL}/{settings.WHATSAPP_API_VERSION.strip()}/{ruta.lstrip('/')}"


def _headers(cuenta: CuentaWhatsApp) -> dict:
    return {"Authorization": f"Bearer {cuenta.access_token}", "Content-Type": "application/json"}


def _mandar(cuenta: CuentaWhatsApp, payload: dict) -> Optional[str]:
    """POST /messages. Devuelve el id del mensaje (wamid) o None si Meta lo rechazó."""
    try:
        res = http().post(_url(f"{cuenta.phone_number_id}/messages"), json=payload, headers=_headers(cuenta))
    except httpx.HTTPError as e:
        logger.error("No se pudo contactar a Meta: %s", e)
        return None
    if res.status_code >= 400:
        logger.error("Meta rechazó el mensaje (%s): %s", res.status_code, res.text[:500])
        return None
    try:
        return (res.json().get("messages") or [{}])[0].get("id") or ""
    except ValueError:
        return ""


def enviar_texto(cuenta: CuentaWhatsApp, para: str, texto: str) -> Optional[str]:
    """`para` es el wa_id que mandó Meta o un número 52 + 10 dígitos (se aplica la conversión 521 → 52)."""
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": numero_para_enviar(para),
        "type": "text",
        "text": {"preview_url": False, "body": texto[:4096]},
    }
    return _mandar(cuenta, payload)


def enviar_plantilla(cuenta: CuentaWhatsApp, para: str, nombre: str, idioma: str, parametros: list[str]) -> Optional[str]:
    payload = {
        "messaging_product": "whatsapp",
        "to": numero_para_enviar(para),
        "type": "template",
        "template": {
            "name": nombre,
            "language": {"code": idioma},
            "components": [{"type": "body", "parameters": [{"type": "text", "text": str(p)} for p in parametros]}],
        },
    }
    return _mandar(cuenta, payload)


def marcar_leido(cuenta: CuentaWhatsApp, wa_message_id: str, escribiendo: bool = True) -> None:
    """Palomitas azules y, si se pide, el indicador "escribiendo…" (dura hasta que se manda la respuesta)."""
    payload = {"messaging_product": "whatsapp", "status": "read", "message_id": wa_message_id}
    if escribiendo:
        payload["typing_indicator"] = {"type": "text"}
    try:
        http().post(_url(f"{cuenta.phone_number_id}/messages"), json=payload, headers=_headers(cuenta), timeout=10)
    except httpx.HTTPError:
        pass


def descargar_media(cuenta: CuentaWhatsApp, media_id: str) -> Optional[tuple[bytes, str]]:
    """(bytes, mime_type) de un audio o imagen que mandó el cliente."""
    try:
        meta = http().get(_url(media_id), headers=_headers(cuenta))
        meta.raise_for_status()
        info = meta.json()
        archivo = http().get(info["url"], headers={"Authorization": f"Bearer {cuenta.access_token}"}, timeout=30)
        archivo.raise_for_status()
        mime = (info.get("mime_type") or "audio/ogg").split(";")[0].strip()
        return archivo.content, mime
    except (httpx.HTTPError, KeyError, ValueError) as e:
        logger.error("No se pudo descargar el archivo %s: %s", media_id, e)
        return None


_info_cache: dict[str, tuple[float, Optional[dict]]] = {}
INFO_CACHE_SEGUNDOS = 60


def info_numero(cuenta: CuentaWhatsApp) -> Optional[dict]:
    """Datos del número en Meta (sirve para saber si la conexión funciona). None si Meta no respondió."""
    guardado = _info_cache.get(cuenta.phone_number_id)
    if guardado and time.monotonic() - guardado[0] < INFO_CACHE_SEGUNDOS:
        return guardado[1]
    try:
        res = http().get(_url(cuenta.phone_number_id), params={"fields": "display_phone_number,verified_name"},
                         headers=_headers(cuenta), timeout=8)
        res.raise_for_status()
        info = res.json()
    except (httpx.HTTPError, ValueError) as e:
        logger.warning("Meta no respondió al revisar el número: %s", e)
        info = None
    _info_cache[cuenta.phone_number_id] = (time.monotonic(), info)
    return info
