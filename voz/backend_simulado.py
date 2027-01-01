"""Backend de mentiras para probar la página de llamada sin el backend real (solo la API interna, CONTRATOS 5.2).

Uso (desde la carpeta voz, en otra terminal):
    .venv\\Scripts\\python -m uvicorn backend_simulado:app --port 8010
y en voz/.env: BACKEND_URL=http://localhost:8010 (la CLAVE_INTERNA debe ser la misma que en voz/.env).

Respuestas fijas: "veneno", "convulsiona" o "no respira" -> TRANSFERIR; "adiós", "es todo" o "nada más" -> COLGAR;
lo demás -> SEGUIR. No usa IA ni base de datos.
"""

from __future__ import annotations

import os
import uuid

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
app = FastAPI(title="Backend simulado (solo pruebas)")
llamadas: dict[str, dict] = {}


def _revisar(clave: str | None) -> None:
    esperada = os.getenv("CLAVE_INTERNA") or ""
    if not esperada or clave != esperada:
        raise HTTPException(401, "No autorizado")


@app.post("/api/v1/interno/llamadas")
def iniciar(cuerpo: dict, x_clave_interna: str | None = Header(None)):
    _revisar(x_clave_interna)
    if not cuerpo.get("negocio_id"):
        raise HTTPException(404, "No existe el negocio")
    cid = str(uuid.uuid4())
    llamadas[cid] = {"terminada": False, "turnos": []}
    return {
        "conversacion_id": cid,
        "saludo": "Hospital Veterinario Huellitas, le atiende Lucía, asistente virtual. Esta llamada puede grabarse. "
        "¿En qué le puedo ayudar?",
        "negocio": {"nombre": "Hospital Veterinario Huellitas", "nombre_asistente": "Lucía"},
    }


@app.post("/api/v1/interno/llamadas/{cid}/turno")
def turno(cid: str, cuerpo: dict, x_clave_interna: str | None = Header(None)):
    _revisar(x_clave_interna)
    if cid not in llamadas:
        raise HTTPException(404, "No existe la conversación")
    if llamadas[cid]["terminada"]:
        raise HTTPException(409, "La llamada ya terminó")
    texto = str(cuerpo.get("texto") or "").lower()
    llamadas[cid]["turnos"].append(texto)
    if any(p in texto for p in ("veneno", "convulsiona", "no respira")):
        return {
            "respuesta": "Tráigalo de inmediato, no necesita cita. Estamos en Avenida Siempre Viva 123. "
            "Le paso con el médico de guardia.",
            "accion": "TRANSFERIR",
            "telefono_transferencia": "5598765432",
        }
    if any(p in texto for p in ("adiós", "adios", "es todo", "nada más", "nada mas")):
        return {"respuesta": "Con gusto. Que tenga muy buen día.", "accion": "COLGAR", "telefono_transferencia": None}
    return {
        "respuesta": "Claro. Tengo lugar mañana a las 10:00 o a las 10:30. ¿Cuál le acomoda?",
        "accion": "SEGUIR",
        "telefono_transferencia": None,
    }


@app.post("/api/v1/interno/llamadas/{cid}/terminar")
def terminar(cid: str, cuerpo: dict | None = None, x_clave_interna: str | None = Header(None)):
    _revisar(x_clave_interna)
    if cid not in llamadas:
        raise HTTPException(404, "No existe la conversación")
    llamadas[cid]["terminada"] = True
    n = len(llamadas[cid]["turnos"])
    return {"resumen": f"Llamada de prueba con {n} turno(s). (Resumen del backend simulado.)"}
