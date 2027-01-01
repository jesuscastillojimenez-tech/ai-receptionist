"""Urgencias (CONTRATOS.md 6.2): detector fijo sin IA, textos fijos y registro.

El detector corre ANTES de la IA. Prefiere equivocarse de más: una falsa alarma la resuelve una persona; una urgencia
que se escapa no.
"""
import logging
import re
from typing import Optional

from app.services import conversaciones, horarios, reloj, whatsapp_cloud
from app.services.datos import bd
from app.services.telefonos import numero_de_telefono_10, telefono_10
from app.services.texto import normalizar

logger = logging.getLogger(__name__)

# Se buscan en el texto normalizado (minúsculas y sin acentos)
_PATRONES = [
    # Respiración
    r"\bno (puede )?respira", r"\b(le )?cuesta (mucho )?respirar", r"\b(dificultad|problemas?) (para|al) respirar",
    r"\bse (esta )?ahog", r"\bencias? (muy )?(morad|blanc|azul|palid)", r"\blengua (morad|azul)",
    # Convulsiones y desmayos
    r"\bconvulsi", r"\bataque epilep", r"\bse desmay", r"\bperdio el conocimiento", r"\bno reacciona",
    r"\bno se (puede )?(levanta|parar|para\b|mover|mueve)", r"\bya no se (levanta|para|mueve)",
    # Golpes, atropellos, sangrado
    r"\batropell", r"\bsangr\w* mucho", r"\bmucha sangre", r"\bno (le )?(para|deja) de sangrar", r"\bhemorragia",
    r"\bse cayo de (la azotea|un segundo|un tercer|lo alto|una ventana|un balcon)", r"\bcaida (muy )?(fuerte|grave)",
    r"\bmordida (muy )?(grave|profunda|fuerte)", r"\belectrocut",
    # Envenenamiento
    r"\benvenen", r"\bveneno", r"\braticida", r"\bmata ?ratas", r"\bcomio chocolate", r"\bse comio (un |una |el |la |unos |unas |mi |su )?chocolate",
    r"\b(comio|trago|se comio|se trago|ingirio) (unas |mis |sus |las )?(pastillas|medicina|medicamento|ibuprofeno|paracetamol|cloro|anticongelante|insecticida|uvas|pasas)",
    # Orina y abdomen
    r"\bno (puede|ha podido|logra) (orinar|hacer pipi|hacer del baño)", r"\bno orina", r"\bno hace pipi",
    r"\b(abdomen|panza|pancita|barriga|estomago) (muy |bien )?(hinchad|dur|inflad)",
    # Vómito y diarrea con sangre
    r"\bvomit\w* (con )?sangre", r"\bdiarrea con sangre", r"\bpopo con sangre", r"\bheces con sangre",
    # Otros
    r"\bgolpe de calor", r"\bse trago", r"\btrago (un|una|algo)", r"\b(lleva|tiene) (mas de )?(una|1) hora pujando",
    r"\bse esta muriendo", r"\bse va a morir", r"\bse nos muere", r"\besta agonizando",
]
_DETECTOR = re.compile("|".join(f"(?:{p})" for p in _PATRONES))


def es_urgencia(texto: Optional[str]) -> bool:
    return bool(texto) and bool(_DETECTOR.search(normalizar(texto)))


def _direccion(negocio: dict) -> str:
    direccion = (negocio.get("direccion") or "").strip()
    referencias = (negocio.get("referencias") or "").strip()
    return f"{direccion} ({referencias})" if direccion and referencias else direccion


def telefono_guardia(negocio: dict) -> Optional[str]:
    return telefono_10(negocio.get("telefono_guardia")) or telefono_10(negocio.get("telefono"))


def _abierto_para_urgencias(negocio: dict) -> bool:
    if negocio.get("urgencias_24h", True):
        return True
    return horarios.esta_abierto(negocio.get("horario_citas"), reloj.ahora(), reloj.zona(negocio))


def texto_whatsapp(negocio: dict) -> str:
    direccion = _direccion(negocio) or "nuestra clínica"
    guardia = telefono_guardia(negocio)
    if _abierto_para_urgencias(negocio):
        texto = ("Por lo que me cuenta, esto es una urgencia. Tráigalo de inmediato, no necesita cita. "
                 f"Ya avisé al médico de guardia para que lo espere.\n\n📍 {direccion}")
    else:
        texto = ("Por lo que me cuenta, esto es una urgencia. En este momento la clínica está cerrada: por favor "
                 "llévelo de inmediato al hospital veterinario de 24 horas más cercano. Ya avisé al equipo.\n\n"
                 f"Nuestra dirección: {direccion}")
    if guardia:
        texto += f"\nTeléfono de guardia: {guardia}"
    return texto


def texto_llamada(negocio: dict) -> str:
    direccion = _direccion(negocio) or "nuestra clínica"
    if _abierto_para_urgencias(negocio):
        return ("Por lo que me cuenta, es una urgencia. Tráigalo de inmediato, no necesita cita. "
                f"Estamos en {direccion}. Le paso la llamada con el médico de guardia.")
    return ("Por lo que me cuenta, es una urgencia. En este momento la clínica está cerrada; llévelo de inmediato al "
            "hospital veterinario de veinticuatro horas más cercano. Le paso la llamada con el médico de guardia.")


def registrar(negocio: dict, conv: dict, canal: str, descripcion: str, nombre: str = "",
              telefono: str = "") -> tuple[dict, str]:
    """Crea la fila en `urgencias`, pone la conversación en URGENCIA y, en WhatsApp, avisa al médico de guardia.

    Devuelve (fila de la urgencia, aviso interno). El canal guarda el aviso como mensaje `sistema` DESPUÉS de mandar
    el texto al cliente, para que la plática se lea en orden en el panel.
    """
    nombre = (nombre or conv.get("nombre_contacto") or "").strip()
    tel = telefono_10(telefono) or conv.get("telefono") or ""
    urgencia = bd().crear_urgencia({
        "negocio_id": negocio["id"], "conversacion_id": conv["id"], "canal": canal, "nombre_dueno": nombre,
        "telefono": tel, "descripcion": (descripcion or "Urgencia").strip()[:1000],
    })
    conversaciones.cambiar(conv, estado=conversaciones.URGENCIA)
    if canal == "llamada":
        aviso = "Urgencia: se pasó la llamada al médico de guardia."
    else:
        aviso = "Urgencia: la recepcionista deja de contestar en esta plática hasta que alguien la devuelva al bot."
    if canal == "whatsapp":
        if _avisar_guardia(negocio, nombre, tel, descripcion):
            aviso += " Se avisó por WhatsApp al médico de guardia."
        else:
            aviso += " No se pudo avisar por WhatsApp al médico de guardia; el aviso quedó en el panel."
    return urgencia, aviso


def _avisar_guardia(negocio: dict, nombre: str, telefono: str, descripcion: str) -> bool:
    para = numero_de_telefono_10(negocio.get("telefono_guardia") or "")
    if not para:
        return False
    cuenta = whatsapp_cloud.cuenta_de_negocio(negocio["id"])
    if not cuenta:
        return False
    quien = " ".join(x for x in (nombre, f"({telefono})" if telefono else "") if x) or "Un cliente"
    texto = f"🚨 Urgencia en camino\n{quien}: {(descripcion or '').strip()[:500]}\nRevise el panel."
    return whatsapp_cloud.enviar_texto(cuenta, para, texto) is not None
