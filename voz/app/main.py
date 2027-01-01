"""Servicio de voz en http://localhost:8001 (arranca con `uvicorn app.main:crear_app --factory --port 8001`).

API página <-> servidor (la decide este servicio; el backend no la ve):

| Método y ruta | Qué hace |
| --- | --- |
| `GET /llamada` | La página para hablar con la recepcionista |
| `GET /api/estado` | Si los modelos ya cargaron y qué falta configurar |
| `POST /api/llamadas` | Empieza la llamada en el backend y devuelve el saludo con su audio |
| `POST /api/llamadas/{id}/turno` | Recibe `audio` (WAV, multipart) o `texto` (formulario); devuelve la respuesta con audio |
| `POST /api/llamadas/{id}/terminar` | Termina la llamada en el backend y devuelve el resumen |
| `WS /api/live` | Llamada con Gemini Live: audio en tiempo real en los dos sentidos (ver `live.py`) |

Con `GEMINI_API_KEY` en `voz/.env` (y `MODO_LLAMADA` distinto de `local`), `/llamada` usa Gemini Live; si Live falla,
la página cambia a `/llamada?modo=local`, que usa Whisper + Kokoro con las rutas de abajo.

`/api/llamadas` y `/turno` contestan en NDJSON (una línea JSON por evento) para que la página empiece a reproducir la
primera frase mientras Kokoro todavía dice las demás:

1. `{"tipo": "llamada", ...}` (al iniciar) o `{"tipo": "respuesta", ...}` (en cada turno): textos y `accion`.
2. `{"tipo": "audio", "indice": 0, "texto": "...", "audio_wav_base64": "..."}`: una por frase.
3. `{"tipo": "fin", "tiempos": {...}}`: milisegundos de cada paso (transcribir, backend, sintetizar, total...).

Los errores al iniciar son JSON normal `{"detail": "...", "audio_wav_base64": "..."}` con su código HTTP.
"""

from __future__ import annotations

import asyncio
import base64
import csv
import json
import logging
import re
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator

import httpx
from fastapi import FastAPI, File, Form, Request, UploadFile, WebSocket
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .backend import ClienteBackend, ErrorBackend
from .config import Config, cargar_config
from .live import ConectorGemini, ConectorLive, PuenteLlamada, SaludosGuardados
from .motores import FRECUENCIA_WHISPER, MotorKokoro, MotorWhisper, Sintetizador, Transcriptor, a_wav, leer_audio
from .texto_voz import limpiar_para_voz, partir_frases

log = logging.getLogger("voz")

CARPETA_ESTATICO = Path(__file__).resolve().parent / "estatico"

FRASE_ERROR = "Perdón, tuve un problema, ¿me lo repite?"
FRASE_NO_ENTENDI = "Perdón, no le escuché bien, ¿me lo repite?"
FRASE_TERMINADA = "Esta llamada ya terminó. Gracias por llamar."
FRASE_NO_EXISTE = "No encuentro esta llamada. Por favor vuelva a marcar."
FRASE_MUCHOS_ERRORES = "Perdón, estoy teniendo problemas para atenderle. Por favor llame más tarde. Hasta luego."
FRASE_NO_DISPONIBLE = "Por el momento no podemos atender su llamada. Por favor intente más tarde."

MAX_BYTES_AUDIO = 10 * 1024 * 1024  # ~5 minutos de WAV a 16 kHz
MAX_SEGUNDOS_AUDIO = 60
ERRORES_ANTES_DE_COLGAR = 3
_RE_ID = re.compile(r"^[A-Za-z0-9-]{1,64}$")

COLUMNAS_LATENCIA = [
    "fecha", "conversacion", "paso", "audio_ms", "transcribir_ms", "backend_ms", "sintetizar_ms", "primer_audio_ms",
    "total_ms", "respuesta_audio_ms", "accion", "aviso", "whisper",
]


@dataclass
class EstadoLlamada:
    nombre_negocio: str = ""
    nombre_asistente: str = ""
    vacios: int = 0
    errores: int = 0
    terminada: bool = False
    inicio: float = field(default_factory=time.time)


def _ms(desde: float) -> int:
    return int((time.perf_counter() - desde) * 1000)


def _linea(datos: dict[str, Any]) -> bytes:
    return (json.dumps(datos, ensure_ascii=False) + "\n").encode("utf-8")


class Servicio:
    """Junta los motores de voz, el cliente del backend y el estado de las llamadas abiertas."""

    def __init__(self, config: Config, transcriptor: Transcriptor, sintetizador: Sintetizador, backend: ClienteBackend):
        self.config = config
        self.transcriptor = transcriptor
        self.sintetizador = sintetizador
        self.backend = backend
        self.llamadas: dict[str, EstadoLlamada] = {}
        self._listo = threading.Event()
        self._hilo: threading.Thread | None = None
        self._candado_carga = threading.Lock()
        self._candado_csv = threading.Lock()
        self.error_carga: str | None = None

    # ---------------------------------------------------------------------------------- modelos

    def _cargar(self) -> None:
        try:
            self.transcriptor.cargar()
            self.sintetizador.cargar()
        except Exception as e:  # noqa: BLE001 - se muestra en /api/estado
            log.exception("No se pudieron cargar los modelos de voz")
            self.error_carga = str(e)
        finally:
            self._listo.set()

    def empezar_carga(self) -> None:
        with self._candado_carga:
            if self._hilo is None:
                self._hilo = threading.Thread(target=self._cargar, name="carga-modelos", daemon=True)
                self._hilo.start()

    async def esperar_modelos(self, segundos: float = 240) -> bool:
        self.empezar_carga()
        if not self._listo.is_set():
            await asyncio.to_thread(self._listo.wait, segundos)
        return self.listo

    @property
    def cargando(self) -> bool:
        return not self._listo.is_set()

    @property
    def listo(self) -> bool:
        return self._listo.is_set() and self.error_carga is None

    # ------------------------------------------------------------------------------------- voz

    async def sintetizar(self, limpio: str) -> tuple[str | None, int, int]:
        """Texto ya limpio -> (WAV en base64, ms que tardó Kokoro, ms que dura el audio). Sin audio si falla."""
        if not limpio or not self.listo:
            return None, 0, 0
        inicio = time.perf_counter()
        try:
            audio, frecuencia = await asyncio.to_thread(self.sintetizador.sintetizar, limpio)
            wav = a_wav(audio, frecuencia)
        except Exception:  # noqa: BLE001 - la página muestra el texto y lo dice con la voz del navegador
            log.exception("Kokoro no pudo decir: %r", limpio)
            return None, _ms(inicio), 0
        return base64.b64encode(wav).decode("ascii"), _ms(inicio), int(len(audio) / frecuencia * 1000)

    async def flujo(
        self,
        primera: dict[str, Any],
        texto: str,
        conversacion: str,
        paso: str,
        tiempos: dict[str, int],
        inicio: float,
    ) -> AsyncIterator[bytes]:
        """Manda la línea de textos, luego el audio frase por frase y al final los tiempos."""
        yield _linea(primera)
        sintetizar_ms = dur_ms = 0
        primer_audio_ms: int | None = None
        for i, frase in enumerate(partir_frases(limpiar_para_voz(texto))):
            audio, ms, dur = await self.sintetizar(frase)
            sintetizar_ms += ms
            dur_ms += dur
            if audio:
                if primer_audio_ms is None:
                    primer_audio_ms = _ms(inicio)
                yield _linea({"tipo": "audio", "indice": i, "texto": frase, "audio_wav_base64": audio})
        tiempos.update(
            sintetizar_ms=sintetizar_ms,
            total_ms=_ms(inicio),
            respuesta_audio_ms=dur_ms,
        )
        if primer_audio_ms is not None:
            tiempos["primer_audio_ms"] = primer_audio_ms
        self.registrar(conversacion, paso, tiempos, primera.get("accion", ""), primera.get("aviso", ""))
        yield _linea({"tipo": "fin", "tiempos": tiempos})

    def prompt_whisper(self, estado: EstadoLlamada) -> str:
        nombre = estado.nombre_negocio or "la veterinaria"
        return f"Llamada a {nombre}. Cita, vacuna, consulta, perro, gato."

    # -------------------------------------------------------------------------------- registro

    def registrar(self, conversacion: str, paso: str, tiempos: dict[str, int], accion: str = "", aviso: str = "") -> None:
        """Deja los tiempos en la consola y en `voz/registros/latencias.csv` (para medir en la Fase 3)."""
        fila = {
            "fecha": datetime.now().astimezone().isoformat(timespec="seconds"),
            "conversacion": conversacion[:8],
            "paso": paso,
            **{k: tiempos.get(k, "") for k in COLUMNAS_LATENCIA if k.endswith("_ms")},
            "accion": accion,
            "aviso": aviso,
            "whisper": getattr(self.transcriptor, "descripcion", ""),
        }
        detalle = " | ".join(f"{k.removesuffix('_ms')} {v} ms" for k, v in tiempos.items() if k.endswith("_ms"))
        log.info("[%s] %s | %s%s", conversacion[:8], paso, detalle, f" | {accion}" if accion else "")
        archivo = self.config.archivo_latencias
        if not archivo:
            return
        try:
            with self._candado_csv:
                archivo.parent.mkdir(parents=True, exist_ok=True)
                nuevo = not archivo.exists()
                with open(archivo, "a", newline="", encoding="utf-8") as f:
                    escritor = csv.DictWriter(f, fieldnames=COLUMNAS_LATENCIA)
                    if nuevo:
                        escritor.writeheader()
                    escritor.writerow(fila)
        except OSError as e:
            log.warning("No se pudo escribir %s: %s", archivo, e)


def _error(status: int, detalle: str, audio: str | None = None) -> JSONResponse:
    cuerpo: dict[str, Any] = {"detail": detalle}
    if audio:
        cuerpo["audio_wav_base64"] = audio
    return JSONResponse(status_code=status, content=cuerpo)


def _mensaje_error_inicio(e: ErrorBackend) -> tuple[int, str]:
    if e.sin_conexion:
        return 503, "No se pudo conectar con el backend. Revise que esté encendido y que BACKEND_URL sea correcta."
    if e.status == 401:
        return 502, "El backend rechazó la clave. CLAVE_INTERNA debe ser la misma en backend/.env y voz/.env."
    if e.status == 404:
        return 404, "No existe el negocio de NEGOCIO_ID en voz/.env."
    if e.status == 409:
        return 409, "La recepcionista está apagada para este negocio. Actívela desde el panel."
    return 502, f"El backend tuvo un problema al empezar la llamada ({e.status}): {e.detalle}"


def _configurar_registro() -> None:
    if not log.handlers:
        manejador = logging.StreamHandler()
        manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S"))
        log.addHandler(manejador)
        log.setLevel(logging.INFO)
        log.propagate = False


def crear_app(
    config: Config | None = None,
    transcriptor: Transcriptor | None = None,
    sintetizador: Sintetizador | None = None,
    transporte_backend: httpx.AsyncBaseTransport | None = None,
    cargar_al_arrancar: bool = True,
    conector_live: ConectorLive | None = None,
) -> FastAPI:
    """Arma la app. Las pruebas pasan motores falsos, un `httpx.MockTransport` como backend y un Gemini Live falso."""
    _configurar_registro()
    config = config or cargar_config()
    servicio = Servicio(
        config,
        transcriptor or MotorWhisper(config.whisper_modelo, config.whisper_dispositivo),
        sintetizador or MotorKokoro(config.kokoro_voz, config.kokoro_velocidad),
        ClienteBackend(config.backend_url, config.clave_interna, transporte=transporte_backend),
    )
    if conector_live is None and config.live_activo:
        conector_live = ConectorGemini(config.gemini_api_key, config.live_modelo, config.live_voz)
    live_activo = conector_live is not None and config.modo_llamada == "live"

    @asynccontextmanager
    async def ciclo(_app: FastAPI):
        faltan = config.faltantes()
        if faltan:
            log.warning("Falta configurar en voz/.env: %s", ", ".join(faltan))
        if cargar_al_arrancar:
            servicio.empezar_carga()
        yield

    app = FastAPI(title="Recepcionista: voz", lifespan=ciclo)
    app.state.servicio = servicio
    app.mount("/estatico", StaticFiles(directory=CARPETA_ESTATICO), name="estatico")
    sin_cache = {"Cache-Control": "no-cache"}

    def ndjson(contenido: AsyncIterator[bytes]) -> StreamingResponse:
        return StreamingResponse(contenido, media_type="application/x-ndjson", headers=sin_cache)

    @app.get("/", include_in_schema=False)
    async def raiz():
        return RedirectResponse("/llamada")

    @app.get("/llamada", include_in_schema=False)
    async def pagina_llamada(request: Request):
        if not live_activo or request.query_params.get("modo") == "local":
            return FileResponse(CARPETA_ESTATICO / "llamada.html", media_type="text/html", headers=sin_cache)
        html = (CARPETA_ESTATICO / "llamada.html").read_text(encoding="utf-8")
        return HTMLResponse(html.replace("/estatico/llamada.js", "/estatico/llamada_live.js"), headers=sin_cache)

    @app.get("/api/estado")
    async def estado():
        return {
            "listo": servicio.listo,
            "cargando": servicio.cargando,
            "error": servicio.error_carga,
            "faltan": config.faltantes(),
            "whisper": getattr(servicio.transcriptor, "descripcion", ""),
            "kokoro": getattr(servicio.sintetizador, "descripcion", ""),
            "live": {"activo": live_activo, "descripcion": getattr(conector_live, "descripcion", "")},
        }

    @app.websocket("/api/live")
    async def llamada_live(ws: WebSocket):
        if not live_activo or config.faltantes():
            await ws.accept()
            detalle = ("Falta configurar " + ", ".join(config.faltantes()) + " en voz/.env." if config.faltantes()
                       else "La voz en línea está apagada (falta GEMINI_API_KEY o MODO_LLAMADA=local).")
            await ws.send_text(json.dumps({"tipo": "error", "detalle": detalle, "respaldo": not config.faltantes()},
                                          ensure_ascii=False))
            await ws.close()
            return
        saludos = SaludosGuardados(
            config.archivo_latencias.parent / "saludos_live" if config.archivo_latencias else None,
            getattr(conector_live, "modelo", ""), getattr(conector_live, "voz", ""))
        await PuenteLlamada(ws, servicio.backend, conector_live, config.negocio_id, servicio.registrar,
                            saludos).atender()

    @app.post("/api/llamadas")
    async def iniciar():
        inicio = time.perf_counter()
        faltan = config.faltantes()
        if faltan:
            return _error(503, f"Falta configurar {', '.join(faltan)} en voz/.env.")
        if not await servicio.esperar_modelos():
            return _error(503, f"La voz no está lista: {servicio.error_carga or 'los modelos siguen cargando'}.")
        t = time.perf_counter()
        try:
            datos = await servicio.backend.iniciar_llamada(config.negocio_id)
        except ErrorBackend as e:
            status, detalle = _mensaje_error_inicio(e)
            audio, _, _ = await servicio.sintetizar(limpiar_para_voz(FRASE_NO_DISPONIBLE))
            return _error(status, detalle, audio)
        tiempos = {"backend_ms": _ms(t)}
        cid = datos["conversacion_id"]
        servicio.llamadas[cid] = EstadoLlamada(
            nombre_negocio=datos["negocio"]["nombre"], nombre_asistente=datos["negocio"]["nombre_asistente"]
        )
        primera = {"tipo": "llamada", **datos}
        return ndjson(servicio.flujo(primera, datos["saludo"], cid, "saludo", tiempos, inicio))

    @app.post("/api/llamadas/{conversacion_id}/turno")
    async def turno(
        conversacion_id: str,
        audio: UploadFile | None = File(None),
        texto: str | None = Form(None),
    ):
        inicio = time.perf_counter()
        if not _RE_ID.match(conversacion_id):
            return _error(400, "La llamada no es válida.")
        llamada = servicio.llamadas.setdefault(conversacion_id, EstadoLlamada())
        tiempos: dict[str, int] = {}

        def contestar(respuesta: str, accion: str, aviso: str = "", telefono: str | None = None,
                      texto_usuario: str = "") -> StreamingResponse:
            if accion in ("TRANSFERIR", "COLGAR"):
                llamada.terminada = True
            primera = {
                "tipo": "respuesta",
                "texto_usuario": texto_usuario,
                "respuesta": respuesta,
                "accion": accion,
                "telefono_transferencia": telefono,
                "aviso": aviso,
            }
            return ndjson(servicio.flujo(primera, respuesta, conversacion_id, "turno", tiempos, inicio))

        if llamada.terminada:
            return contestar("", "COLGAR", "llamada_terminada")
        if not await servicio.esperar_modelos(30):
            return _error(503, f"La voz no está lista: {servicio.error_carga or 'los modelos siguen cargando'}.")

        dicho = (texto or "").strip()
        if audio is not None:
            datos = await audio.read(MAX_BYTES_AUDIO + 1)
            if len(datos) > MAX_BYTES_AUDIO:
                return _error(413, "El audio es demasiado largo.")
            try:
                muestras = await asyncio.to_thread(leer_audio, datos)
            except Exception:  # noqa: BLE001
                log.exception("No se pudo leer el audio que mandó la página")
                return contestar(FRASE_NO_ENTENDI, "SEGUIR", "audio_no_valido")
            muestras = muestras[: MAX_SEGUNDOS_AUDIO * FRECUENCIA_WHISPER]
            tiempos["audio_ms"] = int(len(muestras) / FRECUENCIA_WHISPER * 1000)
            t = time.perf_counter()
            try:
                dicho = await asyncio.to_thread(servicio.transcriptor.transcribir, muestras,
                                                servicio.prompt_whisper(llamada))
            except Exception:  # noqa: BLE001
                log.exception("Whisper falló")
                tiempos["transcribir_ms"] = _ms(t)
                return contestar(FRASE_NO_ENTENDI, "SEGUIR", "error_transcribir")
            tiempos["transcribir_ms"] = _ms(t)

        if not dicho:
            llamada.vacios += 1
            if llamada.vacios >= 2:
                llamada.vacios = 0
                return contestar(FRASE_NO_ENTENDI, "SEGUIR", "no_se_entendio")
            return contestar("", "SEGUIR", "sin_voz")
        llamada.vacios = 0

        t = time.perf_counter()
        try:
            r = await servicio.backend.turno(conversacion_id, dicho)
        except ErrorBackend as e:
            tiempos["backend_ms"] = _ms(t)
            if e.status == 409:
                return contestar(FRASE_TERMINADA, "COLGAR", "llamada_terminada", texto_usuario=dicho)
            if e.status == 404:
                return contestar(FRASE_NO_EXISTE, "COLGAR", "llamada_no_existe", texto_usuario=dicho)
            llamada.errores += 1
            if llamada.errores >= ERRORES_ANTES_DE_COLGAR:
                return contestar(FRASE_MUCHOS_ERRORES, "COLGAR", "error_backend", texto_usuario=dicho)
            return contestar(FRASE_ERROR, "SEGUIR", "error_backend", texto_usuario=dicho)
        tiempos["backend_ms"] = _ms(t)
        llamada.errores = 0
        return contestar(r["respuesta"], r["accion"], "", r["telefono_transferencia"], texto_usuario=dicho)

    @app.post("/api/llamadas/{conversacion_id}/terminar")
    async def terminar(conversacion_id: str):
        if not _RE_ID.match(conversacion_id):
            return _error(400, "La llamada no es válida.")
        llamada = servicio.llamadas.pop(conversacion_id, None)
        t = time.perf_counter()
        try:
            r = await servicio.backend.terminar(conversacion_id)
        except ErrorBackend as e:
            if e.status == 404:
                return _error(404, "No se encontró la llamada para sacar el resumen.")
            return _error(502, "No se pudo obtener el resumen de la llamada.")
        tiempos = {"backend_ms": _ms(t)}
        servicio.registrar(conversacion_id, "terminar", tiempos)
        duracion = int(time.time() - llamada.inicio) if llamada else None
        return {"resumen": r["resumen"], "duracion_segundos": duracion, "tiempos": tiempos}

    return app
