"""Llamada con Gemini Live: puente entre la página (WebSocket `/api/live`) y Gemini Live.

Gemini Live oye, piensa y habla en un solo modelo, con la voz Sulafat. El backend sigue mandando: da las
instrucciones y las herramientas, ejecuta cada herramienta (agenda, urgencias, colgar) y guarda lo que se dijo.

Mensajes página -> servidor:
- binario: audio del micrófono, PCM de 16 bits, mono, 16 kHz.
- texto JSON: `{"tipo": "colgar"}` o `{"tipo": "latencia", "ms": 850}` (lo que tardó en contestar, medido en la página).

Mensajes servidor -> página:
- binario: voz de la recepcionista, PCM de 16 bits, mono, 24 kHz.
- `{"tipo": "llamada", "conversacion_id", "saludo", "negocio"}` al empezar.
- `{"tipo": "texto", "quien": "persona" | "recepcionista", "texto"}`: lo que se va diciendo (llega en pedacitos).
- `{"tipo": "cerrar", "quien"}`: terminó lo que dijo esa persona.
- `{"tipo": "pensando"}`: la recepcionista está usando una herramienta (revisando la agenda).
- `{"tipo": "interrumpido"}`: la persona la interrumpió; la página calla el audio que tenía pendiente.
- `{"tipo": "turno_fin"}`: la recepcionista terminó de hablar.
- `{"tipo": "accion", "accion": "TRANSFERIR" | "COLGAR", "telefono"}`: al terminar de hablar, la llamada acaba.
- `{"tipo": "error", "detalle", "respaldo"}`: con `respaldo` la página puede usar Whisper + Kokoro.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Protocol

from fastapi import WebSocket, WebSocketDisconnect

from .backend import ClienteBackend, ErrorBackend
from .config import CARPETA_REGISTROS

log = logging.getLogger("voz.live")

FRECUENCIA_ENTRADA = 16000
FRECUENCIA_SALIDA = 24000
ESPERA_FINAL_SEG = 15.0  # Después de TRANSFERIR/COLGAR, lo máximo que se espera a que termine de hablar
ESPERA_COLGAR_CALLADA_SEG = 3.0  # Si después de terminar_llamada ya no dice nada, se cuelga a los 3 s
MAX_BYTES_AUDIO_PAGINA = 64000  # Un mensaje de audio de la página (~2 s)
BYTES_POR_PAQUETE_SALUDO = FRECUENCIA_SALIDA * 2 // 2  # El saludo guardado se manda en pedazos de 0.5 s
CARPETA_SALUDOS = CARPETA_REGISTROS / "saludos_live"

# Precio de pago de Gemini Live (USD por millón de tokens, ai.google.dev/gemini-api/docs/pricing, 30/11/2026).
# En el nivel gratuito cuesta $0: esto es lo que costaría pagando.
PRECIO_ENTRADA = {"AUDIO": 3.00, "TEXT": 0.75}
PRECIO_SALIDA = {"AUDIO": 12.00, "TEXT": 4.50}

FRASE_ERROR_HERRAMIENTA = "Hubo un problema del sistema. Discúlpate y ofrece que alguien del equipo le contacte."


# ------------------------------------------------------------------------------------------- eventos de Gemini

@dataclass
class Evento:
    """Lo que manda Gemini Live, ya simplificado. `tipo`: audio | persona | recepcionista | interrumpido |
    turno_fin | herramientas | uso | se_va."""

    tipo: str
    datos: Any = None


@dataclass
class Llamada:
    id: str
    nombre: str
    args: dict[str, Any]


class SesionLive(Protocol):
    async def enviar_audio(self, pcm16: bytes) -> None: ...
    async def enviar_texto(self, texto: str) -> None: ...
    async def responder_herramientas(self, respuestas: list[tuple[Llamada, dict[str, Any]]]) -> None: ...
    def eventos(self) -> AsyncIterator[Evento]: ...


class ConectorLive(Protocol):
    descripcion: str

    def conectar(self, sistema: str, herramientas: list[dict[str, Any]]) -> contextlib.AbstractAsyncContextManager[SesionLive]: ...


class SesionGemini:
    """Envuelve la sesión de google-genai y traduce sus mensajes a `Evento`."""

    def __init__(self, sesion: Any):
        self._s = sesion

    async def enviar_audio(self, pcm16: bytes) -> None:
        from google.genai import types

        await self._s.send_realtime_input(audio=types.Blob(data=pcm16, mime_type=f"audio/pcm;rate={FRECUENCIA_ENTRADA}"))

    async def enviar_texto(self, texto: str) -> None:
        from google.genai import types

        await self._s.send_client_content(turns=types.Content(role="user", parts=[types.Part(text=texto)]),
                                          turn_complete=True)

    async def responder_herramientas(self, respuestas: list[tuple[Llamada, dict[str, Any]]]) -> None:
        from google.genai import types

        await self._s.send_tool_response(function_responses=[
            types.FunctionResponse(id=ll.id or None, name=ll.nombre, response=r) for ll, r in respuestas
        ])

    async def eventos(self) -> AsyncIterator[Evento]:
        while True:  # `receive()` termina en cada turn_complete: se vuelve a llamar
            async for msg in self._s.receive():
                if msg.data:
                    yield Evento("audio", msg.data)
                sc = msg.server_content
                if sc is not None:
                    if sc.input_transcription and sc.input_transcription.text:
                        yield Evento("persona", sc.input_transcription.text)
                    if sc.output_transcription and sc.output_transcription.text:
                        yield Evento("recepcionista", sc.output_transcription.text)
                    if sc.interrupted:
                        yield Evento("interrumpido")
                    if sc.turn_complete:
                        yield Evento("turno_fin")
                if msg.tool_call and msg.tool_call.function_calls:
                    yield Evento("herramientas", [Llamada(fc.id or "", fc.name or "", dict(fc.args or {}))
                                                  for fc in msg.tool_call.function_calls])
                if msg.usage_metadata:
                    yield Evento("uso", _tokens(msg.usage_metadata))
                if msg.go_away:
                    yield Evento("se_va")


def _tokens(uso: Any) -> dict[str, dict[str, int]]:
    """Tokens de entrada y salida por modalidad (AUDIO/TEXT) de un `usage_metadata`."""

    def por_modalidad(detalles: Any, total: int, defecto: str) -> dict[str, int]:
        salida: dict[str, int] = {}
        for d in detalles or []:
            modalidad = str(getattr(getattr(d, "modality", None), "name", getattr(d, "modality", "")) or defecto)
            salida[modalidad] = salida.get(modalidad, 0) + int(getattr(d, "token_count", 0) or 0)
        if not salida and total:
            salida[defecto] = total
        return salida

    return {
        "entrada": por_modalidad(uso.prompt_tokens_details, int(uso.prompt_token_count or 0), "TEXT"),
        "salida": por_modalidad(uso.response_tokens_details, int(uso.response_token_count or 0), "AUDIO"),
    }


class ConectorGemini:
    def __init__(self, api_key: str, modelo: str, voz: str):
        self.api_key = api_key
        self.modelo = modelo
        self.voz = voz
        self.descripcion = f"Gemini Live {modelo} con la voz {voz}"
        self._cliente = None

    def _config(self, sistema: str, herramientas: list[dict[str, Any]]):
        from google.genai import types

        declaraciones = [
            types.FunctionDeclaration(name=h["nombre"], description=h.get("descripcion", ""),
                                      parameters_json_schema=h["parametros"])
            if (h.get("parametros") or {}).get("properties")
            else types.FunctionDeclaration(name=h["nombre"], description=h.get("descripcion", ""))
            for h in herramientas
        ]
        return types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=self.voz))
            ),
            system_instruction=sistema,
            tools=[types.Tool(function_declarations=declaraciones)] if declaraciones else None,
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
        )

    @contextlib.asynccontextmanager
    async def conectar(self, sistema: str, herramientas: list[dict[str, Any]]) -> AsyncIterator[SesionLive]:
        from google import genai

        if self._cliente is None:
            self._cliente = genai.Client(api_key=self.api_key)
        async with self._cliente.aio.live.connect(model=self.modelo, config=self._config(sistema, herramientas)) as s:
            yield SesionGemini(s)


# --------------------------------------------------------------------------------------------- una llamada

@dataclass
class EstadoLive:
    conversacion_id: str = ""
    texto_persona: str = ""
    texto_recepcionista: str = ""
    saludando: bool = True  # El saludo ya lo guardó el backend al iniciar
    saludo_interrumpido: bool = False
    accion: dict[str, Any] | None = None
    accion_desde: float = 0.0
    hablo_tras_accion: bool = False  # Para no colgar antes de que diga la despedida o la indicación de urgencia
    terminar: bool = False
    tokens_entrada: dict[str, int] = field(default_factory=dict)
    tokens_salida: dict[str, int] = field(default_factory=dict)


class SaludosGuardados:
    """El saludo con la voz de Gemini se guarda la primera vez; desde la segunda llamada suena al instante."""

    def __init__(self, carpeta: Path | None, modelo: str, voz: str):
        self.carpeta = carpeta
        self.modelo = modelo
        self.voz = voz

    def _archivo(self, saludo: str) -> Path | None:
        if not self.carpeta or not saludo:
            return None
        clave = hashlib.sha1(f"{self.modelo}|{self.voz}|{saludo}".encode("utf-8")).hexdigest()[:16]
        return self.carpeta / f"{clave}.pcm"

    def leer(self, saludo: str) -> bytes | None:
        archivo = self._archivo(saludo)
        try:
            return archivo.read_bytes() if archivo and archivo.exists() else None
        except OSError:
            return None

    def guardar(self, saludo: str, pcm: bytes) -> None:
        archivo = self._archivo(saludo)
        if not archivo or len(pcm) < FRECUENCIA_SALIDA:  # Menos de medio segundo: algo salió mal
            return
        try:
            archivo.parent.mkdir(parents=True, exist_ok=True)
            archivo.write_bytes(pcm)
            log.info("Saludo guardado en %s (%.1f s)", archivo.name, len(pcm) / 2 / FRECUENCIA_SALIDA)
        except OSError as e:
            log.warning("No se pudo guardar el saludo: %s", e)


def costo_usd(entrada: dict[str, int], salida: dict[str, int]) -> float:
    total = sum(n * PRECIO_ENTRADA.get(m, PRECIO_ENTRADA["TEXT"]) for m, n in entrada.items())
    total += sum(n * PRECIO_SALIDA.get(m, PRECIO_SALIDA["AUDIO"]) for m, n in salida.items())
    return round(total / 1_000_000, 6)


class PuenteLlamada:
    def __init__(self, ws: WebSocket, backend: ClienteBackend, conector: ConectorLive, negocio_id: str,
                 registrar=None, saludos: SaludosGuardados | None = None):
        self.ws = ws
        self.backend = backend
        self.conector = conector
        self.negocio_id = negocio_id
        self.registrar = registrar or (lambda *a, **k: None)
        self.saludos = saludos
        self.e = EstadoLive()
        self.sesion: SesionLive | None = None
        self._guardar: asyncio.Queue[tuple[str, str] | None] = asyncio.Queue()
        self._inicio = time.perf_counter()
        self._primer_audio = False
        self._saludo = ""
        self._pcm_saludo = bytearray()

    # ----------------------------------------------------------------------------------------- a la página

    async def _a_pagina(self, datos: dict[str, Any]) -> None:
        with contextlib.suppress(Exception):
            await self.ws.send_text(json.dumps(datos, ensure_ascii=False))

    async def _audio_a_pagina(self, pcm: bytes) -> None:
        if not self._primer_audio:
            self._primer_audio = True
            self.registrar(self.e.conversacion_id, "live_saludo",
                           {"primer_audio_ms": int((time.perf_counter() - self._inicio) * 1000)})
        if self.e.saludando:
            self._pcm_saludo.extend(pcm)
        if self.e.accion is not None:
            self.e.hablo_tras_accion = True
        with contextlib.suppress(Exception):
            await self.ws.send_bytes(pcm)

    async def _saludo_guardado(self, pcm: bytes) -> None:
        """Dice el saludo grabado de otra llamada mientras se conecta Gemini Live."""
        self.e.saludando = False
        await self._a_pagina({"tipo": "texto", "quien": "recepcionista", "texto": self._saludo})
        for i in range(0, len(pcm), BYTES_POR_PAQUETE_SALUDO):
            await self._audio_a_pagina(pcm[i:i + BYTES_POR_PAQUETE_SALUDO])
        await self._a_pagina({"tipo": "turno_fin"})

    # -------------------------------------------------------------------------------------- guardar textos

    def _cerrar_persona(self) -> None:
        texto = " ".join(self.e.texto_persona.split())
        self.e.texto_persona = ""
        if texto:
            self._guardar.put_nowait(("cliente", texto))

    def _cerrar_recepcionista(self) -> None:
        texto = " ".join(self.e.texto_recepcionista.split())
        self.e.texto_recepcionista = ""
        if self.e.saludando:
            self.e.saludando = False
            if self.saludos and not self.e.saludo_interrumpido:
                self.saludos.guardar(self._saludo, bytes(self._pcm_saludo))
            return
        if texto:
            self._guardar.put_nowait(("asistente", texto))

    async def _guardador(self) -> None:
        """Guarda los textos en orden sin frenar el audio. Si la persona describe una urgencia, la atiende."""
        while True:
            item = await self._guardar.get()
            if item is None:
                return
            rol, texto = item
            try:
                r = await self.backend.mensaje_live(self.e.conversacion_id, rol, texto)
            except ErrorBackend as ex:
                log.warning("[%s] No se pudo guardar un mensaje: %s", self.e.conversacion_id[:8], ex)
                continue
            u = r.get("urgencia")
            if u and self.e.accion is None and self.sesion is not None:
                self._poner_accion("TRANSFERIR", u.get("telefono"))
                await self._a_pagina({"tipo": "pensando"})
                await self.sesion.enviar_texto(
                    "Dato del sistema (no lo dijo la persona): lo que contó es una urgencia y el médico de guardia ya "
                    f"está avisado. Di exactamente esto, sin agregar nada: «{u.get('texto', '')}»")

    def _poner_accion(self, accion: str, telefono: str | None) -> None:
        if self.e.accion is None or accion == "TRANSFERIR":
            self.e.accion = {"tipo": "accion", "accion": accion, "telefono": telefono}
            self.e.accion_desde = time.monotonic()
            self.e.hablo_tras_accion = False

    # --------------------------------------------------------------------------------------- herramientas

    async def _herramientas(self, llamadas: list[Llamada]) -> None:
        self._cerrar_persona()
        await self._a_pagina({"tipo": "pensando"})
        respuestas: list[tuple[Llamada, dict[str, Any]]] = []
        for ll in llamadas:
            t = time.perf_counter()
            try:
                r = await self.backend.herramienta_live(self.e.conversacion_id, ll.nombre, ll.args)
            except ErrorBackend as ex:
                log.warning("[%s] La herramienta %s falló: %s", self.e.conversacion_id[:8], ll.nombre, ex)
                respuestas.append((ll, {"error": FRASE_ERROR_HERRAMIENTA}))
                continue
            log.info("[%s] herramienta %s en %d ms -> %s", self.e.conversacion_id[:8], ll.nombre,
                     int((time.perf_counter() - t) * 1000), r["resultado"][:120])
            respuestas.append((ll, {"error": r["resultado"]} if r["error"] else {"resultado": r["resultado"]}))
            if r["accion"] in ("TRANSFERIR", "COLGAR"):
                self._poner_accion(r["accion"], r.get("telefono_transferencia"))
        if self.sesion is not None:
            await self.sesion.responder_herramientas(respuestas)

    # ------------------------------------------------------------------------------------------ los ciclos

    async def _de_gemini(self) -> None:
        assert self.sesion is not None
        async for ev in self.sesion.eventos():
            if ev.tipo == "audio":
                self._cerrar_persona()
                await self._audio_a_pagina(ev.datos)
            elif ev.tipo == "persona":
                self.e.texto_persona += ev.datos
                await self._a_pagina({"tipo": "texto", "quien": "persona", "texto": ev.datos})
            elif ev.tipo == "recepcionista":
                if self.e.texto_persona.strip():
                    self._cerrar_persona()
                    await self._a_pagina({"tipo": "cerrar", "quien": "persona"})
                self.e.texto_recepcionista += ev.datos
                await self._a_pagina({"tipo": "texto", "quien": "recepcionista", "texto": ev.datos})
            elif ev.tipo == "interrumpido":
                if self.e.saludando:
                    self.e.saludo_interrumpido = True
                self.e.hablo_tras_accion = False  # Lo que diga después sí es la indicación nueva
                self._cerrar_recepcionista()
                await self._a_pagina({"tipo": "interrumpido"})
            elif ev.tipo == "turno_fin":
                self._cerrar_persona()
                self._cerrar_recepcionista()
                await self._a_pagina({"tipo": "turno_fin"})
                if self.e.accion is not None and self.e.hablo_tras_accion:
                    return  # Ya se despidió o ya dio la indicación de urgencia
                # Gemini también avisa fin de turno al pedir una herramienta: ahí todavía falta que hable
            elif ev.tipo == "herramientas":
                await self._herramientas(ev.datos)
            elif ev.tipo == "uso":
                for m, n in ev.datos["entrada"].items():
                    self.e.tokens_entrada[m] = self.e.tokens_entrada.get(m, 0) + n
                for m, n in ev.datos["salida"].items():
                    self.e.tokens_salida[m] = self.e.tokens_salida.get(m, 0) + n
            elif ev.tipo == "se_va":
                log.info("[%s] Gemini avisó que cerrará la conexión", self.e.conversacion_id[:8])

    async def _de_pagina(self) -> None:
        assert self.sesion is not None
        while True:
            msg = await self.ws.receive()
            if msg.get("type") == "websocket.disconnect":
                self.e.terminar = True
                return
            datos = msg.get("bytes")
            if datos:
                if len(datos) <= MAX_BYTES_AUDIO_PAGINA and len(datos) % 2 == 0:
                    await self.sesion.enviar_audio(datos)
                continue
            try:
                orden = json.loads(msg.get("text") or "{}")
            except ValueError:
                continue
            if orden.get("tipo") == "colgar":
                self.e.terminar = True
                return
            if orden.get("tipo") == "latencia" and isinstance(orden.get("ms"), (int, float)):
                self.registrar(self.e.conversacion_id, "live_turno", {"primer_audio_ms": int(orden["ms"])})

    async def _vigilar_final(self) -> None:
        """Si ya hay que transferir o colgar y no llega el fin del turno, corta a los pocos segundos."""
        while True:
            await asyncio.sleep(0.25)
            if self.e.accion is None:
                continue
            pasado = time.monotonic() - self.e.accion_desde
            if pasado > ESPERA_FINAL_SEG:
                return
            if (self.e.accion["accion"] == "COLGAR" and not self.e.hablo_tras_accion
                    and pasado > ESPERA_COLGAR_CALLADA_SEG):
                return  # Ya se había despedido antes de usar terminar_llamada

    # ----------------------------------------------------------------------------------------------- atender

    async def atender(self) -> None:
        await self.ws.accept()
        try:
            datos = await self.backend.iniciar_llamada(self.negocio_id)
            self.e.conversacion_id = datos["conversacion_id"]
            self._saludo = datos["saludo"]
            guardado = self.saludos.leer(self._saludo) if self.saludos else None
            await self._a_pagina({"tipo": "llamada", "conversacion_id": self.e.conversacion_id,
                                  "saludo": self._saludo, "negocio": datos["negocio"]})
            if guardado:  # Suena ya mientras se prepara Gemini Live (la persona no espera)
                await self._saludo_guardado(guardado)
            prep = await self.backend.preparar_live(self.e.conversacion_id)
        except ErrorBackend as ex:
            await self._a_pagina({"tipo": "error", "detalle": _texto_error_inicio(ex), "respaldo": False})
            await self._cerrar_ws()
            return

        cid = self.e.conversacion_id
        sistema = prep["sistema"]
        if guardado:
            sistema += (f"\n\n# La llamada ya empezó\nYa contestaste con este saludo: «{self._saludo}». No vuelvas a "
                        "saludar ni a presentarte: espera a que la persona hable.")
        try:
            async with self.conector.conectar(sistema, prep["herramientas"]) as sesion:
                self.sesion = sesion
                log.info("[%s] Llamada con %s (saludo %s)", cid[:8], self.conector.descripcion,
                         "guardado" if guardado else "en vivo")
                if not guardado:
                    await sesion.enviar_texto(f"(Entra la llamada.) Contesta diciendo exactamente: «{self._saludo}»")
                await self._correr()
        except Exception as ex:  # noqa: BLE001 - sin Gemini Live la página usa la voz de respaldo
            log.exception("[%s] Falló Gemini Live", cid[:8])
            if self.sesion is None:
                with contextlib.suppress(ErrorBackend):
                    await self.backend.terminar(cid)
                await self._a_pagina({"tipo": "error", "respaldo": True,
                                      "detalle": f"La voz en línea no está disponible ({type(ex).__name__})."})
            else:
                await self._a_pagina({"tipo": "error", "respaldo": False,
                                      "detalle": "Se cortó la conexión con la voz en línea."})
        finally:
            await self._reportar_uso()
            await self._cerrar_ws()

    async def _correr(self) -> None:
        guardador = asyncio.create_task(self._guardador())
        tareas = {asyncio.create_task(self._de_gemini()), asyncio.create_task(self._de_pagina()),
                  asyncio.create_task(self._vigilar_final())}
        try:
            hechas, _ = await asyncio.wait(tareas, return_when=asyncio.FIRST_COMPLETED)
            for t in hechas:
                if t.exception() is not None and not isinstance(t.exception(), WebSocketDisconnect):
                    raise t.exception()  # type: ignore[misc]
        finally:
            for t in tareas:
                t.cancel()
            await asyncio.gather(*tareas, return_exceptions=True)
            self._cerrar_persona()
            self._cerrar_recepcionista()
            self._guardar.put_nowait(None)
            with contextlib.suppress(Exception):
                await asyncio.wait_for(guardador, timeout=10)
        if self.e.accion is not None and not self.e.terminar:
            await self._a_pagina(self.e.accion)

    async def _reportar_uso(self) -> None:
        entrada, salida = self.e.tokens_entrada, self.e.tokens_salida
        if not (entrada or salida) or not self.e.conversacion_id:
            return
        costo = costo_usd(entrada, salida)
        log.info("[%s] Uso de Gemini Live: entrada %s, salida %s, ~%.4f USD si fuera de pago",
                 self.e.conversacion_id[:8], entrada, salida, costo)
        with contextlib.suppress(ErrorBackend):
            await self.backend.uso_live(self.e.conversacion_id, getattr(self.conector, "modelo", "gemini-live"),
                                        sum(entrada.values()), sum(salida.values()), costo)

    async def _cerrar_ws(self) -> None:
        with contextlib.suppress(Exception):
            await self.ws.close()


def _texto_error_inicio(e: ErrorBackend) -> str:
    if e.sin_conexion:
        return "No se pudo conectar con el backend. Revise que esté encendido y que BACKEND_URL sea correcta."
    if e.status == 401:
        return "El backend rechazó la clave. CLAVE_INTERNA debe ser la misma en backend/.env y voz/.env."
    if e.status == 404:
        return "No existe el negocio de NEGOCIO_ID en voz/.env."
    if e.status == 409:
        return "La recepcionista está apagada para este negocio. Actívela desde el panel."
    return f"El backend tuvo un problema al empezar la llamada ({e.status}): {e.detalle}"
