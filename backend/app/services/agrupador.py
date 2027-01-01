"""Junta los mensajes que un cliente manda seguidos ("hola" / "quiero una cita" / "para mi gato")
y los atiende como uno solo (de CocinaEnOrden). Espera BOT_ESPERA_SEGUNDOS después del último.

Vive en memoria: el backend debe correr con UN solo proceso (uvicorn sin --workers).
"""
import asyncio
import logging
from collections import defaultdict
from typing import Awaitable, Callable, Hashable

logger = logging.getLogger(__name__)


class AgrupadorMensajes:
    def __init__(self, espera_segundos: float, procesar: Callable[[Hashable, list], Awaitable[None]]):
        self._espera = espera_segundos
        self._procesar = procesar
        self._pendientes: dict[Hashable, list] = defaultdict(list)
        self._temporizadores: dict[Hashable, asyncio.Task] = {}
        self._candados: dict[Hashable, asyncio.Lock] = defaultdict(asyncio.Lock)

    def agregar(self, clave: Hashable, evento) -> None:
        self._pendientes[clave].append(evento)
        temporizador = self._temporizadores.get(clave)
        if temporizador and not temporizador.done():
            temporizador.cancel()  # Llegó otro mensaje: reiniciamos la espera
        self._temporizadores[clave] = asyncio.create_task(self._esperar_y_procesar(clave))

    async def _esperar_y_procesar(self, clave: Hashable) -> None:
        try:
            await asyncio.sleep(self._espera)
        except asyncio.CancelledError:
            return
        # A partir de aquí ya no se puede cancelar: sacamos la tarea antes de cualquier await
        self._temporizadores.pop(clave, None)
        eventos = self._pendientes.pop(clave, [])
        if not eventos:
            return
        async with self._candados[clave]:
            try:
                await self._procesar(clave, eventos)
            except Exception:
                logger.exception("Error procesando mensajes de %s", clave)
