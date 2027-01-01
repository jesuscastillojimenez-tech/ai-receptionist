"""Adaptador de Claude (SDK oficial `anthropic`) con llamado de herramientas manual.

- Modelo: CLAUDE_MODELO (claude-haiku-5-5). Razonamiento adaptativo (el default del modelo) con esfuerzo "low":
  es conversación y se busca rapidez.
- Caché de prompt: las herramientas y las instrucciones del sistema no cambian entre mensajes del mismo negocio y
  canal, así que llevan `cache_control` y se cobran a 0.1x en las siguientes llamadas. La fecha y la hora van en el
  último mensaje (después del punto de caché) para no romperla.
- Claude no oye audios: `transcribir` devuelve None y la recepcionista pide que lo escriban.
"""
import logging
import threading
from typing import Any, Callable, Optional

from app.services.ia import costos
from app.services.ia.base import ErrorIA, PeticionIA, UsoIA

logger = logging.getLogger(__name__)

MAX_TOKENS = 4096  # Incluye el razonamiento; las respuestas de la recepcionista son cortas
ESFUERZO = "low"


class ProveedorClaude:
    nombre = "claude"
    puede_oir = False

    def __init__(self, api_key: str, modelo: str, cliente: Any = None):
        self._api_key = api_key
        self._modelo = modelo
        self._cliente = cliente
        self._candado = threading.Lock()

    @property
    def modelo(self) -> str:
        return self._modelo

    def _anthropic(self):
        with self._candado:
            if self._cliente is None:
                import anthropic
                # Sin llave en .env, el SDK busca las credenciales del entorno (ANTHROPIC_API_KEY, `ant auth login`)
                self._cliente = anthropic.Anthropic(api_key=self._api_key) if self._api_key else anthropic.Anthropic()
            return self._cliente

    def _uso(self, uso) -> UsoIA:
        entrada = int(getattr(uso, "input_tokens", 0) or 0)
        escritura = int(getattr(uso, "cache_creation_input_tokens", 0) or 0)
        lectura = int(getattr(uso, "cache_read_input_tokens", 0) or 0)
        salida = int(getattr(uso, "output_tokens", 0) or 0)
        costo = costos.estimar(self._modelo, entrada, lectura, salida, escritura_cache=escritura)
        return UsoIA("claude", self._modelo, entrada + escritura, lectura, salida, costo)

    def _crear(self, **kwargs):
        import anthropic

        try:
            return self._anthropic().messages.create(**kwargs)
        except anthropic.AuthenticationError as e:
            raise ErrorIA("La llave de Anthropic no es válida") from e
        except anthropic.RateLimitError as e:
            raise ErrorIA("Se alcanzó el límite de uso de Claude") from e
        except anthropic.APIStatusError as e:
            raise ErrorIA(f"Claude respondió con error {e.status_code}") from e
        except anthropic.APIConnectionError as e:
            raise ErrorIA("Sin conexión con Claude") from e

    def responder(self, p: PeticionIA) -> str:
        sistema = [{"type": "text", "text": p.sistema, "cache_control": {"type": "ephemeral"}}]
        herramientas = [
            {"name": h.nombre, "description": h.descripcion,
             "input_schema": {**h.parametros, "additionalProperties": False}}
            for h in p.herramientas
        ]
        mensajes: list[dict] = [{"role": "user" if m["rol"] == "usuario" else "assistant", "content": m["texto"]}
                                for m in p.mensajes]
        if p.nota and mensajes:
            mensajes[-1] = {"role": "user", "content": [{"type": "text", "text": mensajes[-1]["content"]},
                                                         {"type": "text", "text": p.nota}]}
        extra = {"tools": herramientas} if herramientas else {}

        texto = ""
        for _ in range(p.max_vueltas):
            res = self._crear(model=self._modelo, max_tokens=MAX_TOKENS, system=sistema, messages=mensajes,
                              output_config={"effort": ESFUERZO}, **extra)
            try:
                p.anotar_uso(self._uso(getattr(res, "usage", None)))
            except Exception:  # noqa: BLE001 - anotar el costo nunca tumba la respuesta
                logger.exception("No se pudo anotar el uso de Claude")

            if res.stop_reason == "refusal":
                raise ErrorIA("Claude no quiso responder este mensaje")
            # El contenido se lee por tipo: puede empezar con bloques de razonamiento
            texto = "".join(b.text for b in res.content if b.type == "text").strip() or texto
            if res.stop_reason != "tool_use":
                return texto

            mensajes.append({"role": "assistant", "content": res.content})  # Se devuelve completo, sin cambios
            resultados = []
            for bloque in res.content:
                if bloque.type == "tool_use":
                    salida, es_error = p.ejecutar(bloque.name, dict(bloque.input or {}))
                    resultados.append({"type": "tool_result", "tool_use_id": bloque.id, "content": salida,
                                       "is_error": es_error})
            mensajes.append({"role": "user", "content": resultados})  # Todos los resultados en un solo mensaje
            if p.parar():
                return texto
        logger.warning("Claude usó demasiadas herramientas seguidas; se corta la vuelta")
        return texto

    def transcribir(self, audio: bytes, mime: str, anotar_uso: Callable[[UsoIA], None]) -> Optional[str]:
        return None
