"""Cerebro de la recepcionista: lo comparten WhatsApp, la llamada y la prueba del panel (cambia el estilo por canal).

Recibe una conversación cuyo último mensaje del cliente YA está guardado en `mensajes`, y devuelve qué contestar.
No manda nada ni guarda la respuesta: eso lo hace cada canal (así solo se guarda lo que de verdad se envió).
"""
import logging
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Optional

from app.services import herramientas, ia, instrucciones, reloj, urgencias
from app.services.datos import bd
from app.services.ia import ErrorIA, PeticionIA, UsoIA
from app.services.texto import limpiar_para_voz

logger = logging.getLogger(__name__)

SEGUIR, TRANSFERIR, COLGAR = "SEGUIR", "TRANSFERIR", "COLGAR"
MAX_MENSAJES_HISTORIAL = 30
ANTIGUEDAD_HISTORIAL = timedelta(days=3)

FALLA_ESCRITO = "Una disculpa, tuve un problema para leer su mensaje. ¿Me lo puede repetir en un momento, por favor?"
FALLA_VOZ = "Disculpe, tuve un problema. ¿Me lo puede repetir, por favor?"


@dataclass
class Respuesta:
    texto: str
    accion: str = SEGUIR
    telefono_transferencia: Optional[str] = None
    urgencia: bool = False
    confirmaciones: list[str] = field(default_factory=list)  # Confirmaciones de cita para mandar aparte
    aviso_sistema: str = ""  # Aviso interno (mensaje `sistema`) que el canal guarda después de responder


def anotar_uso(negocio_id: Optional[str], para: str):
    def anotar(uso: UsoIA) -> None:
        try:
            bd().registrar_uso_ia({
                "negocio_id": negocio_id, "proveedor": uso.proveedor, "modelo": uso.modelo, "para": para,
                "tokens_entrada": uso.tokens_entrada, "tokens_cache": uso.tokens_cache,
                "tokens_salida": uso.tokens_salida, "costo_usd": uso.costo_usd,
            })
        except Exception:  # noqa: BLE001 - el registro de costo nunca tumba la plática
            logger.exception("No se pudo guardar el uso de IA")
    return anotar


def respuesta_de_urgencia(negocio: dict, canal: str, aviso: str = "") -> Respuesta:
    texto = urgencias.texto_llamada(negocio) if canal == "llamada" else urgencias.texto_whatsapp(negocio)
    return Respuesta(texto, TRANSFERIR, urgencias.telefono_guardia(negocio), True, aviso_sistema=aviso)


def historial_para_ia(conv: dict) -> list[dict]:
    """Mensajes recientes en el formato neutro de la IA: roles alternados y el último es del usuario."""
    limite = reloj.ahora() - ANTIGUEDAD_HISTORIAL
    filas = [m for m in bd().mensajes(conv["id"], MAX_MENSAJES_HISTORIAL)
             if (reloj.a_fecha(m.get("created_at")) or reloj.ahora()) >= limite]
    salida: list[dict] = []
    for m in filas:
        texto = (m.get("texto") or "").strip()
        if not texto or m.get("rol") == "sistema":
            continue
        if m.get("rol") == "cliente":
            rol = "usuario"
        elif m.get("rol") == "humano":
            rol, texto = "asistente", f"(Escribió una persona del equipo) {texto}"
        else:
            rol = "asistente"
        if salida and salida[-1]["rol"] == rol:
            salida[-1]["texto"] += "\n" + texto
        else:
            salida.append({"rol": rol, "texto": texto})
    if not salida or salida[0]["rol"] != "usuario":
        salida.insert(0, {"rol": "usuario", "texto": "(Entra la llamada)" if conv.get("canal") == "llamada"
                          else "(Empieza la conversación)"})
    if salida[-1]["rol"] != "usuario":
        salida.append({"rol": "usuario", "texto": "(Sigue en la línea)"})
    return salida


def responder(negocio: dict, conv: dict, canal: str, texto_nuevo: str, aviso_para_ia: str = "") -> Respuesta:
    """Qué contestar al último mensaje. `texto_nuevo` es lo que dijo el cliente (para el detector de urgencias).

    `aviso_para_ia`: dato extra del sistema para este turno (p. ej. "mandó una foto que no puedes ver").
    """
    # 1. Urgencias: detector fijo ANTES de la IA
    if urgencias.es_urgencia(texto_nuevo):
        _, aviso = urgencias.registrar(negocio, conv, canal, texto_nuevo)
        return respuesta_de_urgencia(negocio, canal, aviso)

    # 2. La IA con los datos del negocio y las herramientas
    servicios = bd().servicios(negocio["id"])
    preguntas = bd().preguntas_frecuentes(negocio["id"])
    ctx = herramientas.Contexto(negocio=negocio, servicios=servicios, conversacion=conv, canal=canal)
    peticion = PeticionIA(
        sistema=instrucciones.sistema(negocio, servicios, preguntas, canal),
        mensajes=historial_para_ia(conv),
        herramientas=herramientas.definiciones(ctx),
        ejecutar=lambda nombre, args: herramientas.ejecutar(ctx, nombre, args),
        anotar_uso=anotar_uso(negocio["id"], canal),
        parar=ctx.parar,
        nota=" ".join(x for x in (instrucciones.nota_del_sistema(reloj.ahora_local(negocio), conv), aviso_para_ia) if x),
        para=canal,
    )
    try:
        texto = ia.proveedor().responder(peticion)
    except Exception as e:  # noqa: BLE001 - ErrorIA o cualquier falla inesperada: el cliente recibe una disculpa
        if isinstance(e, ErrorIA):
            logger.warning("La IA no respondió (%s): %s", canal, e)
        else:
            logger.exception("Falla inesperada de la IA (%s)", canal)
        texto = ""
        if not ctx.citas_agendadas and ctx.urgencia is None:
            return Respuesta(FALLA_VOZ if canal == "llamada" else FALLA_ESCRITO)

    # 3. La IA marcó urgencia con su herramienta: mismo texto fijo que el detector
    if ctx.urgencia is not None:
        return respuesta_de_urgencia(negocio, canal, ctx.aviso_urgencia)

    if canal == "llamada":
        texto = limpiar_para_voz(texto)
        if not texto and ctx.citas_agendadas:
            texto = f"Su cita quedó agendada con el folio {ctx.citas_agendadas[-1]['folio']}. ¿Le ayudo con algo más?"
        if not texto:
            texto = (f"Gracias por llamar a {negocio.get('nombre')}. Que le vaya muy bien." if ctx.colgar
                     else FALLA_VOZ)
        return Respuesta(texto, COLGAR if ctx.colgar else SEGUIR)

    if not texto.strip():
        texto = "Listo." if ctx.confirmaciones else FALLA_ESCRITO
    return Respuesta(texto.strip(), confirmaciones=list(ctx.confirmaciones))
