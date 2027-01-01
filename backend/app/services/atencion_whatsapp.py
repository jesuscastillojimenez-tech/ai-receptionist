"""Atiende un grupo de mensajes de WhatsApp de un cliente (ya juntados por el agrupador).

Orden: guardar SIEMPRE los mensajes → ¿el bot contesta? (bot_activo y estado BOT) → palomitas y "escribiendo…" →
urgencia / foto / audio / cerebro → mandar en burbujas → guardar lo que sí se mandó.
"""
import logging
from dataclasses import dataclass
from typing import Optional

from app.services import conversaciones, ia, recepcionista, whatsapp_cloud
from app.services.datos import bd
from app.services.texto import partir_en_burbujas
from app.services.whatsapp_cloud import CuentaWhatsApp

logger = logging.getLogger(__name__)

NO_VE_FOTOS = "Una disculpa, no puedo ver fotos. ¿Me podría escribir qué necesita, por favor?"
NO_OYE_AUDIOS = "Una disculpa, por aquí no puedo escuchar notas de voz. ¿Me lo podría escribir, por favor?"
AUDIO_NO_SE_ENTENDIO = "Una disculpa, no alcancé a entender su nota de voz. ¿Me la repite o me lo escribe, por favor?"
SOLO_TEXTO = "Por ahora solo puedo leer mensajes de texto. ¿Me escribe qué necesita, por favor?"

_DESCRIPCION_TIPO = {"video": "Video", "document": "Archivo", "location": "Ubicación", "contacts": "Contacto",
                     "sticker": "Sticker"}


@dataclass
class MensajeEntrante:
    wa_message_id: str
    tipo: str                       # Tipo de Meta: text, audio, image, interactive, button, sticker, video…
    texto: Optional[str] = None
    media_id: Optional[str] = None
    nombre_perfil: Optional[str] = None


def desde_meta(msg: dict, nombre_perfil: Optional[str]) -> Optional[MensajeEntrante]:
    wa_id, tipo = msg.get("id"), msg.get("type") or "unsupported"
    if not wa_id or tipo == "reaction":
        return None
    evento = MensajeEntrante(wa_message_id=wa_id, tipo=tipo, nombre_perfil=nombre_perfil)
    if tipo == "text":
        evento.texto = (msg.get("text") or {}).get("body")
    elif tipo == "audio":
        evento.media_id = (msg.get("audio") or {}).get("id")
    elif tipo == "image":
        evento.media_id = (msg.get("image") or {}).get("id")
        evento.texto = (msg.get("image") or {}).get("caption")
    elif tipo in ("video", "document"):
        evento.texto = (msg.get(tipo) or {}).get("caption")
    elif tipo == "interactive":
        interactivo = msg.get("interactive") or {}
        evento.texto = (interactivo.get("button_reply") or interactivo.get("list_reply") or {}).get("title")
    elif tipo == "button":
        evento.texto = (msg.get("button") or {}).get("text")
    return evento


def _transcribir(cuenta: CuentaWhatsApp, negocio_id: str, media_id: Optional[str]) -> Optional[str]:
    if not media_id:
        return None
    archivo = whatsapp_cloud.descargar_media(cuenta, media_id)
    if not archivo:
        return None
    try:
        return ia.proveedor().transcribir(archivo[0], archivo[1], recepcionista.anotar_uso(negocio_id, "transcripcion"))
    except Exception as e:  # noqa: BLE001 - sin transcripción se pide que lo escriba
        logger.warning("No se pudo transcribir la nota de voz: %s", e)
        return None


def enviar_y_guardar(cuenta: CuentaWhatsApp, conv: dict, texto: str, partir: bool = True) -> bool:
    """Manda el texto (en burbujas si es largo) y guarda cada burbuja enviada como mensaje del asistente."""
    for burbuja in (partir_en_burbujas(texto) if partir else [texto.strip()]):
        wamid = whatsapp_cloud.enviar_texto(cuenta, conv["contacto"], burbuja)
        if wamid is None:
            conversaciones.guardar(conv, "sistema", "No se pudo enviar la respuesta por WhatsApp.")
            return False
        conversaciones.guardar(conv, "asistente", burbuja, wa_message_id=wamid or None)
    return True


def atender(cuenta: CuentaWhatsApp, wa_id: str, eventos: list[MensajeEntrante]) -> None:
    negocio = bd().negocio(cuenta.negocio_id)
    if not negocio or not eventos:
        return
    nombre = next((e.nombre_perfil for e in reversed(eventos) if e.nombre_perfil), None)
    conv = conversaciones.de_whatsapp(negocio["id"], wa_id, nombre)
    contesta = bool(negocio.get("bot_activo")) and conv.get("estado") == conversaciones.BOT
    puede_oir = contesta and ia.proveedor().puede_oir

    textos: list[str] = []
    hubo = {"foto": False, "audio_no_oido": False, "audio_no_entendido": False, "otro": False}
    for e in eventos:
        texto_cliente = (e.texto or "").strip()
        if e.tipo in ("text", "interactive", "button"):
            tipo, guardado = "texto", texto_cliente
        elif e.tipo == "audio":
            tipo = "audio"
            transcripcion = _transcribir(cuenta, negocio["id"], e.media_id) if puede_oir else None
            if transcripcion:
                guardado = texto_cliente = transcripcion
            else:
                guardado = "[Nota de voz]"
                hubo["audio_no_entendido" if puede_oir else "audio_no_oido"] = True
        elif e.tipo == "image":
            tipo, guardado = "imagen", f"[Foto] {texto_cliente}".strip()
            hubo["foto"] = True
        else:
            tipo = "otro"
            guardado = f"[{_DESCRIPCION_TIPO.get(e.tipo, 'Mensaje no compatible')}] {texto_cliente}".strip()
            if e.tipo != "sticker":
                hubo["otro"] = True
        conversaciones.guardar(conv, "cliente", guardado or "[Mensaje vacío]", tipo=tipo, wa_message_id=e.wa_message_id)
        if texto_cliente:
            textos.append(texto_cliente)

    if not contesta:
        logger.info("La recepcionista no contesta en %s (estado %s, bot_activo=%s)", conv["id"], conv.get("estado"),
                    negocio.get("bot_activo"))
        return

    whatsapp_cloud.marcar_leido(cuenta, eventos[-1].wa_message_id, escribiendo=True)
    texto = "\n".join(textos).strip()

    if not texto:  # Solo fotos, audios o archivos que no se pueden leer: respuesta fija sin IA
        if hubo["foto"]:
            enviar_y_guardar(cuenta, conv, NO_VE_FOTOS)
        elif hubo["audio_no_oido"]:
            enviar_y_guardar(cuenta, conv, NO_OYE_AUDIOS)
        elif hubo["audio_no_entendido"]:
            enviar_y_guardar(cuenta, conv, AUDIO_NO_SE_ENTENDIO)
        elif hubo["otro"]:
            enviar_y_guardar(cuenta, conv, SOLO_TEXTO)
        return  # Un sticker solo no necesita respuesta

    avisos = []
    if hubo["foto"]:
        avisos.append("El cliente también mandó una foto que no puedes ver: dile con amabilidad que no puedes ver fotos.")
    if hubo["audio_no_oido"] or hubo["audio_no_entendido"]:
        avisos.append("El cliente también mandó una nota de voz que no pudiste escuchar: pídele que la escriba.")

    respuesta = recepcionista.responder(negocio, conv, "whatsapp", texto, " ".join(avisos))

    if not respuesta.urgencia:
        # Mientras la IA pensaba, alguien pudo tomar el chat desde el panel: entonces ya no se manda nada
        actual = conversaciones.releer(conv)
        if actual.get("estado") != conversaciones.BOT:
            logger.info("La plática %s cambió a %s mientras la IA pensaba: no se manda la respuesta",
                        conv["id"], actual.get("estado"))
            return
    if enviar_y_guardar(cuenta, conv, respuesta.texto, partir=not respuesta.urgencia):
        for confirmacion in respuesta.confirmaciones:
            if not enviar_y_guardar(cuenta, conv, confirmacion, partir=False):
                break
    if respuesta.aviso_sistema:
        conversaciones.guardar(conv, "sistema", respuesta.aviso_sistema)
