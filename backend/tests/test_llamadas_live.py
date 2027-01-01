"""API interna para la llamada con Gemini Live (CONTRATOS.md 5.2.1)."""
import pytest

from tests.falsos import NEGOCIO_DEMO

CLAVE = {"X-Clave-Interna": "clave-interna-de-prueba"}
BASE = "/api/v1/interno/llamadas"
ID_FALSO = "11111111-1111-4111-8111-111111111111"


def iniciar(cliente) -> str:
    res = cliente.post(BASE, json={"negocio_id": NEGOCIO_DEMO}, headers=CLAVE)
    assert res.status_code == 200, res.text
    return res.json()["conversacion_id"]


def herramienta(cliente, cid, nombre, args=None):
    res = cliente.post(f"{BASE}/{cid}/live/herramienta", json={"nombre": nombre, "args": args or {}}, headers=CLAVE)
    assert res.status_code == 200, res.text
    return res.json()


@pytest.mark.parametrize("ruta, cuerpo", [
    ("live", {}),
    ("live/mensaje", {"rol": "cliente", "texto": "hola"}),
    ("live/herramienta", {"nombre": "fecha_hora_actual"}),
    ("live/uso", {"modelo": "gemini-3.8-live"}),
])
def test_rutas_live_sin_clave_401(cliente, ruta, cuerpo):
    assert cliente.post(f"{BASE}/{ID_FALSO}/{ruta}", json=cuerpo).status_code == 401


def test_preparar_live(cliente, datos):
    cid = iniciar(cliente)
    res = cliente.post(f"{BASE}/{cid}/live", headers=CLAVE)
    assert res.status_code == 200
    cuerpo = res.json()
    assert cuerpo["saludo"].startswith("Hospital Veterinario Huellitas, le atiende Lucía")
    assert "Voz en tiempo real" in cuerpo["sistema"] and "Consulta general" in cuerpo["sistema"]
    assert "hoy es martes 1 de diciembre de 2026" in cuerpo["sistema"]
    nombres = [h["nombre"] for h in cuerpo["herramientas"]]
    assert {"consultar_disponibilidad", "agendar_cita", "registrar_urgencia", "terminar_llamada"} <= set(nombres)
    agendar = next(h for h in cuerpo["herramientas"] if h["nombre"] == "agendar_cita")
    assert "consulta" in agendar["parametros"]["properties"]["servicio"]["enum"]
    assert cliente.post(f"{BASE}/{ID_FALSO}/live", headers=CLAVE).status_code == 404


def test_mensajes_se_guardan_en_orden(cliente, datos):
    cid = iniciar(cliente)
    for rol, texto in (("cliente", "¿Cuánto cuesta la consulta?"), ("asistente", "Cuesta cuatrocientos cincuenta pesos.")):
        res = cliente.post(f"{BASE}/{cid}/live/mensaje", json={"rol": rol, "texto": texto}, headers=CLAVE)
        assert res.status_code == 200 and res.json() == {"urgencia": None}
    assert [m["rol"] for m in datos.mensajes_de(cid)] == ["asistente", "cliente", "asistente"]
    vacio = cliente.post(f"{BASE}/{cid}/live/mensaje", json={"rol": "cliente", "texto": "  "}, headers=CLAVE)
    assert vacio.status_code == 422
    otro_rol = cliente.post(f"{BASE}/{cid}/live/mensaje", json={"rol": "sistema", "texto": "x"}, headers=CLAVE)
    assert otro_rol.status_code == 422


def test_detector_de_urgencias_en_lo_que_dice_la_persona(cliente, datos):
    cid = iniciar(cliente)
    url = f"{BASE}/{cid}/live/mensaje"
    res = cliente.post(url, json={"rol": "cliente", "texto": "mi perro se comió veneno para ratas"}, headers=CLAVE)
    urgencia = res.json()["urgencia"]
    assert urgencia["telefono"] == "5511112222" and "Tráigalo de inmediato" in urgencia["texto"]
    assert datos.conversacion(cid)["estado"] == "URGENCIA"
    assert datos.filas("urgencias")[0]["canal"] == "llamada"
    assert [m["rol"] for m in datos.mensajes_de(cid)] == ["asistente", "cliente", "sistema"]
    # Si sigue hablando, no se crea otra urgencia
    otra = cliente.post(url, json={"rol": "cliente", "texto": "sigue con convulsiones"}, headers=CLAVE).json()
    assert otra == {"urgencia": None} and len(datos.filas("urgencias")) == 1
    # Y si la IA también la marca, no se crea otra ni se repite la indicación si ya la dio
    r = herramienta(cliente, cid, "registrar_urgencia", {"descripcion": "veneno"})
    assert r["accion"] == "TRANSFERIR" and len(datos.filas("urgencias")) == 1
    assert "ya estaba registrada" in r["resultado"] and "no repitas nada" in r["resultado"]


def test_herramientas_de_agenda(cliente, datos, meta):
    cid = iniciar(cliente)
    libres = herramienta(cliente, cid, "consultar_disponibilidad", {"fecha": "2026-12-02", "servicio": "vacuna"})
    assert not libres["error"] and "16:30" in libres["resultado"] and libres["accion"] == "SEGUIR"
    cita = herramienta(cliente, cid, "agendar_cita", {
        "servicio": "consulta", "fecha": "2026-12-02", "hora": "16:30", "nombre_dueno": "Pedro",
        "telefono": "5587654321", "mascota": "Firulais", "especie": "perro"})
    assert not cita["error"] and "C-0001" in cita["resultado"]
    fila = datos.filas("citas")[0]
    assert fila["origen"] == "llamada" and fila["conversacion_id"] == cid
    assert datos.conversacion(cid)["nombre_contacto"] == "Pedro"
    faltan = herramienta(cliente, cid, "agendar_cita", {"servicio": "consulta"})
    assert faltan["error"] and "Faltan datos" in faltan["resultado"]
    no_existe = herramienta(cliente, cid, "hackear")
    assert no_existe["error"] and no_existe["accion"] == "SEGUIR"


def test_urgencia_marcada_por_la_ia(cliente, datos):
    cid = iniciar(cliente)
    r = herramienta(cliente, cid, "registrar_urgencia", {"descripcion": "jadea y está morado", "telefono": "5587654321"})
    assert r == {
        "resultado": r["resultado"], "error": False, "accion": "TRANSFERIR", "telefono_transferencia": "5511112222"}
    assert "Di exactamente" in r["resultado"] and "Tráigalo de inmediato" in r["resultado"]
    assert datos.filas("urgencias")[0]["telefono"] == "5587654321"
    assert datos.mensajes_de(cid)[-1]["rol"] == "sistema"


def test_terminar_llamada_y_luego_todo_409(cliente, datos, ia_falsa):
    cid = iniciar(cliente)
    r = herramienta(cliente, cid, "terminar_llamada")
    assert r["accion"] == "COLGAR" and not r["error"]
    ia_falsa.guion = lambda p: "Preguntó precios."
    cliente.post(f"{BASE}/{cid}/live/mensaje", json={"rol": "cliente", "texto": "gracias"}, headers=CLAVE)
    assert cliente.post(f"{BASE}/{cid}/terminar", headers=CLAVE).json() == {"resumen": "Preguntó precios."}
    assert cliente.post(f"{BASE}/{cid}/live", headers=CLAVE).status_code == 409
    assert cliente.post(f"{BASE}/{cid}/live/mensaje", json={"rol": "cliente", "texto": "hola"},
                        headers=CLAVE).status_code == 409
    assert cliente.post(f"{BASE}/{cid}/live/herramienta", json={"nombre": "fecha_hora_actual"},
                        headers=CLAVE).status_code == 409


def test_uso_de_live(cliente, datos):
    cid = iniciar(cliente)
    res = cliente.post(f"{BASE}/{cid}/live/uso", json={
        "modelo": "gemini-3.8-live", "tokens_entrada": 5000, "tokens_salida": 1200, "costo_usd": 0.0294}, headers=CLAVE)
    assert res.status_code == 200
    fila = datos.filas("uso_ia")[0]
    assert fila["modelo"] == "gemini-3.8-live" and fila["para"] == "llamada" and fila["costo_usd"] == 0.0294
    assert fila["tokens_entrada"] == 5000 and fila["tokens_salida"] == 1200
