"""Descarga a `voz/modelos/` los modelos de voz que falten.

Uso (desde la carpeta voz):
    .venv\\Scripts\\python descargar_modelos.py

Descarga solo lo aprobado:
- Whisper `small` ya convertido para faster-whisper: Hugging Face `Systran/faster-whisper-small` (~480 MB).
- Kokoro v1.0 de GitHub `thewh1teagle/kokoro-onnx`: `kokoro-v1.0.onnx` (~310 MB) y `voices-v1.0.bin` (~27 MB).

Si un archivo ya está, no lo vuelve a bajar. `voz/modelos/` no se sube a git.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from app.config import CARPETA_MODELOS, KOKORO_MODELO, KOKORO_VOCES, carpeta_whisper, cargar_config

# Todo lo de Hugging Face (caché, archivos temporales) se queda dentro de voz/modelos/.
os.environ.setdefault("HF_HOME", str(CARPETA_MODELOS / ".hf"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

KOKORO_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
ARCHIVOS_WHISPER = ["config.json", "model.bin", "tokenizer.json", "vocabulary.txt", "vocabulary.json"]
MODELOS_WHISPER_APROBADOS = {"small"}


def _mb(n: int) -> str:
    return f"{n / 1_048_576:.0f} MB"


def descargar_archivo(url: str, destino: Path) -> None:
    """Baja `url` a `destino` con avance en pantalla. Escribe primero un `.parcial` y luego lo renombra."""
    import httpx

    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".parcial")
    inicio = time.perf_counter()
    with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(60.0, connect=15.0)) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length") or 0)
        hecho = 0
        ultimo = 0.0
        with open(parcial, "wb") as f:
            for trozo in r.iter_bytes(1 << 20):
                f.write(trozo)
                hecho += len(trozo)
                ahora = time.perf_counter()
                if ahora - ultimo > 2:
                    ultimo = ahora
                    avance = f"{_mb(hecho)} de {_mb(total)}" if total else _mb(hecho)
                    print(f"   {destino.name}: {avance}", flush=True)
    if total and parcial.stat().st_size != total:
        raise RuntimeError(f"La descarga de {destino.name} quedó incompleta; vuelve a correr el script.")
    parcial.replace(destino)
    print(f"   {destino.name}: listo ({_mb(destino.stat().st_size)} en {time.perf_counter() - inicio:.0f} s)")


def descargar_whisper(modelo: str) -> None:
    carpeta = carpeta_whisper(modelo)
    if (carpeta / "model.bin").exists() and (carpeta / "config.json").exists():
        print(f"Whisper {modelo}: ya está en {carpeta}")
        return
    if modelo not in MODELOS_WHISPER_APROBADOS:
        print(f"Aviso: WHISPER_MODELO={modelo} no es el aprobado para el demo (small). Se descarga igual.")
    from huggingface_hub import snapshot_download

    repo = f"Systran/faster-whisper-{modelo}"
    print(f"Whisper {modelo}: bajando {repo} a {carpeta} ...")
    inicio = time.perf_counter()
    snapshot_download(repo_id=repo, local_dir=carpeta, allow_patterns=ARCHIVOS_WHISPER)
    print(f"Whisper {modelo}: listo en {time.perf_counter() - inicio:.0f} s")


def descargar_kokoro() -> None:
    for destino in (KOKORO_MODELO, KOKORO_VOCES):
        if destino.exists():
            print(f"Kokoro: {destino.name} ya está")
            continue
        print(f"Kokoro: bajando {destino.name} ...")
        descargar_archivo(KOKORO_BASE + destino.name, destino)


def main() -> int:
    config = cargar_config()
    CARPETA_MODELOS.mkdir(parents=True, exist_ok=True)
    try:
        descargar_whisper(config.whisper_modelo)
        descargar_kokoro()
    except Exception as e:  # noqa: BLE001 - se reporta tal cual a la persona
        print(f"No se pudo descargar: {e}", file=sys.stderr)
        return 1
    print("Modelos listos en", CARPETA_MODELOS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
