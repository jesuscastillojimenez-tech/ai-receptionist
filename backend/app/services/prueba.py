"""Chat de prueba del panel (CONTRATOS.md 5.3, `/admin/probar`): el mismo cerebro que WhatsApp, canal `prueba`."""
import threading
from collections import defaultdict
from typing import Optional

from app.services import conversaciones, recepcionista
from app.services.datos import bd, es_uuid
from app.services.errores import ErrorAPI

_candados: dict[str, threading.Lock] = defaultdict(threading.Lock)

CALLADA = ("(La recepcionista ya no contesta en esta prueba porque está en {estado}. Use \"Devolver al bot\" "
           "o empiece una prueba nueva.)")


def _prueba_del_negocio(negocio: dict, conversacion_id: str) -> dict:
    conv = bd().conversacion(conversacion_id) if es_uuid(conversacion_id) else None
    if not conv:
        raise ErrorAPI(404, "No existe la conversación")
    if conv["negocio_id"] != negocio["id"]:
        raise ErrorAPI(403, "Esa conversación es de otro negocio")
    if conv.get("canal") != "prueba":
        raise ErrorAPI(400, "Esa conversación no es una prueba")
    return conv


def _negocio(negocio_id: str) -> dict:
    negocio = bd().negocio(negocio_id)
    if not negocio:
        raise ErrorAPI(403, "Usuario sin negocio asignado")
    return negocio


def terminar(negocio_id: str, conversacion_id: str) -> dict:
    """Cierra una prueba y cancela sus citas de prueba para que no ocupen horarios reales (CONTRATOS.md 8.2)."""
    conv = _prueba_del_negocio(_negocio(negocio_id), conversacion_id)
    with _candados[conv["id"]]:
        canceladas = 0
        for cita in bd().citas_de_conversacion(conv["id"]):
            if cita.get("origen") == "prueba" and cita.get("estado") == "AGENDADA":
                bd().actualizar_cita(cita["id"], {"estado": "CANCELADA"})
                canceladas += 1
        if conversaciones.releer(conv).get("estado") != conversaciones.CERRADA:
            conversaciones.cambiar(conv, estado=conversaciones.CERRADA)
    return {"ok": True, "citas_canceladas": canceladas}


def probar(negocio_id: str, texto: str, conversacion_id: Optional[str]) -> dict:
    negocio = _negocio(negocio_id)
    if conversacion_id:
        conv = _prueba_del_negocio(negocio, conversacion_id)
    else:
        conv = conversaciones.nueva(negocio["id"], "prueba")

    with _candados[conv["id"]]:
        conv = conversaciones.releer(conv)
        estado = conv.get("estado")
        if estado == conversaciones.CERRADA:
            raise ErrorAPI(409, "Esta prueba ya terminó; empiece una nueva")
        conversaciones.guardar(conv, "cliente", texto)
        if estado in (conversaciones.HUMANO, conversaciones.URGENCIA):
            aviso = CALLADA.format(estado="urgencia" if estado == conversaciones.URGENCIA else "manos de una persona")
            return {"conversacion_id": conv["id"], "respuesta": aviso, "accion": recepcionista.SEGUIR}

        r = recepcionista.responder(negocio, conv, "prueba", texto)
        conversaciones.guardar(conv, "asistente", r.texto)
        for confirmacion in r.confirmaciones:
            conversaciones.guardar(conv, "asistente", confirmacion)
        if r.aviso_sistema:
            conversaciones.guardar(conv, "sistema", r.aviso_sistema)
        respuesta = "\n\n".join([r.texto, *r.confirmaciones])
        return {"conversacion_id": conv["id"], "respuesta": respuesta, "accion": r.accion}
