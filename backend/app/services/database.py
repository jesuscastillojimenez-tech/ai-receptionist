"""Conexión a Supabase: un cliente por hilo (de CocinaEnOrden).

El cliente de Supabase usa UNA conexión HTTP/2 y no aguanta que varios hilos la usen a la vez (WinError
10035/10053/10054). Cada hilo tiene su propio cliente. Solo lo usa `app.services.datos.DatosSupabase`.
"""
import threading

from supabase import Client, create_client

from app.core.config import limpiar_llave, settings

_por_hilo = threading.local()


def cliente_del_hilo() -> Client:
    cliente = getattr(_por_hilo, "cliente", None)
    if cliente is None:
        url, llave = settings.SUPABASE_URL.strip(), limpiar_llave(settings.SUPABASE_KEY)
        if not url or not llave:
            raise RuntimeError("Faltan SUPABASE_URL o SUPABASE_KEY en backend/.env")
        cliente = create_client(url, llave)
        _por_hilo.cliente = cliente
    return cliente


class _SupabasePorHilo:
    """Se usa igual que el cliente de Supabase (`supabase.table(...)`, `supabase.rpc(...)`, `supabase.auth...`)."""

    def __getattr__(self, nombre):
        return getattr(cliente_del_hilo(), nombre)


supabase: Client = _SupabasePorHilo()  # type: ignore[assignment]
