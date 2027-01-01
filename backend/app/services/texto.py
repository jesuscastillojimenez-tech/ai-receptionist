"""Formato de textos: fechas en español, precios, burbujas de WhatsApp y limpieza para voz."""
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

# Llaves de `horario_citas` (sin acentos, CONTRATOS.md sección 2)
DIAS = ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo")
DIAS_ES = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MESES_ES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
            "septiembre", "octubre", "noviembre", "diciembre")


def normalizar(texto: str) -> str:
    """Minúsculas, sin acentos y con un solo espacio (para comparar palabras)."""
    sin_acentos = "".join(c for c in unicodedata.normalize("NFD", texto or "") if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", sin_acentos.lower()).strip()


def fecha_larga(d: date | datetime) -> str:
    """'jueves 3 de diciembre'."""
    return f"{DIAS_ES[d.weekday()]} {d.day} de {MESES_ES[d.month - 1]}"


def hora_corta(momento: datetime) -> str:
    return momento.strftime("%H:%M")


def formato_precio(valor) -> str:
    """450 → '$450'; 450.5 → '$450.50'."""
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return f"${valor}"
    if numero == numero.to_integral_value():
        return f"${int(numero):,}"
    return f"${numero:,.2f}"


def partir_en_burbujas(texto: str, largo_minimo: int = 280) -> list[str]:
    """Los textos largos se mandan en 2-3 mensajes, cortando solo entre párrafos."""
    texto = (texto or "").strip()
    parrafos = [p.strip() for p in texto.split("\n\n") if p.strip()]
    if len(texto) <= largo_minimo or len(parrafos) < 2:
        return [texto] if texto else []
    if len(parrafos) <= 3:
        return parrafos
    return [parrafos[0], "\n\n".join(parrafos[1:-1]), parrafos[-1]]


_EMOJIS = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F900-\U0001F9FF\U00002B00-\U00002BFF"
    "\U0000FE0F\U0000200D\U000020E3\U00002190-\U000021FF\U00002300-\U000023FF]+"
)


def quitar_emojis(texto: str) -> str:
    return _EMOJIS.sub("", texto or "")


def limpiar_para_voz(texto: str) -> str:
    """Deja el texto listo para decirse en voz alta: sin emojis, listas ni formato."""
    limpio = quitar_emojis(texto)
    limpio = re.sub(r"(?m)^\s*(?:[-•*]|\d+[.)])\s+", "", limpio)   # viñetas y listas numeradas
    limpio = re.sub(r"[*_#`~>|]", "", limpio)                       # marcas de formato
    limpio = re.sub(r"\$\s?(\d[\d,]*(?:\.\d+)?)", r"\1 pesos", limpio)
    limpio = re.sub(r"\s*\n+\s*", ". ", limpio)
    limpio = re.sub(r"\.(\s*\.)+", ".", limpio)
    limpio = re.sub(r"([?!¿¡,:;])\.", r"\1", limpio)
    return re.sub(r"\s{2,}", " ", limpio).strip()
