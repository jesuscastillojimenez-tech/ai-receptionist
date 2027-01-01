"""Elige el proveedor de IA según IA_PROVEEDOR. Las pruebas ponen uno falso con `usar(...)`."""
import threading
from typing import Optional

from app.core.config import limpiar_llave, settings
from app.services.ia.base import ErrorIA, Herramienta, PeticionIA, ProveedorIA, UsoIA

__all__ = ["ErrorIA", "Herramienta", "PeticionIA", "ProveedorIA", "UsoIA", "proveedor", "usar"]

_actual: Optional[ProveedorIA] = None
_clave: Optional[tuple] = None
_fijo = False
_candado = threading.Lock()


def proveedor() -> ProveedorIA:
    global _actual, _clave
    with _candado:
        if _fijo and _actual is not None:
            return _actual
        clave = (settings.proveedor_ia, settings.GEMINI_MODELOS, settings.CLAUDE_MODELO)
        if _actual is None or clave != _clave:
            if settings.proveedor_ia == "claude":
                from app.services.ia.claude import ProveedorClaude
                _actual = ProveedorClaude(limpiar_llave(settings.ANTHROPIC_API_KEY), settings.CLAUDE_MODELO.strip())
            else:
                from app.services.ia.gemini import ProveedorGemini
                _actual = ProveedorGemini(limpiar_llave(settings.GEMINI_API_KEY), settings.lista_modelos)
            _clave = clave
        return _actual


def usar(nuevo: Optional[ProveedorIA]) -> None:
    """Fija un proveedor (las pruebas usan uno falso). `usar(None)` regresa a lo que diga IA_PROVEEDOR."""
    global _actual, _clave, _fijo
    with _candado:
        _actual, _clave, _fijo = nuevo, None, nuevo is not None
