"""Motores de voz: Whisper (escuchar) y Kokoro (hablar), los dos en la laptop.

Se cargan una sola vez. Las pruebas no los usan: inyectan motores falsos con la misma forma
(`cargar()`, `descripcion`, `transcribir(audio, prompt)` y `sintetizar(texto)`).
"""

from __future__ import annotations

import ctypes
import io
import logging
import os
import re
import sys
import threading
import time
from typing import Protocol

import numpy as np
import soundfile as sf

from .config import KOKORO_IDIOMA, KOKORO_MODELO, KOKORO_VOCES, carpeta_whisper

log = logging.getLogger("voz.motores")

FRECUENCIA_WHISPER = 16000

# Frases que Whisper "inventa" con ruido o silencio (vienen de subtítulos de internet).
# Ojo: "Gracias." a secas NO se filtra (la gente sí lo dice al despedirse), ni los correos con ".com".
_ALUCINACIONES = re.compile(
    r"subt[ií]tulos (realizados|hechos|por)|amara\.org|gracias por ver|suscr[ií]bete|suscr[ií]banse|"
    r"like y suscr|m[uú]sica de fondo|^\W*(m[uú]sica|aplausos)\W*$",
    re.IGNORECASE,
)


class Transcriptor(Protocol):
    descripcion: str

    def cargar(self) -> None: ...

    def transcribir(self, audio: np.ndarray, prompt: str | None = None) -> str: ...


class Sintetizador(Protocol):
    descripcion: str

    def cargar(self) -> None: ...

    def sintetizar(self, texto: str) -> tuple[np.ndarray, int]: ...


# --------------------------------------------------------------------------------------------- audio


def leer_audio(datos: bytes) -> np.ndarray:
    """Bytes de audio (WAV de la página, u otro formato) -> float32 mono a 16 kHz."""
    try:
        audio, frecuencia = sf.read(io.BytesIO(datos), dtype="float32", always_2d=True)
        audio = audio.mean(axis=1)
    except Exception:  # noqa: BLE001 - no es WAV/FLAC/OGG: se intenta con PyAV (webm, mp4, etc.)
        from faster_whisper.audio import decode_audio

        return decode_audio(io.BytesIO(datos), sampling_rate=FRECUENCIA_WHISPER).astype(np.float32)
    if frecuencia != FRECUENCIA_WHISPER and len(audio):
        n = int(round(len(audio) * FRECUENCIA_WHISPER / frecuencia))
        audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
    return np.ascontiguousarray(audio, dtype=np.float32)


def a_wav(audio: np.ndarray, frecuencia: int) -> bytes:
    """float32 -> WAV de 16 bits (lo que reproduce la página)."""
    salida = io.BytesIO()
    sf.write(salida, np.clip(audio, -1.0, 1.0), frecuencia, format="WAV", subtype="PCM_16")
    return salida.getvalue()


# ------------------------------------------------------------------------------------------- Whisper

_dlls_nvidia_listas = False


def preparar_dlls_nvidia() -> list[str]:
    """Hace visibles para ctranslate2 las DLL de cuBLAS y cuDNN instaladas con pip (requirements-gpu.txt).

    En Windows, ctranslate2 carga cuBLAS/cuDNN con LoadLibrary al transcribir por primera vez; sin esto no las
    encuentra y Whisper se queda en el procesador. Devuelve las carpetas agregadas (vacío si no están instaladas).
    """
    global _dlls_nvidia_listas
    if _dlls_nvidia_listas or sys.platform != "win32":
        return []
    _dlls_nvidia_listas = True
    try:
        import nvidia  # paquete "espacio de nombres" que crean nvidia-cublas-cu12 / nvidia-cudnn-cu12
    except ImportError:
        return []
    agregadas = []
    for base in getattr(nvidia, "__path__", []):
        for sub in ("cublas", "cudnn", "cuda_nvrtc"):
            carpeta = os.path.join(base, sub, "bin")
            if os.path.isdir(carpeta):
                os.add_dll_directory(carpeta)
                os.environ["PATH"] = carpeta + os.pathsep + os.environ.get("PATH", "")
                agregadas.append(carpeta)
    return agregadas


class MotorWhisper:
    """faster-whisper en español, con el filtro de voz (VAD) de Silero que trae la librería."""

    def __init__(self, modelo: str = "small", dispositivo: str = "auto"):
        self.modelo = modelo
        self.dispositivo_pedido = dispositivo
        self.dispositivo = ""
        self.tipo_calculo = ""
        self._modelo = None
        self._candado = threading.Lock()
        self.descripcion = f"Whisper {modelo} (sin cargar)"

    def _crear(self, dispositivo: str, tipo: str):
        if dispositivo == "cuda":
            preparar_dlls_nvidia()
        from faster_whisper import WhisperModel

        carpeta = carpeta_whisper(self.modelo)
        if not (carpeta / "model.bin").exists():
            raise FileNotFoundError(
                f"No está el modelo de Whisper en {carpeta}. Corre: .venv\\Scripts\\python descargar_modelos.py"
            )
        # En la Ryzen 5 7235HS (8 hilos) usar todos fue ~20 % más rápido que usar 4.
        hilos = os.cpu_count() or 4
        modelo = WhisperModel(str(carpeta), device=dispositivo, compute_type=tipo, cpu_threads=hilos)
        # Prueba de arranque: en CUDA las librerías (cuBLAS) solo se cargan al transcribir por primera vez.
        list(modelo.transcribe(np.zeros(FRECUENCIA_WHISPER, dtype=np.float32), language="es", beam_size=1)[0])
        return modelo

    def cargar(self) -> None:
        if self._modelo is not None:
            return
        inicio = time.perf_counter()
        intentos = {"cuda": [("cuda", "float16")], "cpu": [("cpu", "int8")]}.get(
            self.dispositivo_pedido, [("cuda", "float16"), ("cpu", "int8")]
        )
        ultimo_error: Exception | None = None
        for dispositivo, tipo in intentos:
            try:
                self._modelo = self._crear(dispositivo, tipo)
                self.dispositivo, self.tipo_calculo = dispositivo, tipo
                break
            except FileNotFoundError:
                raise
            except Exception as e:  # noqa: BLE001
                ultimo_error = e
                log.warning("Whisper no pudo usar %s (%s): %s", dispositivo, tipo, e)
        if self._modelo is None:
            raise RuntimeError(f"No se pudo cargar Whisper: {ultimo_error}")
        self.descripcion = f"Whisper {self.modelo} en {self.dispositivo} ({self.tipo_calculo})"
        log.info("%s cargado en %.1f s", self.descripcion, time.perf_counter() - inicio)

    def transcribir(self, audio: np.ndarray, prompt: str | None = None) -> str:
        if self._modelo is None:
            self.cargar()
        with self._candado:
            segmentos, _info = self._modelo.transcribe(
                audio,
                language="es",
                task="transcribe",
                beam_size=5 if self.dispositivo == "cuda" else 1,  # en CPU, 1 da el mismo texto y es más rápido
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500, "speech_pad_ms": 300},
                condition_on_previous_text=False,
                without_timestamps=True,
                temperature=[0.0, 0.4],
                initial_prompt=prompt or None,
            )
            textos = []
            for s in segmentos:
                if s.no_speech_prob > 0.6 and s.avg_logprob < -1.0:
                    continue
                textos.append(s.text.strip())
        texto = re.sub(r"\s+", " ", " ".join(textos)).strip()
        if _ALUCINACIONES.search(texto):
            log.info("Whisper devolvió una frase de relleno, se ignora: %r", texto)
            return ""
        return texto


# -------------------------------------------------------------------------------------------- Kokoro


def _ruta_corta_windows(ruta: str) -> str:
    """Ruta 8.3 (solo ASCII) en Windows; la original si no se puede."""
    buf = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(ruta, buf, 1024)  # type: ignore[attr-defined]
    return buf.value if 0 < n < 1024 else ruta


def _parchar_espeak_en_windows() -> None:
    """espeak-ng abre sus datos con fopen (código ANSI) y phonemizer le pasa la ruta en UTF-8.

    Con "Jesús" en la ruta, espeak no encuentra `phontab`. Se le pasa la ruta corta de Windows (8.3), que es ASCII.
    """
    if sys.platform != "win32":
        return
    import phonemizer.backend.espeak.api as api

    if getattr(api.EspeakAPI, "_ruta_corta_parchada", False):
        return
    original = api.EspeakAPI.__init__

    def __init__(self, library, data_path):  # noqa: N807
        if data_path is not None and not str(data_path).isascii():
            data_path = _ruta_corta_windows(str(data_path))
        original(self, library, data_path)

    api.EspeakAPI.__init__ = __init__
    api.EspeakAPI._ruta_corta_parchada = True


class MotorKokoro:
    """kokoro-onnx (CPU) con voz en español."""

    def __init__(self, voz: str = "ef_dora", velocidad: float = 1.0, idioma: str = KOKORO_IDIOMA):
        self.voz = voz
        self.velocidad = velocidad
        self.idioma = idioma
        self._kokoro = None
        self._candado = threading.Lock()
        self.descripcion = f"Kokoro {voz} (sin cargar)"

    def cargar(self) -> None:
        if self._kokoro is not None:
            return
        for archivo in (KOKORO_MODELO, KOKORO_VOCES):
            if not archivo.exists():
                raise FileNotFoundError(
                    f"Falta {archivo}. Corre: .venv\\Scripts\\python descargar_modelos.py"
                )
        inicio = time.perf_counter()
        _parchar_espeak_en_windows()
        from kokoro_onnx import Kokoro

        kokoro = Kokoro(str(KOKORO_MODELO), str(KOKORO_VOCES))
        if self.voz not in kokoro.get_voices():
            raise ValueError(f"La voz KOKORO_VOZ={self.voz} no existe en Kokoro")
        kokoro.create("Listo.", voice=self.voz, speed=self.velocidad, lang=self.idioma)  # calienta el modelo
        self._kokoro = kokoro
        self.descripcion = f"Kokoro {self.voz} ({self.idioma}, velocidad {self.velocidad})"
        log.info("%s cargado en %.1f s", self.descripcion, time.perf_counter() - inicio)

    def sintetizar(self, texto: str) -> tuple[np.ndarray, int]:
        if self._kokoro is None:
            self.cargar()
        with self._candado:
            audio, frecuencia = self._kokoro.create(texto, voice=self.voz, speed=self.velocidad, lang=self.idioma)
        # Un respiro de 150 ms al final: separa las frases y evita que el navegador corte la última sílaba.
        audio = np.concatenate([audio.astype(np.float32), np.zeros(int(frecuencia * 0.15), dtype=np.float32)])
        return audio, frecuencia
