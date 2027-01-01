"""Una sola interfaz para los dos proveedores de IA (Gemini y Claude), con llamado de herramientas."""
from dataclasses import dataclass, field
from typing import Callable, Optional, Protocol


class ErrorIA(Exception):
    """La IA no respondió (sin llave, sin internet, límite de uso, rechazo, etc.)."""


@dataclass
class Herramienta:
    nombre: str
    descripcion: str
    parametros: dict  # JSON Schema de tipo "object" (sin additionalProperties; cada adaptador lo ajusta)


@dataclass
class UsoIA:
    proveedor: str
    modelo: str
    tokens_entrada: int = 0   # Tokens de entrada que se cobran completos (incluye los que se escriben en caché)
    tokens_cache: int = 0     # Tokens leídos de la caché (mucho más baratos)
    tokens_salida: int = 0    # Incluye el razonamiento ("thinking") del modelo
    costo_usd: float = 0.0    # Estimado con la tabla de app/services/ia/costos.py


@dataclass
class PeticionIA:
    sistema: str
    # [{"rol": "usuario" | "asistente", "texto": "..."}]; alterna roles y el último es "usuario"
    mensajes: list[dict]
    herramientas: list[Herramienta] = field(default_factory=list)
    # ejecutar(nombre, argumentos) -> (texto para la IA, es_error)
    ejecutar: Callable[[str, dict], tuple[str, bool]] = lambda nombre, args: (f"La herramienta {nombre} no existe.", True)
    anotar_uso: Callable[[UsoIA], None] = lambda uso: None
    # Si devuelve True después de ejecutar herramientas, el adaptador deja de llamar a la IA (p. ej. urgencia)
    parar: Callable[[], bool] = lambda: False
    # Dato del sistema que se agrega al último mensaje (fecha y hora, teléfono): no rompe la caché del prompt
    nota: str = ""
    para: str = ""
    max_vueltas: int = 6


class ProveedorIA(Protocol):
    nombre: str
    puede_oir: bool

    @property
    def modelo(self) -> str: ...

    def responder(self, peticion: PeticionIA) -> str:
        """Texto final de la IA después de usar las herramientas que necesite. Lanza ErrorIA."""

    def transcribir(self, audio: bytes, mime: str, anotar_uso: Callable[[UsoIA], None]) -> Optional[str]:
        """Transcripción de una nota de voz, o None si este proveedor no puede oír."""
