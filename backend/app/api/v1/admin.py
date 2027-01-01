"""Acciones del panel (CONTRATOS.md 5.3). Exige el access_token de Supabase y solo toca cosas del negocio del usuario."""
from datetime import datetime, time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator

from app.core.auth import Usuario, usuario_del_panel
from app.services import conversaciones, ia, prueba, recordatorios, reloj, whatsapp_cloud
from app.services.datos import bd, es_uuid

router = APIRouter()

VENTANA_CERRADA = ("Pasaron más de 24 horas desde su último mensaje; WhatsApp no deja escribirle hasta que él vuelva "
                   "a escribir")


class Texto(BaseModel):
    texto: str

    @field_validator("texto")
    @classmethod
    def _no_vacio(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            raise ValueError("vacío")
        return v[:4000]


class Probar(Texto):
    conversacion_id: Optional[str] = None


def _conversacion(conversacion_id: str, usuario: Usuario) -> dict:
    conv = bd().conversacion(conversacion_id) if es_uuid(conversacion_id) else None
    if not conv:
        raise HTTPException(status_code=404, detail="No existe la conversación")
    if str(conv["negocio_id"]) != usuario.negocio_id:
        raise HTTPException(status_code=403, detail="Esa conversación es de otro negocio")
    return conv


def _quien(usuario: Usuario) -> str:
    return usuario.nombre.strip() or "Alguien del equipo"


@router.get("/estado")
def estado(usuario: Usuario = Depends(usuario_del_panel)):
    negocio = bd().negocio(usuario.negocio_id)
    if not negocio:
        raise HTTPException(status_code=403, detail="Usuario sin negocio asignado")
    fila = bd().cuenta_de_negocio(usuario.negocio_id)
    cuenta = whatsapp_cloud.cuenta_de_negocio(usuario.negocio_id)
    whatsapp = {"configurado": cuenta is not None, "conectado": False,
                "numero": ((fila or {}).get("numero_visible") or None), "nombre_verificado": None}
    if cuenta:
        info = whatsapp_cloud.info_numero(cuenta)
        if info:
            whatsapp["conectado"] = True
            whatsapp["numero"] = info.get("display_phone_number") or whatsapp["numero"]
            whatsapp["nombre_verificado"] = info.get("verified_name") or None
    proveedor = ia.proveedor()
    zona = reloj.zona(negocio)
    medianoche = datetime.combine(reloj.ahora().astimezone(zona).date(), time(0, 0), zona)
    llamadas_ia, costo = bd().uso_ia_desde(usuario.negocio_id, reloj.iso(medianoche))
    return {
        "bot_activo": bool(negocio.get("bot_activo")),
        "whatsapp": whatsapp,
        "ia": {"proveedor": proveedor.nombre, "modelo": proveedor.modelo},
        "uso_hoy": {"llamadas_ia": llamadas_ia, "costo_usd": costo},
    }


@router.post("/conversaciones/{conversacion_id}/tomar")
def tomar(conversacion_id: str, usuario: Usuario = Depends(usuario_del_panel)):
    conv = _conversacion(conversacion_id, usuario)
    conv = conversaciones.cambiar(conv, estado=conversaciones.HUMANO, tomada_por=usuario.user_id)
    conversaciones.guardar(conv, "sistema", f"{_quien(usuario)} tomó el chat; la recepcionista no contesta.")
    return {"estado": conversaciones.HUMANO}


@router.post("/conversaciones/{conversacion_id}/soltar")
def soltar(conversacion_id: str, usuario: Usuario = Depends(usuario_del_panel)):
    conv = _conversacion(conversacion_id, usuario)
    conv = conversaciones.cambiar(conv, estado=conversaciones.BOT, tomada_por=None)
    conversaciones.guardar(conv, "sistema", f"{_quien(usuario)} devolvió el chat a la recepcionista.")
    return {"estado": conversaciones.BOT}


@router.post("/conversaciones/{conversacion_id}/mensajes")
def mandar_mensaje(conversacion_id: str, cuerpo: Texto, usuario: Usuario = Depends(usuario_del_panel)):
    conv = _conversacion(conversacion_id, usuario)
    if conv.get("canal") != "whatsapp":
        raise HTTPException(status_code=400, detail="Solo se pueden mandar mensajes en pláticas de WhatsApp")
    if not conversaciones.ventana_abierta(conv):
        raise HTTPException(status_code=409, detail=VENTANA_CERRADA)
    cuenta = whatsapp_cloud.cuenta_de_negocio(usuario.negocio_id)
    if not cuenta:
        raise HTTPException(status_code=409, detail="El WhatsApp del negocio no está conectado")
    wamid = whatsapp_cloud.enviar_texto(cuenta, conv["contacto"], cuerpo.texto)
    if wamid is None:
        raise HTTPException(status_code=502, detail="WhatsApp no aceptó el mensaje; intente de nuevo")
    mensaje = conversaciones.guardar(conv, "humano", cuerpo.texto, wa_message_id=wamid or None)
    if conv.get("estado") == conversaciones.BOT:
        conversaciones.cambiar(conv, estado=conversaciones.HUMANO, tomada_por=usuario.user_id)
    return {"enviado": True, "mensaje_id": mensaje["id"]}


@router.post("/citas/{cita_id}/recordar")
def recordar(cita_id: str, usuario: Usuario = Depends(usuario_del_panel)):
    cita = bd().cita(cita_id) if es_uuid(cita_id) else None
    if not cita:
        raise HTTPException(status_code=404, detail="No existe la cita")
    if str(cita["negocio_id"]) != usuario.negocio_id:
        raise HTTPException(status_code=403, detail="Esa cita es de otro negocio")
    resultado = recordatorios.enviar(cita)
    if resultado == recordatorios.ENVIADO:
        return {"enviado": True}
    errores = {
        recordatorios.NO_AGENDADA: (409, "La cita ya no está agendada"),
        recordatorios.SIN_VENTANA: (409, "Pasaron más de 24 horas desde el último mensaje del cliente y no hay "
                                         "plantilla aprobada; WhatsApp no deja mandarle el recordatorio"),
        recordatorios.SIN_WHATSAPP: (409, "El WhatsApp del negocio no está conectado"),
    }
    status, detalle = errores.get(resultado, (502, "WhatsApp no aceptó el recordatorio; intente de nuevo"))
    raise HTTPException(status_code=status, detail=detalle)


@router.post("/probar")
def probar(cuerpo: Probar, usuario: Usuario = Depends(usuario_del_panel)):
    return prueba.probar(usuario.negocio_id, cuerpo.texto, (cuerpo.conversacion_id or "").strip() or None)


@router.post("/probar/{conversacion_id}/terminar")
def terminar_prueba(conversacion_id: str, usuario: Usuario = Depends(usuario_del_panel)):
    """Cierra la prueba y cancela sus citas de prueba (CONTRATOS.md 8.2)."""
    return prueba.terminar(usuario.negocio_id, conversacion_id)
