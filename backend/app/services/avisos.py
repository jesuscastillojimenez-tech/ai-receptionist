"""Textos de confirmación y recordatorio de citas, y envío por WhatsApp a un teléfono de 10 dígitos."""
import logging
from typing import Optional

from app.services import conversaciones, reloj, whatsapp_cloud
from app.services.datos import bd
from app.services.texto import fecha_larga, formato_precio, hora_corta

logger = logging.getLogger(__name__)

NOTA_DEMO = "(Mensaje de demostración)"


def _direccion(negocio: dict) -> str:
    direccion = (negocio.get("direccion") or "").strip()
    referencias = (negocio.get("referencias") or "").strip()
    return f"{direccion}. {referencias}" if direccion and referencias else direccion


def _servicio_de(cita: dict, servicio: Optional[dict]) -> dict:
    return servicio or bd().servicio(cita.get("servicio_id")) or {}


def confirmacion_cita(negocio: dict, cita: dict, servicio: Optional[dict] = None) -> str:
    """Confirmación por WhatsApp: folio, dirección y precio (+ nota de demostración si `es_demo`)."""
    serv = _servicio_de(cita, servicio)
    inicio = reloj.a_fecha(cita["inicio"]).astimezone(reloj.zona(negocio))
    lineas = [
        f"Su cita en {negocio.get('nombre')} quedó agendada ✅",
        "",
        f"Folio: {cita.get('folio')}",
        f"Servicio: {serv.get('nombre') or 'Cita'} para {cita.get('mascota')}",
        f"Día: {fecha_larga(inicio)} a las {hora_corta(inicio)}",
        f"Precio: {formato_precio(serv.get('precio', 0))} MXN",
    ]
    if _direccion(negocio):
        lineas.append(f"Dirección: {_direccion(negocio)}")
    lineas += ["", "Si necesita cancelar o cambiar la hora, responda a este mensaje."]
    if negocio.get("es_demo"):
        lineas += ["", NOTA_DEMO]
    return "\n".join(lineas)


def texto_recordatorio(negocio: dict, cita: dict, servicio: Optional[dict] = None) -> str:
    serv = _servicio_de(cita, servicio)
    inicio = reloj.a_fecha(cita["inicio"]).astimezone(reloj.zona(negocio))
    nombre = (cita.get("nombre_dueno") or "").strip()
    texto = (
        f"Hola{' ' + nombre if nombre else ''}, le recordamos su cita en {negocio.get('nombre')}:\n\n"
        f"{serv.get('nombre') or 'Cita'} para {cita.get('mascota')}\n"
        f"{fecha_larga(inicio).capitalize()} a las {hora_corta(inicio)}\n"
        f"Folio: {cita.get('folio')}\n"
    )
    if _direccion(negocio):
        texto += f"Dirección: {_direccion(negocio)}\n"
    texto += "\nSi necesita cancelar o cambiar la hora, responda a este mensaje."
    if negocio.get("es_demo"):
        texto += f"\n\n{NOTA_DEMO}"
    return texto


def parametros_plantilla(negocio: dict, cita: dict, servicio: Optional[dict] = None) -> list[str]:
    """Variables de la plantilla de recordatorio: {{1}} dueño, {{2}} mascota, {{3}} día, {{4}} hora, {{5}} negocio."""
    serv = _servicio_de(cita, servicio)
    inicio = reloj.a_fecha(cita["inicio"]).astimezone(reloj.zona(negocio))
    return [cita.get("nombre_dueno") or "", cita.get("mascota") or serv.get("nombre") or "", fecha_larga(inicio),
            hora_corta(inicio), negocio.get("nombre") or ""]


def platica_de_telefono(negocio_id: str, telefono: str) -> Optional[dict]:
    return bd().conversacion_whatsapp_por_telefono(negocio_id, telefono) if telefono else None


def enviar_si_hay_ventana(negocio: dict, telefono: str, texto: str) -> bool:
    """Manda un texto libre a la plática de WhatsApp de ese teléfono si el cliente escribió en las últimas 24 h.

    Meta no deja escribir texto libre fuera de esa ventana, y el bot nunca empieza conversaciones.
    """
    conv = platica_de_telefono(negocio["id"], telefono)
    if not conv or not conversaciones.ventana_abierta(conv):
        return False
    cuenta = whatsapp_cloud.cuenta_de_negocio(negocio["id"])
    if not cuenta:
        return False
    wamid = whatsapp_cloud.enviar_texto(cuenta, conv["contacto"], texto)
    if wamid is None:
        return False
    conversaciones.guardar(conv, "asistente", texto, wa_message_id=wamid or None)
    return True
