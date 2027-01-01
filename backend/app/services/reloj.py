"""La hora del sistema en un solo lugar (las pruebas la fijan con monkeypatch)."""
import logging
from datetime import datetime, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

logger = logging.getLogger(__name__)

ZONA_DEFAULT = "America/Mexico_City"


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def zona(negocio: Optional[dict]) -> ZoneInfo:
    nombre = ((negocio or {}).get("zona_horaria") or ZONA_DEFAULT).strip()
    try:
        return ZoneInfo(nombre)
    except (ZoneInfoNotFoundError, ValueError):
        logger.warning("Zona horaria inválida '%s'; se usa %s", nombre, ZONA_DEFAULT)
        return ZoneInfo(ZONA_DEFAULT)


def ahora_local(negocio: Optional[dict]) -> datetime:
    return ahora().astimezone(zona(negocio))


def a_fecha(valor: Any) -> Optional[datetime]:
    """timestamptz de Supabase (texto ISO) → datetime con zona. Sin zona se toma como UTC."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime):
        momento = valor
    else:
        try:
            momento = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
        except ValueError:
            return None
    return momento if momento.tzinfo else momento.replace(tzinfo=timezone.utc)


def iso(momento: datetime) -> str:
    return momento.isoformat()
