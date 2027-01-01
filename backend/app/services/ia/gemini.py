"""Adaptador de Gemini (google-genai) con llamado de herramientas manual.

Los modelos de GEMINI_MODELOS se prueban en orden. Un modelo que falló se deja al final de la fila durante
ESPERA_TRAS_FALLO_SEG y luego se vuelve a intentar (lógica de CocinaEnOrden).
"""
import logging
import threading
import time
from typing import Any, Callable, Optional

from app.services.ia import costos
from app.services.ia.base import ErrorIA, PeticionIA, UsoIA

logger = logging.getLogger(__name__)

ESPERA_TRAS_FALLO_SEG = 600
# Un modelo saturado puede tardar ~30 s en contestar 503; con este límite se pasa antes al siguiente de la lista.
LIMITE_POR_PETICION_MS = 12_000
INSTRUCCION_TRANSCRIBIR = (
    "Transcribe al pie de la letra esta nota de voz en español de México. Responde solo con la transcripción, sin "
    "comentarios ni comillas. Si no se entiende nada, responde exactamente: (no se entiende)"
)


class ProveedorGemini:
    nombre = "gemini"
    puede_oir = True

    def __init__(self, api_key: str, modelos: list[str], cliente: Any = None):
        self._api_key = api_key
        self.modelos = list(modelos)
        self._cliente = cliente
        self._fallo_hasta: dict[str, float] = {}
        self._ultimo_bueno: Optional[str] = None
        self._candado = threading.Lock()

    @property
    def modelo(self) -> str:
        return self._ultimo_bueno or (self.modelos[0] if self.modelos else "")

    def _genai(self):
        with self._candado:
            if self._cliente is None:
                if not self._api_key:
                    raise ErrorIA("Falta GEMINI_API_KEY en backend/.env")
                from google import genai
                from google.genai import types
                self._cliente = genai.Client(
                    api_key=self._api_key, http_options=types.HttpOptions(timeout=LIMITE_POR_PETICION_MS)
                )
            return self._cliente

    def _orden(self) -> list[str]:
        ahora = time.monotonic()
        listos = [m for m in self.modelos if self._fallo_hasta.get(m, 0) <= ahora]
        return listos + [m for m in self.modelos if self._fallo_hasta.get(m, 0) > ahora]

    def _generar(self, contents: list, config, anotar_uso: Callable[[UsoIA], None]):
        if not self.modelos:
            raise ErrorIA("No hay modelos en GEMINI_MODELOS")
        cliente = self._genai()
        ultimo: Optional[Exception] = None
        for modelo in self._orden():
            try:
                res = cliente.models.generate_content(model=modelo, contents=contents, config=config)
            except Exception as e:  # noqa: BLE001 - cualquier falla pasa al siguiente modelo
                ultimo = e
                self._fallo_hasta[modelo] = time.monotonic() + ESPERA_TRAS_FALLO_SEG
                logger.warning("Gemini %s falló: %s", modelo, e)
                continue
            self._fallo_hasta.pop(modelo, None)
            self._ultimo_bueno = modelo
            try:
                anotar_uso(self._uso(modelo, getattr(res, "usage_metadata", None)))
            except Exception:  # noqa: BLE001 - anotar el costo nunca tumba la respuesta
                logger.exception("No se pudo anotar el uso de Gemini")
            return res
        raise ErrorIA(f"Ningún modelo de Gemini respondió: {ultimo}")

    @staticmethod
    def _uso(modelo: str, uso) -> UsoIA:
        prompt = int(getattr(uso, "prompt_token_count", 0) or 0)
        cache = int(getattr(uso, "cached_content_token_count", 0) or 0)
        salida = int(getattr(uso, "candidates_token_count", 0) or 0) + int(getattr(uso, "thoughts_token_count", 0) or 0)
        entrada = max(prompt - cache, 0)
        return UsoIA("gemini", modelo, entrada, cache, salida, costos.estimar(modelo, entrada, cache, salida))

    @staticmethod
    def _texto(res) -> str:
        try:
            partes = res.candidates[0].content.parts or []
        except (AttributeError, IndexError, TypeError):
            return ""
        return "".join(p.text for p in partes if getattr(p, "text", None) and not getattr(p, "thought", False)).strip()

    def responder(self, p: PeticionIA) -> str:
        from google.genai import types

        declaraciones = [
            types.FunctionDeclaration(name=h.nombre, description=h.descripcion, parameters_json_schema=h.parametros)
            if h.parametros.get("properties") else types.FunctionDeclaration(name=h.nombre, description=h.descripcion)
            for h in p.herramientas  # Las herramientas sin parámetros van sin esquema
        ]
        config = types.GenerateContentConfig(
            system_instruction=p.sistema,
            tools=[types.Tool(function_declarations=declaraciones)] if declaraciones else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        contents = [
            types.Content(role="user" if m["rol"] == "usuario" else "model", parts=[types.Part.from_text(text=m["texto"])])
            for m in p.mensajes
        ]
        if p.nota and contents:
            contents[-1].parts.append(types.Part.from_text(text=p.nota))

        texto = ""
        for _ in range(p.max_vueltas):
            res = self._generar(contents, config, p.anotar_uso)
            texto = self._texto(res) or texto
            llamadas = getattr(res, "function_calls", None) or []
            if not llamadas:
                return texto
            contents.append(res.candidates[0].content)  # Conserva las firmas de razonamiento de Gemini
            respuestas = []
            for fc in llamadas:
                salida, es_error = p.ejecutar(fc.name, dict(fc.args or {}))
                respuestas.append(types.Part(function_response=types.FunctionResponse(
                    id=getattr(fc, "id", None), name=fc.name,
                    response={"error": salida} if es_error else {"resultado": salida},
                )))
            contents.append(types.Content(role="user", parts=respuestas))
            if p.parar():
                return texto
        logger.warning("Gemini usó demasiadas herramientas seguidas; se corta la vuelta")
        return texto

    def transcribir(self, audio: bytes, mime: str, anotar_uso: Callable[[UsoIA], None]) -> Optional[str]:
        from google.genai import types

        contents = [types.Content(role="user", parts=[
            types.Part.from_text(text=INSTRUCCION_TRANSCRIBIR),
            types.Part.from_bytes(data=audio, mime_type=mime),
        ])]
        res = self._generar(contents, types.GenerateContentConfig(), anotar_uso)
        texto = self._texto(res)
        if not texto or "(no se entiende)" in texto.lower():
            return None
        return texto
