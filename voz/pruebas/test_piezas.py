"""Configuración, cliente del backend y manejo de audio."""

from __future__ import annotations

import asyncio
import io

import httpx
import numpy as np
import pytest
import soundfile as sf

from app.backend import ClienteBackend, ErrorBackend
from app.config import cargar_config
from app.motores import a_wav, leer_audio

VARIABLES = ["BACKEND_URL", "CLAVE_INTERNA", "NEGOCIO_ID", "WHISPER_MODELO", "WHISPER_DISPOSITIVO", "KOKORO_VOZ",
             "KOKORO_VELOCIDAD"]


def test_config_no_inventa_negocio_ni_clave(monkeypatch, tmp_path):
    for v in VARIABLES:
        monkeypatch.delenv(v, raising=False)
    config = cargar_config(tmp_path / "no-existe.env")
    assert config.negocio_id == ""
    assert config.clave_interna == ""
    assert set(config.faltantes()) == {"CLAVE_INTERNA", "NEGOCIO_ID"}
    assert config.whisper_modelo == "small" and config.whisper_dispositivo == "auto"
    assert config.kokoro_voz == "ef_dora" and config.kokoro_velocidad == 1.0


def test_config_lee_el_env(monkeypatch, tmp_path):
    for v in VARIABLES:
        monkeypatch.delenv(v, raising=False)
    env = tmp_path / ".env"
    env.write_text(
        "BACKEND_URL=http://localhost:8000/\nCLAVE_INTERNA=abc\nNEGOCIO_ID=00000000-0000-4000-8000-000000000001\n"
        "WHISPER_DISPOSITIVO=CUDA\nKOKORO_VELOCIDAD=1.2\n",
        encoding="utf-8",
    )
    config = cargar_config(env)
    assert config.backend_url == "http://localhost:8000"
    assert config.faltantes() == []
    assert config.whisper_dispositivo == "cuda"
    assert config.kokoro_velocidad == 1.2


def test_cliente_backend_timeout_es_sin_conexion():
    def lento(request):
        raise httpx.ReadTimeout("tardó", request=request)

    cliente = ClienteBackend("http://b", "k", transporte=httpx.MockTransport(lento))
    with pytest.raises(ErrorBackend) as info:
        asyncio.run(cliente.turno("abc", "hola"))
    assert info.value.sin_conexion


def test_cliente_backend_respuesta_que_no_es_json():
    cliente = ClienteBackend("http://b", "k", transporte=httpx.MockTransport(lambda r: httpx.Response(200, text="hola")))
    with pytest.raises(ErrorBackend) as info:
        asyncio.run(cliente.terminar("abc"))
    assert info.value.status == 502


def test_leer_audio_convierte_a_16k_mono():
    t = np.arange(48000) / 48000
    estereo = np.stack([np.sin(2 * np.pi * 300 * t), np.sin(2 * np.pi * 300 * t)], axis=1) * 0.3
    salida = io.BytesIO()
    sf.write(salida, estereo, 48000, format="WAV", subtype="PCM_16")
    audio = leer_audio(salida.getvalue())
    assert audio.dtype == np.float32 and audio.ndim == 1
    assert abs(len(audio) - 16000) <= 1


def test_a_wav_ida_y_vuelta():
    audio = np.linspace(-0.5, 0.5, 2400, dtype=np.float32)
    datos = a_wav(audio, 24000)
    leido, frecuencia = sf.read(io.BytesIO(datos), dtype="float32")
    assert frecuencia == 24000 and len(leido) == 2400


def test_localhost_se_cambia_por_127_0_0_1():
    # En Windows "localhost" probaba IPv6 primero y cada llamada al backend tardaba ~0.3 s de más.
    assert ClienteBackend("http://localhost:8000", "k").url == "http://127.0.0.1:8000"
    assert ClienteBackend("http://localhost:8000/", "k").url == "http://127.0.0.1:8000"
    assert ClienteBackend("https://staging.example.com", "k").url == "https://staging.example.com"


def test_filtro_de_frases_inventadas_por_whisper():
    from app.motores import _ALUCINACIONES

    assert _ALUCINACIONES.search("Subtítulos realizados por la comunidad de Amara.org")
    assert _ALUCINACIONES.search("¡Gracias por ver el video!")
    assert _ALUCINACIONES.search("Música")
    # Lo que la gente sí dice no se tira.
    assert not _ALUCINACIONES.search("Gracias.")
    assert not _ALUCINACIONES.search("Mi correo es ana arroba gmail.com")
    assert not _ALUCINACIONES.search("Quiero una cita para vacunar a mi perro")
