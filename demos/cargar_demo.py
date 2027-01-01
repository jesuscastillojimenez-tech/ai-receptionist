"""Carga los datos de un negocio de demostración (un JSON de esta carpeta) en el negocio demo de Supabase.

Uso (desde la raíz del proyecto):
    backend\\.venv\\Scripts\\python demos\\cargar_demo.py demos\\huellitas.json

- Cambia los datos del negocio (nombre, dirección, horario, políticas...).
- Servicios: actualiza o crea los del archivo por su `clave`; los demás se DESACTIVAN (nunca se borran).
- Preguntas frecuentes: las del archivo quedan activas; las demás se desactivan (no se borran).
- No toca citas, pláticas ni el número de WhatsApp.
"""
import json
import sys
from pathlib import Path

import httpx
from dotenv import dotenv_values

NEGOCIO_DEMO = "00000000-0000-4000-8000-000000000001"
CAMPOS_NEGOCIO = ("nombre", "nombre_asistente", "giro", "direccion", "referencias", "telefono", "telefono_guardia",
                  "zona_horaria", "urgencias_24h", "horario_citas", "politicas")


def main(archivo: str) -> None:
    datos = json.loads(Path(archivo).read_text(encoding="utf-8"))
    env = dotenv_values(Path(__file__).resolve().parent.parent / "backend" / ".env")
    base = env["SUPABASE_URL"].rstrip("/") + "/rest/v1"
    h = {"apikey": env["SUPABASE_KEY"], "Authorization": f"Bearer {env['SUPABASE_KEY']}",
         "Content-Type": "application/json", "Prefer": "return=minimal"}
    with httpx.Client(headers=h, timeout=30) as c:
        def ok(r: httpx.Response) -> None:
            if r.status_code >= 300:
                raise SystemExit(f"Supabase respondió {r.status_code}: {r.text[:300]}")

        negocio = {k: v for k, v in datos["negocio"].items() if k in CAMPOS_NEGOCIO}
        ok(c.patch(f"{base}/negocios?id=eq.{NEGOCIO_DEMO}", json=negocio))

        claves = []
        for s in datos.get("servicios", []):
            fila = {"negocio_id": NEGOCIO_DEMO, "clave": s["clave"], "nombre": s["nombre"], "precio": s["precio"],
                    "minutos": s["minutos"], "descripcion": s.get("descripcion", ""), "activo": True,
                    "orden": s.get("orden", 0)}
            ok(c.post(f"{base}/servicios?on_conflict=negocio_id,clave", json=fila,
                      headers={"Prefer": "resolution=merge-duplicates,return=minimal"}))
            claves.append(s["clave"])
        existentes = c.get(f"{base}/servicios?negocio_id=eq.{NEGOCIO_DEMO}&select=id,clave").json()
        for s in existentes:
            if s["clave"] not in claves:
                ok(c.patch(f"{base}/servicios?id=eq.{s['id']}", json={"activo": False}))

        actuales = c.get(f"{base}/preguntas_frecuentes?negocio_id=eq.{NEGOCIO_DEMO}&select=id,pregunta").json()
        por_texto = {p["pregunta"].strip().lower(): p["id"] for p in actuales}
        usadas = set()
        for p in datos.get("preguntas", []):
            fila = {"pregunta": p["pregunta"], "respuesta": p["respuesta"], "activa": True, "orden": p.get("orden", 0)}
            pid = por_texto.get(p["pregunta"].strip().lower())
            if pid:
                ok(c.patch(f"{base}/preguntas_frecuentes?id=eq.{pid}", json=fila))
                usadas.add(pid)
            else:
                ok(c.post(f"{base}/preguntas_frecuentes", json={**fila, "negocio_id": NEGOCIO_DEMO}))
        for p in actuales:
            if p["id"] not in usadas and p["pregunta"].strip().lower() not in {
                    q["pregunta"].strip().lower() for q in datos.get("preguntas", [])}:
                ok(c.patch(f"{base}/preguntas_frecuentes?id=eq.{p['id']}", json={"activa": False}))

    print(f"Listo: ahora el demo es \"{negocio.get('nombre')}\" con {len(claves)} servicios y "
          f"{len(datos.get('preguntas', []))} preguntas frecuentes.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Uso: python demos/cargar_demo.py demos/<archivo>.json")
    main(sys.argv[1])
