import os
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

# Valores falsos ANTES de importar la app: las pruebas nunca tocan Supabase, Meta, Gemini ni Claude
os.environ.update({
    "ENTORNO": "produccion",
    "SUPABASE_URL": "https://prueba.supabase.invalid",
    "SUPABASE_KEY": "llave-falsa",
    "IA_PROVEEDOR": "gemini",
    "GEMINI_API_KEY": "",
    "ANTHROPIC_API_KEY": "",
    "WHATSAPP_VERIFY_TOKEN": "token-de-verificacion",
    "WHATSAPP_APP_SECRET": "secreto-de-la-app",
    "WHATSAPP_ACCESS_TOKEN": "token-de-meta",
    "WHATSAPP_API_VERSION": "v24.0",
    "WHATSAPP_PLANTILLA_RECORDATORIO": "",
    "CLAVE_INTERNA": "clave-interna-de-prueba",
    "CORS_ORIGINS": "http://localhost:3000",
    "BOT_ESPERA_SEGUNDOS": "0.05",
    "RECORDATORIOS_ACTIVOS": "false",
})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.services import atencion_whatsapp, datos as modulo_datos, ia, reloj, whatsapp_cloud  # noqa: E402
from tests.falsos import DatosFalsos, FalsaIA, FalsoMeta, sembrar  # noqa: E402

CDMX = ZoneInfo("America/Mexico_City")
# Martes 1 de diciembre de 2026, 10:00 en CDMX
AHORA = datetime(2026, 12, 1, 10, 0, tzinfo=CDMX)


class Reloj:
    def __init__(self, momento: datetime):
        self.momento = momento

    def __call__(self):
        return self.momento.astimezone(ZoneInfo("UTC"))


@pytest.fixture
def reloj_fijo(monkeypatch):
    r = Reloj(AHORA)
    monkeypatch.setattr(reloj, "ahora", r)
    return r


@pytest.fixture
def datos(reloj_fijo):
    d = DatosFalsos()
    sembrar(d)
    modulo_datos.usar(d)
    yield d
    modulo_datos.usar(None)


@pytest.fixture
def meta():
    m = FalsoMeta()
    whatsapp_cloud.usar_http(httpx.Client(transport=httpx.MockTransport(m.manejar)))
    whatsapp_cloud._info_cache.clear()
    yield m
    whatsapp_cloud.usar_http(None)


@pytest.fixture
def ia_falsa():
    falsa = FalsaIA()
    ia.usar(falsa)
    yield falsa
    ia.usar(None)


class Lotes:
    """Cuenta los grupos de mensajes que terminó de atender el agrupador (para esperar sin adivinar tiempos)."""

    def __init__(self):
        self.terminados = 0
        self._cond = threading.Condition()

    def esperar(self, cuantos: int = 1, segundos: float = 5.0) -> None:
        limite = time.monotonic() + segundos
        with self._cond:
            while self.terminados < cuantos:
                restante = limite - time.monotonic()
                if restante <= 0:
                    raise AssertionError(f"Solo se atendieron {self.terminados} de {cuantos} grupos de mensajes")
                self._cond.wait(restante)


@pytest.fixture
def lotes(monkeypatch):
    contador = Lotes()
    original = atencion_whatsapp.atender

    def atender(*args, **kwargs):
        try:
            return original(*args, **kwargs)
        finally:
            with contador._cond:
                contador.terminados += 1
                contador._cond.notify_all()

    monkeypatch.setattr(atencion_whatsapp, "atender", atender)
    return contador


@pytest.fixture
def cliente(datos, meta, ia_falsa):
    from app.main import app
    with TestClient(app) as c:
        yield c
