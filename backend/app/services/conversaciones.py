"""Conversaciones y mensajes (CONTRATOS.md 3.1 y 6.3)."""
import logging
import secrets
from datetime import timedelta
from typing import Optional

from app.services import reloj
from app.services.datos import bd
from app.services.telefonos import telefono_10

logger = logging.getLogger(__name__)

BOT, HUMANO, URGENCIA, CERRADA = "BOT", "HUMANO", "URGENCIA", "CERRADA"
VENTANA_META = timedelta(hours=24)


def nueva(negocio_id: str, canal: str) -> dict:
    """Conversación de llamada o de prueba: contacto `llamada-<8 hex>` / `prueba-<8 hex>`."""
    return bd().crear_conversacion({
        "negocio_id": negocio_id,
        "canal": canal,
        "contacto": f"{canal}-{secrets.token_hex(4)}",
        "estado": BOT,
    })


def de_whatsapp(negocio_id: str, wa_id: str, nombre_perfil: Optional[str]) -> dict:
    """La plática de ese número (una por número y negocio); la crea si no existe."""
    datos = bd()
    conv = datos.conversacion_whatsapp(negocio_id, wa_id)
    if conv is None:
        fila = {"negocio_id": negocio_id, "canal": "whatsapp", "contacto": wa_id, "estado": BOT,
                "nombre_contacto": (nombre_perfil or "").strip(), "telefono": telefono_10(wa_id) or ""}
        try:
            conv = datos.crear_conversacion(fila)
        except Exception:  # noqa: BLE001 - otra petición la creó al mismo tiempo (índice único)
            conv = datos.conversacion_whatsapp(negocio_id, wa_id)
            if conv is None:
                raise
        return conv
    cambios = {}
    if nombre_perfil and nombre_perfil.strip() and nombre_perfil.strip() != conv.get("nombre_contacto"):
        cambios["nombre_contacto"] = nombre_perfil.strip()
    if not conv.get("telefono") and telefono_10(wa_id):
        cambios["telefono"] = telefono_10(wa_id)
    if cambios:
        conv = datos.actualizar_conversacion(conv["id"], cambios) or {**conv, **cambios}
    return conv


def guardar(conv: dict, rol: str, texto: str, tipo: str = "texto", wa_message_id: Optional[str] = None) -> dict:
    """Guarda un mensaje (rol: cliente | asistente | humano | sistema). El trigger actualiza la conversación."""
    fila = {"negocio_id": conv["negocio_id"], "conversacion_id": conv["id"], "rol": rol, "texto": texto or "",
            "tipo": tipo}
    if wa_message_id:
        fila["wa_message_id"] = wa_message_id
    return bd().guardar_mensaje(fila)


def cambiar(conv: dict, **cambios) -> dict:
    nueva_fila = bd().actualizar_conversacion(conv["id"], cambios)
    return nueva_fila or {**conv, **cambios}


def releer(conv: dict) -> dict:
    return bd().conversacion(conv["id"]) or conv


def ventana_abierta(conv: Optional[dict]) -> bool:
    """True si el cliente escribió en las últimas 24 horas (Meta solo deja mandar texto libre así)."""
    ultimo = reloj.a_fecha((conv or {}).get("ultimo_mensaje_cliente_en"))
    return bool(ultimo) and reloj.ahora() - ultimo < VENTANA_META


def completar_datos_contacto(conv: dict, nombre: str = "", telefono: str = "") -> dict:
    """Llena nombre y teléfono de la conversación si aún no los tiene (los dicta la persona en la llamada)."""
    cambios = {}
    if nombre and not conv.get("nombre_contacto"):
        cambios["nombre_contacto"] = nombre.strip()
    tel = telefono_10(telefono) if telefono else None
    if tel and not conv.get("telefono"):
        cambios["telefono"] = tel
    return cambiar(conv, **cambios) if cambios else conv
