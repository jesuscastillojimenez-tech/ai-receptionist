"""Limpia el texto antes de mandarlo a Kokoro.

El backend ya manda la `respuesta` lista para decirse (CONTRATOS 5.2), pero por seguridad aquí se quita lo que una voz
no debe leer (emojis, markdown, viñetas, ligas) y se reescriben cosas que espeak/Kokoro leen mal:
- horas "10:30" -> "diez y media de la mañana";
- teléfonos de 10 dígitos -> por pares ("cincuenta y cinco, doce, ...") en lugar de "cinco mil millones...";
- precios "$450" -> "450 pesos"; folios "C-0007" -> "C 0 0 0 7".
"""

from __future__ import annotations

import re
import unicodedata

_UNIDADES = ["cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve"]
_DIEZ_A_VEINTINUEVE = [
    "diez", "once", "doce", "trece", "catorce", "quince", "dieciséis", "diecisiete", "dieciocho", "diecinueve",
    "veinte", "veintiuno", "veintidós", "veintitrés", "veinticuatro", "veinticinco", "veintiséis", "veintisiete",
    "veintiocho", "veintinueve",
]
_DECENAS = {3: "treinta", 4: "cuarenta", 5: "cincuenta", 6: "sesenta", 7: "setenta", 8: "ochenta", 9: "noventa"}
_HORAS = ["doce", "una", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "once"]


def numero_a_palabras(n: int) -> str:
    """0 a 99 en palabras (lo que hace falta para minutos y pares de teléfono)."""
    if not 0 <= n <= 99:
        return str(n)
    if n < 10:
        return _UNIDADES[n]
    if n < 30:
        return _DIEZ_A_VEINTINUEVE[n - 10]
    decena, unidad = divmod(n, 10)
    return _DECENAS[decena] if unidad == 0 else f"{_DECENAS[decena]} y {_UNIDADES[unidad]}"


def _periodo(hora24: int) -> str:
    if hora24 == 0:
        return "de la noche"
    if hora24 < 6:
        return "de la madrugada"
    if hora24 < 12:
        return "de la mañana"
    if hora24 == 12:
        return "del día"
    if hora24 < 20:
        return "de la tarde"
    return "de la noche"


def hora_a_palabras(hora24: int, minutos: int, con_periodo: bool = True) -> str:
    """(16, 30) -> "cuatro y media de la tarde"."""
    texto = _HORAS[hora24 % 12]
    if minutos == 15:
        texto += " y cuarto"
    elif minutos == 30:
        texto += " y media"
    elif 0 < minutos < 30:
        texto += f" y {numero_a_palabras(minutos)}"
    elif minutos > 30:
        texto += f" {numero_a_palabras(minutos)}"
    if con_periodo:
        texto += f" {_periodo(hora24)}"
    return texto


_RE_HORA = re.compile(
    r"(?P<prev>\b(?:las|la)\s+)?"
    r"\b(?P<h>[01]?\d|2[0-3]):(?P<m>[0-5]\d)\b"
    r"(?:\s*(?P<ampm>[ap]\.?\s?m\.?)(?![a-záéíóúñ]))?"
    r"(?:\s*(?:hrs?\.?|horas|h)\b)?",
    re.IGNORECASE,
)
_RE_PERIODO_SIGUE = re.compile(r"^\s*(de la (mañana|tarde|noche|madrugada)|del día|de la medianoche)", re.IGNORECASE)


def _convertir_horas(texto: str) -> str:
    partes = []
    ultimo = 0
    for m in _RE_HORA.finditer(texto):
        hora, minutos = int(m.group("h")), int(m.group("m"))
        ampm = (m.group("ampm") or "").lower().replace(".", "").replace(" ", "")
        if ampm == "pm" and hora < 12:
            hora += 12
        elif ampm == "am" and hora == 12:
            hora = 0
        ya_trae_periodo = bool(_RE_PERIODO_SIGUE.match(texto[m.end():]))
        palabras = hora_a_palabras(hora, minutos, con_periodo=not ya_trae_periodo)
        previo = m.group("prev") or ""
        if previo:
            # "a las 1:00" -> "a la una"; "la 10:00" -> "las diez"
            articulo = "la" if hora % 12 == 1 else "las"
            if previo[0].isupper():
                articulo = articulo.capitalize()
            previo = f"{articulo} "
        partes.append(texto[ultimo : m.start()])
        partes.append(previo + palabras)
        ultimo = m.end()
    partes.append(texto[ultimo:])
    return "".join(partes)


def _par_a_palabras(par: str) -> str:
    if par.startswith("0"):
        return " ".join(_UNIDADES[int(d)] for d in par)
    return numero_a_palabras(int(par))


def _telefono_a_palabras(digitos: str) -> str:
    pares = [digitos[i : i + 2] for i in range(0, len(digitos), 2)]
    return ", ".join(_par_a_palabras(p) for p in pares)


_RE_TELEFONO = re.compile(r"(?<![\d$])(?:\+?52[\s.-]?)?(\d{2})[\s.-]?(\d{4})[\s.-]?(\d{4})(?![\d])")
_RE_TELEFONO_3_3_4 = re.compile(r"(?<![\d$])(\d{3})[\s.-](\d{3})[\s.-](\d{4})(?!\d)")
_RE_PRECIO = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?(?:\s*(?:MXN|M\.N\.|mxn|pesos))?")
_RE_MILES = re.compile(r"(?<=\d),(?=\d{3}\b)")
_RE_FOLIO = re.compile(r"\b([A-Z])-(\d{3,6})\b")
_RE_LIGA_MD = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_RE_URL = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_RE_CORREO = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
_RE_VINETA = re.compile(r"^\s*(?:[-*+•·▪●◦–—]|\d{1,2}[.)])\s+", re.MULTILINE)
_RE_TITULO = re.compile(r"^\s{0,3}#{1,6}\s*", re.MULTILINE)
_RE_CITA_MD = re.compile(r"^\s*>+\s?", re.MULTILINE)
_RE_LINEA_TABLA = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$", re.MULTILINE)
_RE_REGLA = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$", re.MULTILINE)

_ABREVIATURAS = [
    (r"\bDra\.", "doctora"),
    (r"\bDr\.", "doctor"),
    (r"\bSra\.", "señora"),
    (r"\bSr\.", "señor"),
    (r"\bAv\.", "avenida"),
    (r"\bCol\.", "colonia"),
    (r"\bC\.\s?P\.", "código postal"),
    (r"\b[Nn]o\.\s?(?=\d)", "número "),
    (r"\b[Nn]úm\.\s?(?=\d)", "número "),
    (r"\baprox\.", "aproximadamente"),
    (r"\b24\s?/\s?7\b", "a toda hora"),
    (r"(?<=\d)\s?min\b\.?", " minutos"),
    (r"(?<=\d)\s?hrs?\b\.?", " horas"),
    (r"(?<=\d)\s?kg\b\.?", " kilos"),
    (r"(?<=\d)\s?%", " por ciento"),
]


def _es_emoji_o_simbolo(c: str) -> bool:
    cp = ord(c)
    if c in "\u200d\u20e3" or 0xFE00 <= cp <= 0xFE0F or 0xE0020 <= cp <= 0xE007F or 0x1F3FB <= cp <= 0x1F3FF:
        return True
    return unicodedata.category(c) in ("So", "Cs", "Co", "Cn")


def quitar_emojis(texto: str) -> str:
    return "".join(" " if _es_emoji_o_simbolo(c) else c for c in texto)


def _quitar_markdown(texto: str) -> str:
    texto = re.sub(r"```[a-zA-Z]*", " ", texto)
    texto = _RE_LIGA_MD.sub(r"\1", texto)
    texto = _RE_URL.sub(" ", texto)
    texto = _RE_LINEA_TABLA.sub("", texto)
    texto = _RE_REGLA.sub("", texto)
    texto = _RE_TITULO.sub("", texto)
    texto = _RE_CITA_MD.sub("", texto)
    texto = _RE_VINETA.sub("", texto)
    texto = re.sub(r"(\*\*|__)(.+?)\1", r"\2", texto, flags=re.DOTALL)
    texto = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", texto)
    texto = re.sub(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])", r"\1", texto)
    texto = re.sub(r"~~(.+?)~~", r"\1", texto)
    texto = texto.replace("`", "")
    texto = texto.replace("|", ", ")
    texto = re.sub(r"[*#~^<>=\\]", " ", texto)
    return texto


def _unir_lineas(texto: str) -> str:
    lineas = [ln.strip() for ln in texto.splitlines()]
    salida = []
    for ln in lineas:
        if not ln:
            continue
        if salida and not re.search(r"[.?!,;:…]$", salida[-1]):
            salida[-1] += "."
        salida.append(ln)
    return " ".join(salida)


def _ordenar_puntuacion(texto: str) -> str:
    texto = re.sub(r"[\"“”«»]", "", texto)
    texto = re.sub(r"(?<![\w])\s*[-–—]+\s*(?![\w])|\s[–—]\s|\s-\s", ", ", texto)  # guiones sueltos = pausa
    texto = re.sub(r"[(\[{]", ", ", texto)
    texto = re.sub(r"[)\]}]", ", ", texto)
    texto = re.sub(r"\s+", " ", texto)
    texto = re.sub(r"\s+([.,;:?!…])", r"\1", texto)
    texto = re.sub(r",(\s*,)+", ",", texto)
    texto = re.sub(r",\s*([.?!;:])", r"\1", texto)
    texto = re.sub(r"([.?!])\s*,", r"\1", texto)
    texto = re.sub(r"\.{4,}", "…", texto)
    texto = re.sub(r"(?<!\.)\.\.(?!\.)", ".", texto)
    texto = re.sub(r"([¿¡])\s+", r"\1", texto)
    texto = re.sub(r"([.,;:?!…])(?=[^\s\d.,;:?!…])", r"\1 ", texto)
    texto = texto.strip(" ,;:")
    return texto.strip()


def partir_frases(texto: str, minimo: int = 30, maximo: int = 220, primera_maximo: int = 32) -> list[str]:
    """Parte el texto (ya limpio) en frases para que la primera suene lo antes posible.

    La primera frase puede ser corta ("Claro."); si es larga se corta en su primera coma, porque Kokoro en CPU tarda
    ~0.7 s por cada segundo de voz y la persona espera en silencio hasta que esté lista. Las demás se juntan si quedan
    muy cortas y se parten en comas si quedan muy largas.
    """
    if not texto:
        return []
    partes = [p.strip() for p in re.split(r"(?<=[.?!…])\s+", texto) if p.strip()]
    if partes and len(partes[0]) > primera_maximo:
        coma = partes[0].find(", ", 12)
        if 0 < coma < len(partes[0]) - 12:
            partes[0:1] = [partes[0][: coma + 1], partes[0][coma + 2 :]]
    cortadas: list[str] = []
    for p in partes:
        while len(p) > maximo:
            corte = p.rfind(", ", 0, maximo)
            if corte < minimo:
                corte = p.rfind(" ", 0, maximo)
            if corte <= 0:
                break
            cortadas.append(p[: corte + 1].strip())
            p = p[corte + 1 :].strip()
        if p:
            cortadas.append(p)
    frases: list[str] = []
    for p in cortadas:
        if len(frases) > 1 and len(frases[-1]) < minimo and len(frases[-1]) + len(p) <= maximo:
            frases[-1] = f"{frases[-1]} {p}"
        else:
            frases.append(p)
    return frases


def limpiar_para_voz(texto: str | None) -> str:
    """Deja el texto listo para que Kokoro lo diga en voz alta, en español de México."""
    if not texto:
        return ""
    texto = unicodedata.normalize("NFC", str(texto))
    texto = _quitar_markdown(texto)
    texto = _RE_CORREO.sub(lambda m: m.group(0).replace("@", " arroba ").replace(".", " punto "), texto)
    texto = quitar_emojis(texto)
    texto = _RE_FOLIO.sub(lambda m: f"{m.group(1)} {' '.join(m.group(2))}", texto)
    texto = _RE_TELEFONO.sub(lambda m: _telefono_a_palabras("".join(m.groups())), texto)
    texto = _RE_TELEFONO_3_3_4.sub(lambda m: _telefono_a_palabras("".join(m.groups())), texto)
    # Rangos de horas: "9:00-20:00" -> "9:00 a 20:00"
    texto = re.sub(r"(?<=\d:\d\d)\s*[-–]\s*(?=\d{1,2}:\d\d)", " a ", texto)
    texto = _convertir_horas(texto)

    def _precio(m: re.Match) -> str:
        pesos = m.group(1).replace(",", "")
        centavos = (m.group(2) or "").ljust(2, "0") if m.group(2) else ""
        if centavos and int(centavos):
            return f"{pesos} pesos con {int(centavos)} centavos"
        return f"{pesos} pesos"

    texto = _RE_PRECIO.sub(_precio, texto)
    texto = re.sub(r"(?<=\d)\s*(?:MXN|M\.N\.)", " pesos", texto)
    texto = _RE_MILES.sub("", texto)
    for patron, reemplazo in _ABREVIATURAS:
        texto = re.sub(patron, reemplazo, texto)
    texto = texto.replace("&", " y ")
    texto = re.sub(r"(?<=[A-Za-zÁÉÍÓÚáéíóúñÑ])/(?=[A-Za-zÁÉÍÓÚáéíóúñÑ])", " o ", texto)
    texto = _unir_lineas(texto)
    return _ordenar_puntuacion(texto)
