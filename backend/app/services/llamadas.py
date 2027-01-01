"""Llamadas por voz (CONTRATOS.md 5.2). El servicio de voz manda el texto ya transcrito y dice la respuesta."""
import logging
import threading
from collections import defaultdict

from app.services import conversaciones, herramientas, ia, instrucciones, recepcionista, reloj, urgencias
from app.services.datos import bd, es_uuid
from app.services.errores import ErrorAPI
from app.services.ia import PeticionIA
from app.services.texto import fecha_larga, hora_corta, quitar_emojis

logger = logging.getLogger(__name__)

_candados: dict[str, threading.Lock] = defaultdict(threading.Lock)

INSTRUCCIONES_RESUMEN = (
    "Resume en una o dos frases cortas, en español de México, lo que pasó en esta llamada a una clínica veterinaria, "
    "para el equipo de la clínica. Menciona solo hechos: citas agendadas o canceladas (servicio, mascota, día y hora), "
    "urgencias y lo que quedó pendiente. Sin saludos, sin formato y sin inventar nada."
)


def saludo(negocio: dict) -> str:
    return (f"{negocio.get('nombre')}, le atiende {negocio.get('nombre_asistente') or 'Lucía'}, asistente virtual. "
            "Esta llamada puede grabarse. ¿En qué le puedo ayudar?")


def iniciar(negocio_id: str) -> dict:
    negocio = bd().negocio(negocio_id) if es_uuid(negocio_id) else None
    if not negocio:
        raise ErrorAPI(404, "No existe el negocio")
    if not negocio.get("bot_activo"):
        raise ErrorAPI(409, "La recepcionista está apagada")
    conv = conversaciones.nueva(negocio["id"], "llamada")
    texto = saludo(negocio)
    conversaciones.guardar(conv, "asistente", texto)
    return {
        "conversacion_id": conv["id"],
        "saludo": texto,
        "negocio": {"nombre": negocio.get("nombre"), "nombre_asistente": negocio.get("nombre_asistente")},
    }


def _llamada(conversacion_id: str) -> dict:
    conv = bd().conversacion(conversacion_id) if es_uuid(conversacion_id) else None
    if not conv or conv.get("canal") != "llamada":
        raise ErrorAPI(404, "No existe la llamada")
    return conv


def turno(conversacion_id: str, texto: str) -> dict:
    _llamada(conversacion_id)
    with _candados[conversacion_id]:
        conv = _llamada(conversacion_id)  # Se vuelve a leer dentro del candado
        if conv.get("estado") == conversaciones.CERRADA:
            raise ErrorAPI(409, "La llamada ya terminó")
        negocio = bd().negocio(conv["negocio_id"])
        if not negocio:
            raise ErrorAPI(404, "No existe el negocio")
        conversaciones.guardar(conv, "cliente", texto)

        if conv.get("estado") == conversaciones.URGENCIA:
            r = recepcionista.respuesta_de_urgencia(negocio, "llamada")
        elif conv.get("estado") == conversaciones.HUMANO:
            r = recepcionista.Respuesta("Permítame un momento, por favor; alguien del equipo le va a atender.")
        else:
            r = recepcionista.responder(negocio, conv, "llamada", texto)

        conversaciones.guardar(conv, "asistente", r.texto)
        if r.aviso_sistema:
            conversaciones.guardar(conv, "sistema", r.aviso_sistema)
        return {
            "respuesta": r.texto,
            "accion": r.accion,
            "telefono_transferencia": r.telefono_transferencia if r.accion == recepcionista.TRANSFERIR else None,
        }


def _resumen_fijo(negocio: dict, conv: dict) -> str:
    zona = reloj.zona(negocio)
    partes = []
    for cita in bd().citas_de_conversacion(conv["id"]):
        inicio = reloj.a_fecha(cita.get("inicio"))
        if not inicio:
            continue
        inicio = inicio.astimezone(zona)
        servicio = (bd().servicio(cita.get("servicio_id")) or {}).get("nombre") or "cita"
        verbo = "Agendó" if cita.get("estado") == "AGENDADA" else "Se canceló"
        partes.append(f"{verbo} {servicio.lower()} para {cita.get('mascota')} el {fecha_larga(inicio)} a las "
                      f"{hora_corta(inicio)} (folio {cita.get('folio')}).")
    if conv.get("estado") == conversaciones.URGENCIA:
        partes.append("Urgencia: se pasó la llamada al médico de guardia.")
    return " ".join(partes) or "Llamada sin cita agendada."


def _resumir(negocio: dict, conv: dict) -> str:
    mensajes = bd().mensajes(conv["id"], 200)
    if not any(m.get("rol") == "cliente" for m in mensajes):
        return "La persona colgó sin decir nada."
    fijo = _resumen_fijo(negocio, conv)
    quien = {"cliente": "Persona", "asistente": "Recepcionista", "humano": "Equipo", "sistema": "Sistema"}
    transcripcion = "\n".join(f"{quien.get(m.get('rol'), 'Sistema')}: {m.get('texto')}" for m in mensajes)
    peticion = PeticionIA(
        sistema=INSTRUCCIONES_RESUMEN,
        mensajes=[{"rol": "usuario", "texto": f"Hechos registrados por el sistema: {fijo}\n\nLlamada:\n{transcripcion}"}],
        anotar_uso=recepcionista.anotar_uso(negocio["id"], "resumen"),
        para="resumen",
        max_vueltas=1,
    )
    try:
        texto = quitar_emojis(ia.proveedor().responder(peticion)).strip()
    except Exception as e:  # noqa: BLE001 - sin IA queda el resumen con los hechos registrados
        logger.warning("No se pudo resumir la llamada con la IA: %s", e)
        texto = ""
    return " ".join(texto.split())[:600] or fijo


def terminar(conversacion_id: str) -> dict:
    _llamada(conversacion_id)
    with _candados[conversacion_id]:
        conv = _llamada(conversacion_id)
        if conv.get("estado") == conversaciones.CERRADA:
            return {"resumen": conv.get("resumen") or ""}
        negocio = bd().negocio(conv["negocio_id"]) or {"id": conv["negocio_id"]}
        resumen = _resumir(negocio, conv)
        conversaciones.cambiar(conv, estado=conversaciones.CERRADA, resumen=resumen)
        return {"resumen": resumen}


# --- Llamada con Gemini Live (Fase 2) ---------------------------------------------------------------------------
# El servicio de voz conecta la página con Gemini Live (oye, piensa y habla en un solo modelo). El backend le da las
# instrucciones y las herramientas, ejecuta cada herramienta y guarda lo que se dijo para el panel.

ESTILO_LIVE = """
# Voz en tiempo real
- Hablas con tu propia voz, no lees un texto: español de México con acento de la Ciudad de México, cálida, tranquila
  y a ritmo natural de teléfono.
- Respuestas cortas: una o dos frases y una sola pregunta por turno.
- Antes de usar una herramienta que revisa o cambia la agenda, avisa en pocas palabras ("Permítame, reviso la
  agenda.").
- Cuando el resultado de una herramienta diga "Di exactamente", dilo tal cual, sin agregar nada antes ni después.
- Si la persona te interrumpe, deja de hablar y escúchala.
""".strip()


def _negocio_de(conv: dict) -> dict:
    negocio = bd().negocio(conv["negocio_id"])
    if not negocio:
        raise ErrorAPI(404, "No existe el negocio")
    return negocio


def _llamada_abierta(conversacion_id: str) -> dict:
    conv = _llamada(conversacion_id)
    if conv.get("estado") == conversaciones.CERRADA:
        raise ErrorAPI(409, "La llamada ya terminó")
    return conv


def _urgencia_live(negocio: dict) -> dict:
    return {"texto": urgencias.texto_llamada(negocio), "telefono": urgencias.telefono_guardia(negocio)}


def _di_exactamente(texto: str) -> str:
    return ("Urgencia registrada: el médico de guardia ya está avisado. Di exactamente esto, sin agregar nada: "
            f"«{texto}»")


def preparar_live(conversacion_id: str) -> dict:
    """Instrucciones del sistema, herramientas y saludo para abrir la sesión de Gemini Live."""
    conv = _llamada_abierta(conversacion_id)
    negocio = _negocio_de(conv)
    servicios = bd().servicios(negocio["id"])
    preguntas = bd().preguntas_frecuentes(negocio["id"])
    ctx = herramientas.Contexto(negocio=negocio, servicios=servicios, conversacion=conv, canal="llamada")
    sistema = "\n\n".join([
        instrucciones.sistema(negocio, servicios, preguntas, "llamada"),
        ESTILO_LIVE,
        instrucciones.nota_del_sistema(reloj.ahora_local(negocio), conv),
    ])
    return {
        "sistema": sistema,
        "herramientas": [{"nombre": h.nombre, "descripcion": h.descripcion, "parametros": h.parametros}
                         for h in herramientas.definiciones(ctx)],
        "saludo": saludo(negocio),
    }


def mensaje_live(conversacion_id: str, rol: str, texto: str) -> dict:
    """Guarda lo que dijo la persona o la recepcionista. Si la persona describe una urgencia, la registra."""
    _llamada(conversacion_id)
    with _candados[conversacion_id]:
        conv = _llamada_abierta(conversacion_id)
        conversaciones.guardar(conv, rol, texto)
        if rol != "cliente" or conv.get("estado") == conversaciones.URGENCIA or not urgencias.es_urgencia(texto):
            return {"urgencia": None}
        negocio = _negocio_de(conv)
        _, aviso = urgencias.registrar(negocio, conv, "llamada", texto)
        conversaciones.guardar(conv, "sistema", aviso)
        return {"urgencia": _urgencia_live(negocio)}


def herramienta_live(conversacion_id: str, nombre: str, args: dict) -> dict:
    """Ejecuta una herramienta que pidió Gemini Live y dice qué hacer con la llamada (SEGUIR/TRANSFERIR/COLGAR)."""
    _llamada(conversacion_id)
    with _candados[conversacion_id]:
        conv = _llamada_abierta(conversacion_id)
        negocio = _negocio_de(conv)
        if nombre == "registrar_urgencia" and conv.get("estado") == conversaciones.URGENCIA:
            u = _urgencia_live(negocio)  # Ya la registró el detector: no se crea otra ni se repite la indicación
            return {"resultado": ("La urgencia ya estaba registrada y el médico de guardia ya está avisado. Si todavía "
                                  f"no le diste la indicación, di exactamente: «{u['texto']}». Si ya se la diste, no "
                                  "repitas nada."),
                    "error": False, "accion": recepcionista.TRANSFERIR, "telefono_transferencia": u["telefono"]}
        ctx = herramientas.Contexto(negocio=negocio, servicios=bd().servicios(negocio["id"]), conversacion=conv,
                                    canal="llamada")
        texto, es_error = herramientas.ejecutar(ctx, nombre, args or {})
        if ctx.urgencia is not None:
            conversaciones.guardar(conv, "sistema", ctx.aviso_urgencia)
            u = _urgencia_live(negocio)
            return {"resultado": _di_exactamente(u["texto"]), "error": False, "accion": recepcionista.TRANSFERIR,
                    "telefono_transferencia": u["telefono"]}
        accion = recepcionista.COLGAR if ctx.colgar else recepcionista.SEGUIR
        return {"resultado": texto, "error": es_error, "accion": accion, "telefono_transferencia": None}


def uso_live(conversacion_id: str, modelo: str, tokens_entrada: int, tokens_salida: int, costo_usd: float) -> dict:
    """Anota lo que gastó la sesión de Gemini Live (lo calcula la voz con los tokens que reporta Google)."""
    conv = _llamada(conversacion_id)
    recepcionista.anotar_uso(conv["negocio_id"], "llamada")(
        ia.UsoIA("gemini", modelo, max(tokens_entrada, 0), 0, max(tokens_salida, 0), max(costo_usd, 0.0)))
    return {"ok": True}
