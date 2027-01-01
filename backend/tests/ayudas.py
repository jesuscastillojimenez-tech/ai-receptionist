"""Ayudas para armar webhooks de Meta y conversaciones en las pruebas."""
import hashlib
import hmac
import json
from typing import Optional

from app.services import atencion_whatsapp, whatsapp_cloud
from tests.falsos import PHONE_NUMBER_ID

SECRETO = "secreto-de-la-app"
WA_ID = "5215512345678"          # Como lo manda Meta
NUMERO_ENVIO = "525512345678"    # Como se le contesta (sin el 1)
URL_WEBHOOK = "/api/v1/webhooks/whatsapp"


def mensaje_meta(texto: Optional[str] = "Hola", msg_id: str = "wamid.cliente1", wa_id: str = WA_ID,
                 tipo: str = "text", extra: Optional[dict] = None) -> dict:
    msg = {"from": wa_id, "id": msg_id, "timestamp": "1764604800", "type": tipo}
    if tipo == "text":
        msg["text"] = {"body": texto}
    if extra:
        msg.update(extra)
    return msg


def webhook(*mensajes: dict, phone_number_id: str = PHONE_NUMBER_ID, nombre: str = "Ana López") -> dict:
    wa_ids = {m["from"] for m in mensajes}
    return {
        "object": "whatsapp_business_account",
        "entry": [{"id": "WABA", "changes": [{"field": "messages", "value": {
            "messaging_product": "whatsapp",
            "metadata": {"display_phone_number": "15550000000", "phone_number_id": phone_number_id},
            "contacts": [{"profile": {"name": nombre}, "wa_id": w} for w in wa_ids],
            "messages": list(mensajes),
        }}]}],
    }


def firmar(cuerpo: bytes, secreto: str = SECRETO) -> str:
    return "sha256=" + hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()


def publicar(cliente, payload: dict, firma: Optional[str] = "auto"):
    cuerpo = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if firma == "auto":
        headers["X-Hub-Signature-256"] = firmar(cuerpo)
    elif firma:
        headers["X-Hub-Signature-256"] = firma
    return cliente.post(URL_WEBHOOK, content=cuerpo, headers=headers)


def cuenta():
    return whatsapp_cloud.cuenta_por_phone_number_id(PHONE_NUMBER_ID)


_n = [0]


def escribir(texto: Optional[str], tipo: str = "text", media_id: Optional[str] = None, wa_id: str = WA_ID):
    """Atiende directo (sin agrupador) un mensaje del cliente, como lo haría el webhook."""
    _n[0] += 1
    evento = atencion_whatsapp.MensajeEntrante(wa_message_id=f"wamid.directo{_n[0]}", tipo=tipo, texto=texto,
                                               media_id=media_id, nombre_perfil="Ana López")
    atencion_whatsapp.atender(cuenta(), wa_id, [evento])
    return evento
