"""Dobles falsos para probar sin red y sin cargar Whisper ni Kokoro."""

from __future__ import annotations

import base64
import io
import json
from dataclasses import dataclass

import httpx
import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app.config import Config
from app.main import crear_app

NEGOCIO_DEMO = "00000000-0000-4000-8000-000000000001"
CLAVE = "clave-de-prueba-larga"
CONVERSACION = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
SALUDO = (
    "Hospital Veterinario Huellitas, le atiende Lucía, asistente virtual. Esta llamada puede grabarse. "
    "¿En qué le puedo ayudar?"
)


class WhisperFalso:
    descripcion = "Whisper falso"

    def __init__(self, texto: str | Exception = "quiero una cita para vacunar a mi perro mañana"):
        self.texto = texto
        self.llamadas: list[tuple[int, str | None]] = []

    def cargar(self) -> None:
        pass

    def transcribir(self, audio: np.ndarray, prompt: str | None = None) -> str:
        self.llamadas.append((len(audio), prompt))
        if isinstance(self.texto, Exception):
            raise self.texto
        return self.texto


class KokoroFalso:
    descripcion = "Kokoro falso"

    def __init__(self):
        self.textos: list[str] = []

    def cargar(self) -> None:
        pass

    def sintetizar(self, texto: str) -> tuple[np.ndarray, int]:
        self.textos.append(texto)
        return np.zeros(2400, dtype=np.float32), 24000


class BackendFalso:
    """Imita la API interna del backend (CONTRATOS 5.2) para un `httpx.MockTransport`."""

    def __init__(self):
        self.peticiones: list[httpx.Request] = []
        self.caido = False
        self.status_iniciar = 200
        self.status_turno = 200
        self.status_terminar = 200
        self.respuesta_turno = {
            "respuesta": "Claro. ¿A qué hora le acomoda mañana?",
            "accion": "SEGUIR",
            "telefono_transferencia": None,
        }
        self.resumen = "Agendó vacuna para Max el jueves 4 a las 10:00."
        # Gemini Live (CONTRATOS 5.2.1)
        self.urgencia_live = {"texto": "Por lo que me cuenta, es una urgencia. Tráigalo de inmediato.",
                              "telefono": "5511112222"}
        self.herramientas_live = {
            "terminar_llamada": {"resultado": "La llamada terminará después de tu despedida.", "error": False,
                                 "accion": "COLGAR", "telefono_transferencia": None},
        }
        self.mensajes_live: list[dict] = []
        self.usos_live: list[dict] = []

    def rutas(self) -> list[str]:
        return [p.url.path for p in self.peticiones]

    def cuerpo(self, i: int) -> dict:
        return json.loads(self.peticiones[i].content or b"null")

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.peticiones.append(request)
        if self.caido:
            raise httpx.ConnectError("Conexión rechazada", request=request)
        if request.method != "POST":
            return httpx.Response(405, json={"detail": "Método no permitido"})
        if request.headers.get("X-Clave-Interna") != CLAVE:
            return httpx.Response(401, json={"detail": "No autorizado"})
        ruta = request.url.path
        base = "/api/v1/interno/llamadas"
        if ruta == base:
            if self.status_iniciar != 200:
                return httpx.Response(self.status_iniciar, json={"detail": "Error al iniciar"})
            return httpx.Response(
                200,
                json={
                    "conversacion_id": CONVERSACION,
                    "saludo": SALUDO,
                    "negocio": {"nombre": "Hospital Veterinario Huellitas", "nombre_asistente": "Lucía"},
                },
            )
        if ruta == f"{base}/{CONVERSACION}/turno":
            if self.status_turno != 200:
                return httpx.Response(self.status_turno, json={"detail": "Error en el turno"})
            return httpx.Response(200, json=self.respuesta_turno)
        if ruta == f"{base}/{CONVERSACION}/terminar":
            if self.status_terminar != 200:
                return httpx.Response(self.status_terminar, json={"detail": "Error al terminar"})
            return httpx.Response(200, json={"resumen": self.resumen})
        if ruta == f"{base}/{CONVERSACION}/live":
            return httpx.Response(200, json={
                "sistema": "Eres Lucía, la recepcionista virtual de Hospital Veterinario Huellitas.",
                "herramientas": [
                    {"nombre": "consultar_disponibilidad", "descripcion": "Horarios libres",
                     "parametros": {"type": "object", "properties": {"fecha": {"type": "string"}},
                                    "required": ["fecha"]}},
                    {"nombre": "terminar_llamada", "descripcion": "Termina la llamada",
                     "parametros": {"type": "object", "properties": {}}},
                ],
                "saludo": SALUDO,
            })
        if ruta == f"{base}/{CONVERSACION}/live/mensaje":
            cuerpo = json.loads(request.content)
            self.mensajes_live.append(cuerpo)
            urgente = cuerpo["rol"] == "cliente" and "veneno" in cuerpo["texto"].lower()
            return httpx.Response(200, json={"urgencia": self.urgencia_live if urgente else None})
        if ruta == f"{base}/{CONVERSACION}/live/herramienta":
            cuerpo = json.loads(request.content)
            r = self.herramientas_live.get(cuerpo["nombre"], {
                "resultado": f"Resultado de {cuerpo['nombre']}", "error": False, "accion": "SEGUIR",
                "telefono_transferencia": None})
            return httpx.Response(200, json=r)
        if ruta == f"{base}/{CONVERSACION}/live/uso":
            self.usos_live.append(json.loads(request.content))
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404, json={"detail": "No existe"})


@dataclass
class Entorno:
    cliente: TestClient
    backend: BackendFalso
    whisper: WhisperFalso
    kokoro: KokoroFalso
    config: Config


def armar_entorno(tmp_path, conector_live=None, **config_extra) -> tuple[TestClient, BackendFalso, WhisperFalso,
                                                                        KokoroFalso, Config]:
    datos = dict(
        backend_url="http://backend.prueba",
        clave_interna=CLAVE,
        negocio_id=NEGOCIO_DEMO,
        archivo_latencias=tmp_path / "latencias.csv",
    )
    datos.update(config_extra)
    config = Config(**datos)
    backend, whisper, kokoro = BackendFalso(), WhisperFalso(), KokoroFalso()
    app = crear_app(config, whisper, kokoro, httpx.MockTransport(backend), conector_live=conector_live)
    return TestClient(app), backend, whisper, kokoro, config


@pytest.fixture
def entorno(tmp_path):
    cliente, backend, whisper, kokoro, config = armar_entorno(tmp_path)
    with cliente:
        yield Entorno(cliente, backend, whisper, kokoro, config)


def eventos(respuesta) -> list[dict]:
    """Las líneas NDJSON de una respuesta de /api/llamadas o /turno."""
    return [json.loads(linea) for linea in respuesta.text.splitlines() if linea.strip()]


def wav_de_prueba(segundos: float = 1.0, frecuencia: int = 16000) -> bytes:
    t = np.arange(int(segundos * frecuencia)) / frecuencia
    audio = (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    salida = io.BytesIO()
    sf.write(salida, audio, frecuencia, format="WAV", subtype="PCM_16")
    return salida.getvalue()


def es_wav(b64: str) -> bool:
    datos = base64.b64decode(b64)
    return datos[:4] == b"RIFF" and datos[8:12] == b"WAVE"
