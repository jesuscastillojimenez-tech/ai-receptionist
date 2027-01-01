"""Configuración del servicio de voz.

Lee `voz/.env` (CONTRATOS.md, sección 4). No hay valores "por defecto" para el negocio ni para la clave:
si faltan, la llamada no empieza (regla 9 del plan: nunca un negocio por defecto).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_MODELOS = RAIZ / "modelos"
CARPETA_REGISTROS = RAIZ / "registros"

# Archivos de Kokoro (release "model-files-v1.0" de thewh1teagle/kokoro-onnx).
KOKORO_MODELO = CARPETA_MODELOS / "kokoro-v1.0.onnx"
KOKORO_VOCES = CARPETA_MODELOS / "voices-v1.0.bin"
# Español latinoamericano de espeak-ng: pronuncia "cita" con s (seseo), como en México.
KOKORO_IDIOMA = "es-419"

DISPOSITIVOS_VALIDOS = ("auto", "cpu", "cuda")
MODOS_LLAMADA = ("live", "local")

# Gemini Live (Fase 2): un solo modelo oye, piensa y habla. Whisper + Kokoro quedan de respaldo.
LIVE_MODELO = "gemini-3.8-live"
LIVE_VOZ = "Sulafat"


def carpeta_whisper(modelo: str) -> Path:
    """Carpeta local del modelo de Whisper ya convertido para faster-whisper."""
    return CARPETA_MODELOS / f"faster-whisper-{modelo}"


@dataclass
class Config:
    backend_url: str = ""
    clave_interna: str = ""
    negocio_id: str = ""
    whisper_modelo: str = "small"
    whisper_dispositivo: str = "auto"
    kokoro_voz: str = "ef_dora"
    kokoro_velocidad: float = 1.0
    modo_llamada: str = "live"
    gemini_api_key: str = ""
    live_modelo: str = LIVE_MODELO
    live_voz: str = LIVE_VOZ
    archivo_latencias: Path | None = field(default_factory=lambda: CARPETA_REGISTROS / "latencias.csv")

    @property
    def live_activo(self) -> bool:
        """La llamada usa Gemini Live si hay llave y MODO_LLAMADA no es `local`."""
        return self.modo_llamada == "live" and bool(self.gemini_api_key)

    def faltantes(self) -> list[str]:
        """Variables que impiden empezar una llamada."""
        faltan = []
        if not self.backend_url:
            faltan.append("BACKEND_URL")
        if not self.clave_interna:
            faltan.append("CLAVE_INTERNA")
        if not self.negocio_id:
            faltan.append("NEGOCIO_ID")
        return faltan


def _flotante(valor: str | None, defecto: float) -> float:
    try:
        return float(valor) if valor not in (None, "") else defecto
    except ValueError:
        return defecto


def cargar_config(archivo_env: Path | None = None) -> Config:
    """Lee `voz/.env` (si existe) y las variables del sistema."""
    load_dotenv(archivo_env or RAIZ / ".env", override=False)
    dispositivo = (os.getenv("WHISPER_DISPOSITIVO") or "auto").strip().lower()
    if dispositivo not in DISPOSITIVOS_VALIDOS:
        dispositivo = "auto"
    velocidad = _flotante(os.getenv("KOKORO_VELOCIDAD"), 1.0)
    velocidad = min(max(velocidad, 0.5), 2.0)  # límite que acepta Kokoro
    modo = (os.getenv("MODO_LLAMADA") or "live").strip().lower()
    if modo not in MODOS_LLAMADA:
        modo = "live"
    return Config(
        backend_url=(os.getenv("BACKEND_URL") or "http://localhost:8000").strip().rstrip("/"),
        clave_interna=(os.getenv("CLAVE_INTERNA") or "").strip(),
        negocio_id=(os.getenv("NEGOCIO_ID") or "").strip(),
        whisper_modelo=(os.getenv("WHISPER_MODELO") or "small").strip(),
        whisper_dispositivo=dispositivo,
        kokoro_voz=(os.getenv("KOKORO_VOZ") or "ef_dora").strip(),
        kokoro_velocidad=velocidad,
        modo_llamada=modo,
        gemini_api_key=(os.getenv("GEMINI_API_KEY") or "").strip().strip('"').strip("'"),
        live_modelo=(os.getenv("LIVE_MODELO") or LIVE_MODELO).strip(),
        live_voz=(os.getenv("LIVE_VOZ") or LIVE_VOZ).strip(),
    )
