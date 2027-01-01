"""Prueba de ida y vuelta con los modelos reales: Kokoro dice frases típicas y Whisper las transcribe.

Uso (desde la carpeta voz):
    .venv\\Scripts\\python probar_ida_y_vuelta.py

Guarda los audios en voz/registros/ida_y_vuelta/ e imprime lo esperado contra lo entendido y los tiempos.
No usa la red ni el backend.
"""

from __future__ import annotations

import difflib
import logging
import re
import sys
import time
import unicodedata

from app.config import CARPETA_REGISTROS, cargar_config
from app.motores import FRECUENCIA_WHISPER, MotorKokoro, MotorWhisper, a_wav, leer_audio
from app.texto_voz import limpiar_para_voz

FRASES = [
    "Quiero una cita para vacunar a mi perro mañana a las diez.",
    "¿Cuánto cuesta la consulta general para un gato?",
    "Mi perro se comió veneno para ratas, ¿qué hago?",
]
PROMPT = "Llamada a la veterinaria Hospital Veterinario Huellitas."


def _normalizar(texto: str) -> list[str]:
    texto = unicodedata.normalize("NFD", texto.lower())
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return re.findall(r"[a-z0-9ñ]+", texto)


def parecido(esperado: str, entendido: str) -> float:
    return difflib.SequenceMatcher(None, _normalizar(esperado), _normalizar(entendido)).ratio()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    config = cargar_config()
    carpeta = CARPETA_REGISTROS / "ida_y_vuelta"
    carpeta.mkdir(parents=True, exist_ok=True)

    kokoro = MotorKokoro(config.kokoro_voz, config.kokoro_velocidad)
    whisper = MotorWhisper(config.whisper_modelo, config.whisper_dispositivo)
    t = time.perf_counter()
    kokoro.cargar()
    t_kokoro = time.perf_counter() - t
    t = time.perf_counter()
    whisper.cargar()
    t_whisper = time.perf_counter() - t
    print(f"Cargar {kokoro.descripcion}: {t_kokoro:.1f} s")
    print(f"Cargar {whisper.descripcion}: {t_whisper:.1f} s")
    print()

    resultados = []
    for i, frase in enumerate(FRASES, 1):
        texto = limpiar_para_voz(frase)
        t = time.perf_counter()
        audio, frecuencia = kokoro.sintetizar(texto)
        ms_voz = (time.perf_counter() - t) * 1000
        wav = a_wav(audio, frecuencia)
        archivo = carpeta / f"frase_{i}.wav"
        archivo.write_bytes(wav)
        audio16 = leer_audio(wav)
        dur = len(audio16) / FRECUENCIA_WHISPER
        t = time.perf_counter()
        entendido = whisper.transcribir(audio16, prompt=PROMPT)
        ms_oido = (time.perf_counter() - t) * 1000
        p = parecido(frase, entendido)
        resultados.append(p)
        print(f"Frase {i} ({dur:.1f} s de audio, {archivo.name})")
        print(f"  Esperado:  {frase}")
        print(f"  Entendido: {entendido}")
        print(f"  Parecido: {p:.0%} | Kokoro: {ms_voz:.0f} ms | Whisper: {ms_oido:.0f} ms")
        print()

    promedio = sum(resultados) / len(resultados)
    print(f"Parecido promedio: {promedio:.0%}")
    return 0 if promedio >= 0.8 else 1


if __name__ == "__main__":
    sys.exit(main())
