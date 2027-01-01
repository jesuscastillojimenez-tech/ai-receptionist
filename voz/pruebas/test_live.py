"""Llamada con Gemini Live: puente página <-> Gemini con un Gemini falso y el backend simulado."""

from __future__ import annotations

import asyncio
import contextlib
import csv
import json

from app.live import Evento, Llamada, costo_usd
from conftest import CONVERSACION, SALUDO, armar_entorno

ESPERAR_AUDIO = "ESPERAR_AUDIO"            # hasta que la página mande audio
ESPERAR_SEGUNDO_TEXTO = "ESPERAR_TEXTO_2"  # hasta que el puente mande un segundo texto (aviso de urgencia)
ESPERAR_RESPUESTA = "ESPERAR_RESPUESTA"    # hasta que el puente conteste una herramienta
VOZ = b"\x01\x00" * 240


class SesionFalsa:
    def __init__(self, guion):
        self.guion = guion
        self.audios: list[bytes] = []
        self.textos: list[str] = []
        self.respuestas: list[list[tuple[Llamada, dict]]] = []

    async def enviar_audio(self, pcm16: bytes) -> None:
        self.audios.append(pcm16)

    async def enviar_texto(self, texto: str) -> None:
        self.textos.append(texto)

    async def responder_herramientas(self, respuestas) -> None:
        self.respuestas.append(respuestas)

    async def _esperar(self, condicion) -> None:
        for _ in range(500):
            if condicion():
                return
            await asyncio.sleep(0.01)
        raise AssertionError("El puente no mandó lo que esperaba el guion")

    async def eventos(self):
        for paso in self.guion:
            if paso == ESPERAR_AUDIO:
                await self._esperar(lambda: self.audios)
            elif paso == ESPERAR_SEGUNDO_TEXTO:
                await self._esperar(lambda: len(self.textos) >= 2)
            elif paso == ESPERAR_RESPUESTA:
                await self._esperar(lambda: self.respuestas)
            else:
                yield paso
        await asyncio.sleep(3600)  # Una sesión real se queda abierta


class ConectorFalso:
    descripcion = "Gemini Live falso"
    modelo = "gemini-live-falso"

    def __init__(self, guion=(), falla: Exception | None = None):
        self.guion = list(guion)
        self.falla = falla
        self.sesiones: list[SesionFalsa] = []
        self.sistema = ""
        self.herramientas: list[dict] = []

    @contextlib.asynccontextmanager
    async def conectar(self, sistema, herramientas):
        if self.falla:
            raise self.falla
        self.sistema, self.herramientas = sistema, herramientas
        s = SesionFalsa(self.guion)
        self.sesiones.append(s)
        yield s


def saludo_dicho():
    return [Evento("audio", VOZ), Evento("recepcionista", SALUDO), Evento("turno_fin")]


def recibir_todo(ws, mandar_audio=True, extra=None) -> tuple[list[dict], int]:
    """Lee hasta que el servidor cierra. Manda audio después del primer turno (y `extra` si se da)."""
    textos, bytes_recibidos, mandado = [], 0, False
    while True:
        msg = ws.receive()
        if msg["type"] == "websocket.close":
            return textos, bytes_recibidos
        if msg.get("bytes"):
            bytes_recibidos += len(msg["bytes"])
            continue
        ev = json.loads(msg["text"])
        textos.append(ev)
        if ev["tipo"] == "turno_fin" and not mandado and mandar_audio:
            mandado = True
            ws.send_bytes(b"\x00\x00" * 960)
            for orden in extra or []:
                ws.send_text(json.dumps(orden))


def test_llamada_live_completa(tmp_path):
    guion = [
        *saludo_dicho(),
        ESPERAR_AUDIO,
        Evento("persona", "¿Cuánto cuesta"), Evento("persona", " la consulta?"),
        Evento("audio", VOZ), Evento("recepcionista", "Cuesta cuatrocientos"), Evento("recepcionista", " cincuenta pesos."),
        Evento("turno_fin"),
        Evento("uso", {"entrada": {"AUDIO": 1000, "TEXT": 2000}, "salida": {"AUDIO": 500}}),
        Evento("herramientas", [Llamada("h1", "terminar_llamada", {})]),
        ESPERAR_RESPUESTA,
        Evento("audio", VOZ), Evento("recepcionista", "Que le vaya muy bien."), Evento("turno_fin"),
    ]
    conector = ConectorFalso(guion)
    cliente, backend, *_ = armar_entorno(tmp_path, conector_live=conector)
    with cliente, cliente.websocket_connect("/api/live") as ws:
        eventos, recibidos = recibir_todo(ws, extra=[{"tipo": "latencia", "ms": 850}])

    assert eventos[0] == {"tipo": "llamada", "conversacion_id": CONVERSACION, "saludo": SALUDO,
                          "negocio": {"nombre": "Hospital Veterinario Huellitas", "nombre_asistente": "Lucía"}}
    assert recibidos == len(VOZ) * 3
    assert eventos[-1] == {"tipo": "accion", "accion": "COLGAR", "telefono": None}
    assert {"tipo": "pensando"} in eventos
    # Gemini recibió las instrucciones, las herramientas, la orden de saludar y el audio de la página
    sesion = conector.sesiones[0]
    assert "Eres Lucía" in conector.sistema and [h["nombre"] for h in conector.herramientas][-1] == "terminar_llamada"
    assert SALUDO in sesion.textos[0] and sesion.audios == [b"\x00\x00" * 960]
    ll, respuesta = sesion.respuestas[0][0]
    assert ll.nombre == "terminar_llamada" and respuesta == {"resultado": "La llamada terminará después de tu despedida."}
    # Se guardó lo que se dijo (el saludo ya lo había guardado el backend)
    assert backend.mensajes_live == [
        {"rol": "cliente", "texto": "¿Cuánto cuesta la consulta?"},
        {"rol": "asistente", "texto": "Cuesta cuatrocientos cincuenta pesos."},
        {"rol": "asistente", "texto": "Que le vaya muy bien."},
    ]
    assert backend.usos_live == [{"modelo": "gemini-live-falso", "tokens_entrada": 3000, "tokens_salida": 500,
                                  "costo_usd": costo_usd({"AUDIO": 1000, "TEXT": 2000}, {"AUDIO": 500})}]
    with open(tmp_path / "latencias.csv", encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
    assert {f["paso"] for f in filas} == {"live_saludo", "live_turno"}
    assert next(f for f in filas if f["paso"] == "live_turno")["primer_audio_ms"] == "850"


def test_urgencia_que_detecta_el_backend_transfiere(tmp_path):
    guion = [
        *saludo_dicho(),
        ESPERAR_AUDIO,
        Evento("persona", "Mi perro se comió veneno para ratas"),
        Evento("audio", VOZ), Evento("recepcionista", "¿Cuándo pasó?"),
        ESPERAR_SEGUNDO_TEXTO,
        Evento("interrumpido"),
        Evento("audio", VOZ), Evento("recepcionista", "Por lo que me cuenta, es una urgencia."), Evento("turno_fin"),
    ]
    conector = ConectorFalso(guion)
    cliente, backend, *_ = armar_entorno(tmp_path, conector_live=conector)
    with cliente, cliente.websocket_connect("/api/live") as ws:
        eventos, _ = recibir_todo(ws)
    assert eventos[-1] == {"tipo": "accion", "accion": "TRANSFERIR", "telefono": "5511112222"}
    assert {"tipo": "interrumpido"} in eventos
    aviso = conector.sesiones[0].textos[1]
    assert "Di exactamente" in aviso and "Tráigalo de inmediato" in aviso
    assert [m["rol"] for m in backend.mensajes_live] == ["cliente", "asistente", "asistente"]


def test_colgar_desde_la_pagina(tmp_path):
    conector = ConectorFalso([*saludo_dicho()])
    cliente, backend, *_ = armar_entorno(tmp_path, conector_live=conector)
    with cliente, cliente.websocket_connect("/api/live") as ws:
        eventos, _ = recibir_todo(ws, extra=[{"tipo": "colgar"}])
    assert not any(e["tipo"] == "accion" for e in eventos)
    assert backend.mensajes_live == [] and backend.usos_live == []


def test_si_gemini_no_conecta_pide_la_voz_de_respaldo(tmp_path):
    conector = ConectorFalso(falla=RuntimeError("sin red"))
    cliente, backend, *_ = armar_entorno(tmp_path, conector_live=conector)
    with cliente, cliente.websocket_connect("/api/live") as ws:
        eventos, _ = recibir_todo(ws, mandar_audio=False)
    assert [e["tipo"] for e in eventos] == ["llamada", "error"]
    assert eventos[1] == {"tipo": "error", "respaldo": True,
                          "detalle": "La voz en línea no está disponible (RuntimeError)."}
    assert backend.rutas()[-1] == f"/api/v1/interno/llamadas/{CONVERSACION}/terminar"  # No queda abierta


def test_saludo_guardado_suena_al_instante_desde_la_segunda_llamada(tmp_path):
    saludo_largo = [Evento("audio", VOZ * 120), Evento("recepcionista", SALUDO), Evento("turno_fin")]
    primero = ConectorFalso(saludo_largo)
    cliente, *_ = armar_entorno(tmp_path, conector_live=primero)
    with cliente, cliente.websocket_connect("/api/live") as ws:
        recibir_todo(ws, extra=[{"tipo": "colgar"}])
    assert SALUDO in primero.sesiones[0].textos[0]  # La primera vez lo dice Gemini
    assert len(list((tmp_path / "saludos_live").glob("*.pcm"))) == 1

    segundo = ConectorFalso([])
    cliente, *_ = armar_entorno(tmp_path, conector_live=segundo)
    with cliente, cliente.websocket_connect("/api/live") as ws:
        llamada = ws.receive_json()
        texto = ws.receive_json()
        primer_audio = ws.receive_bytes()
        assert llamada["tipo"] == "llamada" and texto == {"tipo": "texto", "quien": "recepcionista", "texto": SALUDO}
        assert primer_audio == (VOZ * 120)[:len(primer_audio)]
        ws.send_text(json.dumps({"tipo": "colgar"}))
        recibir_todo(ws, mandar_audio=False)
    assert segundo.sesiones[0].textos == []  # Gemini ya no saluda
    assert "No vuelvas a saludar" in segundo.sistema


def test_no_cuelga_antes_de_dar_la_indicacion_de_urgencia(tmp_path):
    guion = [
        *saludo_dicho(),
        ESPERAR_AUDIO,
        Evento("persona", "Jadea y tiene la lengua morada"),
        Evento("herramientas", [Llamada("u1", "registrar_urgencia", {"descripcion": "lengua morada"})]),
        Evento("turno_fin"),  # Gemini avisa fin de turno al pedir la herramienta, antes de hablar
        ESPERAR_RESPUESTA,
        Evento("audio", VOZ), Evento("recepcionista", "Por lo que me cuenta, es una urgencia."), Evento("turno_fin"),
    ]
    conector = ConectorFalso(guion)
    cliente, backend, *_ = armar_entorno(tmp_path, conector_live=conector)
    backend.herramientas_live["registrar_urgencia"] = {
        "resultado": "Di exactamente esto: «Por lo que me cuenta, es una urgencia.»", "error": False,
        "accion": "TRANSFERIR", "telefono_transferencia": "5511112222"}
    with cliente, cliente.websocket_connect("/api/live") as ws:
        eventos, recibidos = recibir_todo(ws)
    assert eventos[-1] == {"tipo": "accion", "accion": "TRANSFERIR", "telefono": "5511112222"}
    assert recibidos == len(VOZ) * 2  # El saludo y la indicación: no se cortó antes
    assert backend.mensajes_live[-1] == {"rol": "asistente", "texto": "Por lo que me cuenta, es una urgencia."}


def test_backend_caido_no_pide_respaldo(tmp_path):
    cliente, backend, *_ = armar_entorno(tmp_path, conector_live=ConectorFalso())
    backend.caido = True
    with cliente, cliente.websocket_connect("/api/live") as ws:
        eventos, _ = recibir_todo(ws, mandar_audio=False)
    assert eventos[0]["tipo"] == "error" and eventos[0]["respaldo"] is False
    assert "backend" in eventos[0]["detalle"]


def test_pagina_y_estado_segun_el_modo(tmp_path):
    cliente, *_ = armar_entorno(tmp_path, conector_live=ConectorFalso())
    with cliente:
        assert "/estatico/llamada_live.js" in cliente.get("/llamada").text
        assert "/estatico/llamada.js" in cliente.get("/llamada?modo=local").text
        assert cliente.get("/estatico/llamada_live.js").status_code == 200
        assert cliente.get("/api/estado").json()["live"] == {"activo": True, "descripcion": "Gemini Live falso"}

    sin_live, *_ = armar_entorno(tmp_path)
    with sin_live:
        assert "/estatico/llamada.js" in sin_live.get("/llamada").text
        assert sin_live.get("/api/estado").json()["live"]["activo"] is False
        with sin_live.websocket_connect("/api/live") as ws:
            eventos, _ = recibir_todo(ws, mandar_audio=False)
        assert eventos[0]["tipo"] == "error" and eventos[0]["respaldo"] is True

    modo_local, *_ = armar_entorno(tmp_path, conector_live=ConectorFalso(), modo_llamada="local")
    with modo_local:
        assert "/estatico/llamada.js" in modo_local.get("/llamada").text


def test_costo_estimado():
    # 1 minuto de audio de la persona (1,500 tokens) y 1 minuto de la recepcionista: ~$0.0045 + $0.018
    assert costo_usd({"AUDIO": 1500}, {"AUDIO": 1500}) == 0.0225
    assert costo_usd({}, {}) == 0
