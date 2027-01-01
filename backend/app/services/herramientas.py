"""Herramientas de la recepcionista sobre Supabase.

Una sola definición sirve para Gemini y Claude. Cada herramienta devuelve (texto para la IA, es_error).
"""
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Callable, Optional

from app.services import avisos, conversaciones, horarios, reloj, urgencias
from app.services.datos import ErrorAgenda, bd
from app.services.ia import Herramienta
from app.services.telefonos import telefono_10
from app.services.texto import fecha_larga, formato_precio, hora_corta

logger = logging.getLogger(__name__)

DIAS_MAXIMOS = 90  # No se agenda con más de 90 días de anticipación


@dataclass
class Contexto:
    negocio: dict
    servicios: list[dict]
    conversacion: dict
    canal: str  # whatsapp | llamada | prueba
    urgencia: Optional[dict] = None
    aviso_urgencia: str = ""
    colgar: bool = False
    citas_agendadas: list[dict] = field(default_factory=list)
    confirmaciones: list[str] = field(default_factory=list)

    def parar(self) -> bool:
        return self.urgencia is not None

    def servicio(self, clave: str) -> Optional[dict]:
        clave = (clave or "").strip().lower()
        return next((s for s in self.servicios if str(s.get("clave", "")).lower() == clave), None)


_TELEFONO = {"type": "string", "description": "Teléfono de 10 dígitos, solo números."}


def definiciones(ctx: Contexto) -> list[Herramienta]:
    claves = [s["clave"] for s in ctx.servicios]
    servicio = {"type": "string", "description": "Clave del servicio (ver la lista de servicios)."}
    if claves:
        servicio["enum"] = claves
    lista = [
        Herramienta("fecha_hora_actual", "Devuelve la fecha, el día de la semana y la hora actuales de la clínica.",
                    {"type": "object", "properties": {}}),
        Herramienta(
            "consultar_disponibilidad",
            "Lista los horarios libres de un día para un servicio. Úsala antes de ofrecer horarios; nunca inventes "
            "disponibilidad.",
            {"type": "object", "properties": {
                "fecha": {"type": "string", "description": "Fecha en formato AAAA-MM-DD."},
                "servicio": servicio,
            }, "required": ["fecha", "servicio"]},
        ),
        Herramienta(
            "agendar_cita",
            "Agenda la cita. Úsala solo después de repetir servicio, día, hora y mascota y de que la persona confirme.",
            {"type": "object", "properties": {
                "servicio": servicio,
                "fecha": {"type": "string", "description": "AAAA-MM-DD"},
                "hora": {"type": "string", "description": "HH:MM en 24 horas, tal como la devolvió consultar_disponibilidad."},
                "nombre_dueno": {"type": "string", "description": "Nombre del dueño."},
                "telefono": _TELEFONO,
                "mascota": {"type": "string", "description": "Nombre de la mascota."},
                "especie": {"type": "string", "description": "perro, gato u otra especie."},
                "motivo": {"type": "string", "description": "Motivo breve de la visita, si lo dijo."},
            }, "required": ["servicio", "fecha", "hora", "nombre_dueno", "telefono", "mascota", "especie"]},
        ),
        Herramienta(
            "buscar_citas",
            "Busca las próximas citas agendadas de un teléfono, para cancelarlas o cambiarlas.",
            {"type": "object", "properties": {"telefono": _TELEFONO}, "required": ["telefono"]},
        ),
        Herramienta(
            "cancelar_cita",
            "Cancela una cita por su folio (por ejemplo C-0003) y el teléfono con el que se agendó. Confirma con la "
            "persona antes de cancelar.",
            {"type": "object", "properties": {
                "folio": {"type": "string", "description": "Folio de la cita, como C-0003."},
                "telefono": _TELEFONO,
            }, "required": ["folio", "telefono"]},
        ),
        Herramienta(
            "registrar_urgencia",
            "Avisa al médico de guardia que va en camino una urgencia. Úsala en cuanto identifiques una urgencia.",
            {"type": "object", "properties": {
                "descripcion": {"type": "string", "description": "Qué le pasa a la mascota, en pocas palabras."},
                "nombre_dueno": {"type": "string", "description": "Nombre del dueño, si ya lo dijo."},
                "telefono": {"type": "string", "description": "Teléfono de 10 dígitos, si ya lo dijo."},
            }, "required": ["descripcion"]},
        ),
        Herramienta(
            "pedir_llamada_de_regreso",
            "Deja un pendiente para que una persona del equipo le contacte (quejas, pacientes hospitalizados, "
            "resultados, algo que no está en los datos, o si pide hablar con alguien).",
            {"type": "object", "properties": {
                "nombre": {"type": "string", "description": "Nombre de la persona."},
                "telefono": _TELEFONO,
                "motivo": {"type": "string", "description": "Qué necesita, en pocas palabras."},
            }, "required": ["nombre", "telefono", "motivo"]},
        ),
    ]
    if ctx.canal == "llamada":
        lista.append(Herramienta(
            "terminar_llamada",
            "Termina la llamada. Úsala solo cuando la persona ya no necesita nada más y ya te despediste.",
            {"type": "object", "properties": {}},
        ))
    return lista


# --- Ayudantes -------------------------------------------------------------

def _fecha(texto) -> date:
    try:
        return date.fromisoformat(str(texto).strip()[:10])
    except ValueError:
        raise ValueError("La fecha debe venir como AAAA-MM-DD; usa fecha_hora_actual si dudas.")


def _hora(texto) -> str:
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(texto or ""))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError("La hora debe venir como HH:MM en 24 horas, tal como la devolvió consultar_disponibilidad.")
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def _telefono(texto) -> str:
    tel = telefono_10(texto)
    if not tel:
        raise ValueError("El teléfono debe tener 10 dígitos. Pídeselo de nuevo a la persona.")
    return tel


def _servicio(ctx: Contexto, clave) -> dict:
    serv = ctx.servicio(clave)
    if serv is None:
        opciones = ", ".join(s["clave"] for s in ctx.servicios) or "ninguno"
        raise ValueError(f"Ese servicio no existe. Servicios disponibles (claves): {opciones}.")
    return serv


def libres_del_dia(ctx: Contexto, dia: date, serv: dict) -> list[str]:
    zona = reloj.zona(ctx.negocio)
    desde = datetime.combine(dia, time(0, 0), zona)
    hasta = desde + timedelta(days=1)
    ocupados = []
    for c in bd().citas_agendadas_entre(ctx.negocio["id"], desde.isoformat(), hasta.isoformat()):
        inicio, fin = reloj.a_fecha(c.get("inicio")), reloj.a_fecha(c.get("fin"))
        if inicio and fin:
            ocupados.append((inicio, fin))
    return horarios.horarios_libres(dia, ctx.negocio.get("horario_citas"), int(serv.get("minutos") or 30), ocupados,
                                    reloj.ahora(), zona)


def _hoy(ctx: Contexto) -> date:
    return reloj.ahora_local(ctx.negocio).date()


def _sugerencias(ctx: Contexto, dia: date, serv: dict) -> str:
    encontrados = []
    siguiente = dia
    for _ in range(14):
        siguiente += timedelta(days=1)
        otros = libres_del_dia(ctx, siguiente, serv)
        if otros:
            encontrados.append(f"{fecha_larga(siguiente)} ({siguiente.isoformat()}): {', '.join(otros[:4])}")
        if len(encontrados) == 2:
            break
    return (" Próximos días con lugar: " + "; ".join(encontrados) + ".") if encontrados else ""


def _nombre_servicio(ctx: Contexto, servicio_id) -> str:
    serv = next((s for s in ctx.servicios if s.get("id") == servicio_id), None) or bd().servicio(servicio_id) or {}
    return serv.get("nombre") or "Cita"


def _folio(texto) -> str:
    digitos = "".join(c for c in str(texto or "") if c.isdigit())
    if not digitos:
        raise ValueError("El folio debe ser como C-0003.")
    return f"C-{int(digitos):04d}"


# --- Implementaciones ------------------------------------------------------

def _fecha_hora_actual(ctx: Contexto, _: dict) -> str:
    h = reloj.ahora_local(ctx.negocio)
    return f"Hoy es {fecha_larga(h)} de {h.year} ({h.date().isoformat()}) y son las {h.strftime('%H:%M')}."


def _consultar_disponibilidad(ctx: Contexto, args: dict) -> str:
    dia = _fecha(args.get("fecha"))
    serv = _servicio(ctx, args.get("servicio"))
    hoy = _hoy(ctx)
    if dia < hoy:
        return "Esa fecha ya pasó. Pregunta otra fecha."
    if dia > hoy + timedelta(days=DIAS_MAXIMOS):
        return f"Solo se agenda con hasta {DIAS_MAXIMOS} días de anticipación. Pregunta una fecha más cercana."
    libres = libres_del_dia(ctx, dia, serv)
    if libres:
        return f"{fecha_larga(dia)} ({dia.isoformat()}), {serv['nombre']}. Horarios libres: {', '.join(libres)}."
    return f"No hay horarios libres el {fecha_larga(dia)} para {serv['nombre']}." + _sugerencias(ctx, dia, serv)


def _agendar_cita(ctx: Contexto, args: dict) -> str:
    serv = _servicio(ctx, args.get("servicio"))
    dia = _fecha(args.get("fecha"))
    hora = _hora(args.get("hora"))
    tel = _telefono(args.get("telefono"))
    if dia < _hoy(ctx):
        raise ValueError("Esa fecha ya pasó. Pregunta otra fecha.")
    libres = libres_del_dia(ctx, dia, serv)
    if hora not in libres:
        otros = f" Horarios libres ese día: {', '.join(libres)}." if libres else _sugerencias(ctx, dia, serv)
        raise ValueError(f"El horario {hora} del {fecha_larga(dia)} no está disponible.{otros} Ofrécele otro.")

    inicio = datetime.combine(dia, time.fromisoformat(hora), reloj.zona(ctx.negocio))
    nombre = str(args.get("nombre_dueno") or "").strip()
    try:
        cita = bd().agendar_cita(
            negocio_id=ctx.negocio["id"], servicio_clave=serv["clave"], inicio=inicio.isoformat(), nombre_dueno=nombre,
            telefono=tel, mascota=str(args.get("mascota") or "").strip(), especie=str(args.get("especie") or "").strip(),
            motivo=str(args.get("motivo") or "").strip(), origen=ctx.canal, conversacion_id=ctx.conversacion.get("id"),
        )
    except ErrorAgenda as e:
        if e.codigo == "HORARIO_OCUPADO":
            libres = libres_del_dia(ctx, dia, serv)
            otros = f" Horarios que siguen libres ese día: {', '.join(libres)}." if libres else _sugerencias(ctx, dia, serv)
            raise ValueError(f"Ese horario se acaba de ocupar.{otros} Discúlpate con amabilidad y ofrécele otro.")
        if e.codigo == "SERVICIO_NO_EXISTE":
            opciones = ", ".join(s["nombre"] for s in bd().servicios(ctx.negocio["id"])) or "ninguno"
            raise ValueError(f"Ese servicio ya no está disponible. Servicios que sí hay: {opciones}. "
                             "Discúlpate con amabilidad y pregunta cuál le sirve.")
        raise ValueError("No se pudo guardar la cita por un problema del sistema. Discúlpate y ofrece que alguien "
                         "del equipo le llame (pedir_llamada_de_regreso).")

    ctx.citas_agendadas.append(cita)
    ctx.conversacion = conversaciones.completar_datos_contacto(ctx.conversacion, nombre, tel)
    confirmacion = avisos.confirmacion_cita(ctx.negocio, cita, serv)
    momento = reloj.a_fecha(cita["inicio"]).astimezone(reloj.zona(ctx.negocio))
    resumen = (f"Cita agendada. Folio {cita['folio']}: {serv['nombre']} para {cita['mascota']}, "
               f"{fecha_larga(momento)} a las {hora_corta(momento)}. Precio: {formato_precio(serv['precio'])} pesos.")
    if ctx.canal == "llamada":
        if avisos.enviar_si_hay_ventana(ctx.negocio, tel, confirmacion):
            return resumen + " Se le mandó la confirmación por WhatsApp."
        return resumen + (" No se le puede mandar WhatsApp a ese número desde aquí: dile el folio despacio para "
                          "que lo anote.")
    ctx.confirmaciones.append(confirmacion)
    return resumen + " El sistema le manda ahora la confirmación con folio, dirección y precio."


def _buscar_citas(ctx: Contexto, args: dict) -> str:
    tel = _telefono(args.get("telefono"))
    filas = bd().citas_proximas_por_telefono(ctx.negocio["id"], tel, reloj.ahora().isoformat())
    if not filas:
        return "No hay citas próximas con ese teléfono."
    zona = reloj.zona(ctx.negocio)
    partes = []
    for f in filas:
        inicio = reloj.a_fecha(f["inicio"]).astimezone(zona)
        partes.append(f"Folio {f['folio']}: {_nombre_servicio(ctx, f.get('servicio_id'))} para {f['mascota']}, "
                      f"{fecha_larga(inicio)} a las {hora_corta(inicio)}")
    return "Citas encontradas: " + "; ".join(partes) + "."


def _cancelar_cita(ctx: Contexto, args: dict) -> str:
    folio = _folio(args.get("folio"))
    tel = _telefono(args.get("telefono"))
    cita = bd().cita_por_folio(ctx.negocio["id"], folio)
    if not cita or cita.get("estado") != "AGENDADA" or telefono_10(cita.get("telefono")) != tel:
        raise ValueError(f"No encontré una cita agendada con folio {folio} y ese teléfono. Usa buscar_citas.")
    bd().actualizar_cita(cita["id"], {"estado": "CANCELADA"})
    inicio = reloj.a_fecha(cita["inicio"]).astimezone(reloj.zona(ctx.negocio))
    return f"Cita {folio} de {cita['mascota']} del {fecha_larga(inicio)} a las {hora_corta(inicio)} cancelada."


def _registrar_urgencia(ctx: Contexto, args: dict) -> str:
    if ctx.urgencia is None:
        ctx.urgencia, ctx.aviso_urgencia = urgencias.registrar(
            ctx.negocio, ctx.conversacion, ctx.canal, str(args.get("descripcion") or ""),
            str(args.get("nombre_dueno") or ""), str(args.get("telefono") or ""))
    return "Urgencia registrada; el equipo ya está avisado. El sistema le da las indicaciones a la persona."


def _pedir_llamada_de_regreso(ctx: Contexto, args: dict) -> str:
    tel = _telefono(args.get("telefono"))
    nombre = str(args.get("nombre") or "").strip()
    bd().crear_pendiente({
        "negocio_id": ctx.negocio["id"], "conversacion_id": ctx.conversacion.get("id"), "canal": ctx.canal,
        "nombre": nombre, "telefono": tel, "motivo": str(args.get("motivo") or "").strip()[:1000],
    })
    ctx.conversacion = conversaciones.completar_datos_contacto(ctx.conversacion, nombre, tel)
    return "Pendiente registrado; alguien del equipo le contactará en cuanto pueda."


def _terminar_llamada(ctx: Contexto, _: dict) -> str:
    ctx.colgar = True
    return "La llamada terminará después de tu despedida."


_IMPLEMENTACIONES: dict[str, Callable[[Contexto, dict], str]] = {
    "fecha_hora_actual": _fecha_hora_actual,
    "consultar_disponibilidad": _consultar_disponibilidad,
    "agendar_cita": _agendar_cita,
    "buscar_citas": _buscar_citas,
    "cancelar_cita": _cancelar_cita,
    "registrar_urgencia": _registrar_urgencia,
    "pedir_llamada_de_regreso": _pedir_llamada_de_regreso,
    "terminar_llamada": _terminar_llamada,
}


def ejecutar(ctx: Contexto, nombre: str, args: Optional[dict]) -> tuple[str, bool]:
    definicion = next((d for d in definiciones(ctx) if d.nombre == nombre), None)
    if definicion is None:
        return f"La herramienta '{nombre}' no existe.", True
    args = args or {}
    faltan = [c for c in definicion.parametros.get("required", []) if not str(args.get(c, "") or "").strip()]
    if faltan:
        return f"Faltan datos: {', '.join(faltan)}. Pídeselos a la persona.", True
    try:
        resultado = _IMPLEMENTACIONES[nombre](ctx, args), False
    except ValueError as e:
        resultado = str(e), True
    except Exception:  # noqa: BLE001 - una falla de la base no debe tumbar la plática
        logger.exception("La herramienta %s falló", nombre)
        resultado = ("Hubo un problema del sistema. Discúlpate y ofrece que alguien del equipo le contacte.", True)
    logger.info("Herramienta %s %s -> %s", nombre, args, resultado[0][:200])
    return resultado
