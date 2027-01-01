"""API del panel (CONTRATOS.md 5.3)."""
from datetime import timedelta

import pytest

from app.services import conversaciones, reloj
from tests.ayudas import NUMERO_ENVIO, WA_ID
from tests.conftest import AHORA
from tests.falsos import NEGOCIO_DEMO, NEGOCIO_OTRO

BASE = "/api/v1/admin"
TOKEN = {"Authorization": "Bearer token-huellitas"}
ID_FALSO = "11111111-1111-4111-8111-111111111111"
VENTANA = ("Pasaron más de 24 horas desde su último mensaje; WhatsApp no deja escribirle hasta que él vuelva a "
           "escribir")


def platica(datos, negocio_id=NEGOCIO_DEMO, wa_id=WA_ID, horas_desde_cliente=1):
    conv = conversaciones.de_whatsapp(negocio_id, wa_id, "Ana")
    conversaciones.guardar(conv, "cliente", "Hola")
    momento = (AHORA - timedelta(hours=horas_desde_cliente)).isoformat()
    return datos.actualizar_conversacion(conv["id"], {"ultimo_mensaje_cliente_en": momento})


def cita(datos, horas=20, estado="AGENDADA", telefono="5512345678", creada_dias=3):
    servicio = datos.filas("servicios", clave="consulta")[0]
    inicio = AHORA + timedelta(hours=horas)
    return datos.insertar("citas", {
        "negocio_id": NEGOCIO_DEMO, "folio": f"C-{len(datos.filas('citas')) + 1:04d}", "servicio_id": servicio["id"],
        "inicio": inicio.isoformat(), "fin": (inicio + timedelta(minutes=30)).isoformat(), "nombre_dueno": "Ana",
        "mascota": "Max", "especie": "perro", "telefono": telefono, "origen": "whatsapp", "estado": estado,
        "created_at": (AHORA - timedelta(days=creada_dias)).isoformat()})


RUTAS = [
    ("get", "/estado", None),
    ("post", f"/conversaciones/{ID_FALSO}/tomar", None),
    ("post", f"/conversaciones/{ID_FALSO}/soltar", None),
    ("post", f"/conversaciones/{ID_FALSO}/mensajes", {"texto": "hola"}),
    ("post", f"/citas/{ID_FALSO}/recordar", None),
    ("post", "/probar", {"texto": "hola", "conversacion_id": None}),
]


@pytest.mark.parametrize("metodo, ruta, cuerpo", RUTAS)
def test_sin_token_401(cliente, metodo, ruta, cuerpo):
    kwargs = {"json": cuerpo} if cuerpo is not None else {}
    assert getattr(cliente, metodo)(BASE + ruta, **kwargs).status_code == 401
    malo = getattr(cliente, metodo)(BASE + ruta, headers={"Authorization": "Bearer token-inventado"}, **kwargs)
    assert malo.status_code == 401 and isinstance(malo.json()["detail"], str)


@pytest.mark.parametrize("metodo, ruta, cuerpo", RUTAS)
def test_usuario_sin_negocio_403(cliente, metodo, ruta, cuerpo):
    kwargs = {"json": cuerpo} if cuerpo is not None else {}
    res = getattr(cliente, metodo)(BASE + ruta, headers={"Authorization": "Bearer token-sin-negocio"}, **kwargs)
    assert res.status_code == 403


def test_cosas_de_otro_negocio_403(cliente, datos):
    ajena = platica(datos, negocio_id=NEGOCIO_OTRO)
    for accion in ("tomar", "soltar"):
        assert cliente.post(f"{BASE}/conversaciones/{ajena['id']}/{accion}", headers=TOKEN).status_code == 403
    res = cliente.post(f"{BASE}/conversaciones/{ajena['id']}/mensajes", json={"texto": "hola"}, headers=TOKEN)
    assert res.status_code == 403
    cita_ajena = datos.insertar("citas", {**cita(datos), "negocio_id": NEGOCIO_OTRO, "id": ID_FALSO.replace("1", "3")})
    assert cliente.post(f"{BASE}/citas/{cita_ajena['id']}/recordar", headers=TOKEN).status_code == 403
    assert cliente.post(f"{BASE}/probar", json={"texto": "hola", "conversacion_id": ajena["id"]},
                        headers=TOKEN).status_code == 403
    # El dueño del otro negocio sí puede
    assert cliente.post(f"{BASE}/conversaciones/{ajena['id']}/tomar",
                        headers={"Authorization": "Bearer token-otro"}).status_code == 200


def test_no_existe_404(cliente, datos):
    assert cliente.post(f"{BASE}/conversaciones/{ID_FALSO}/tomar", headers=TOKEN).status_code == 404
    assert cliente.post(f"{BASE}/conversaciones/no-es-uuid/tomar", headers=TOKEN).status_code == 404
    assert cliente.post(f"{BASE}/citas/{ID_FALSO}/recordar", headers=TOKEN).status_code == 404


def test_tomar_y_soltar(cliente, datos, meta, ia_falsa):
    conv = platica(datos)
    res = cliente.post(f"{BASE}/conversaciones/{conv['id']}/tomar", headers=TOKEN)
    assert res.status_code == 200 and res.json() == {"estado": "HUMANO"}
    fila = datos.conversacion(conv["id"])
    assert fila["estado"] == "HUMANO" and fila["tomada_por"] == "usuario-huellitas"
    assert "Jesús tomó el chat" in datos.mensajes_de(conv["id"], "sistema")[-1]["texto"]

    # Soltar también saca de URGENCIA
    datos.actualizar_conversacion(conv["id"], {"estado": "URGENCIA"})
    res = cliente.post(f"{BASE}/conversaciones/{conv['id']}/soltar", headers=TOKEN)
    assert res.json() == {"estado": "BOT"}
    fila = datos.conversacion(conv["id"])
    assert fila["estado"] == "BOT" and fila["tomada_por"] is None


def test_mandar_mensaje_desde_el_panel(cliente, datos, meta):
    conv = platica(datos)
    res = cliente.post(f"{BASE}/conversaciones/{conv['id']}/mensajes", json={"texto": "Hola Ana, soy Jesús"},
                       headers=TOKEN)
    assert res.status_code == 200
    cuerpo = res.json()
    assert cuerpo["enviado"] is True
    mensaje = next(m for m in datos.filas("mensajes") if m["id"] == cuerpo["mensaje_id"])
    assert mensaje["rol"] == "humano" and mensaje["texto"] == "Hola Ana, soy Jesús" and mensaje["wa_message_id"]
    assert meta.textos_a(NUMERO_ENVIO) == ["Hola Ana, soy Jesús"]
    fila = datos.conversacion(conv["id"])
    assert fila["estado"] == "HUMANO" and fila["tomada_por"] == "usuario-huellitas"


def test_mandar_mensaje_en_urgencia_no_cambia_el_estado(cliente, datos, meta):
    conv = platica(datos)
    datos.actualizar_conversacion(conv["id"], {"estado": "URGENCIA"})
    cliente.post(f"{BASE}/conversaciones/{conv['id']}/mensajes", json={"texto": "Ya lo esperamos"}, headers=TOKEN)
    assert datos.conversacion(conv["id"])["estado"] == "URGENCIA"


def test_mandar_mensaje_con_ventana_vencida_409(cliente, datos, meta):
    conv = platica(datos, horas_desde_cliente=25)
    res = cliente.post(f"{BASE}/conversaciones/{conv['id']}/mensajes", json={"texto": "Hola"}, headers=TOKEN)
    assert res.status_code == 409 and res.json() == {"detail": VENTANA}
    assert meta.enviados == [] and datos.conversacion(conv["id"])["estado"] == "BOT"


def test_mandar_mensaje_errores(cliente, datos, meta):
    llamada = conversaciones.nueva(NEGOCIO_DEMO, "llamada")
    res = cliente.post(f"{BASE}/conversaciones/{llamada['id']}/mensajes", json={"texto": "Hola"}, headers=TOKEN)
    assert res.status_code == 400
    conv = platica(datos)
    assert cliente.post(f"{BASE}/conversaciones/{conv['id']}/mensajes", json={"texto": " "},
                        headers=TOKEN).status_code == 422
    meta.rechazar_a.add(NUMERO_ENVIO)
    res = cliente.post(f"{BASE}/conversaciones/{conv['id']}/mensajes", json={"texto": "Hola"}, headers=TOKEN)
    assert res.status_code == 502 and datos.filas("mensajes", rol="humano") == []


def test_estado(cliente, datos, meta, ia_falsa):
    datos.insertar("uso_ia", {"negocio_id": NEGOCIO_DEMO, "proveedor": "gemini", "modelo": "x", "para": "whatsapp",
                              "tokens_entrada": 10, "tokens_cache": 0, "tokens_salida": 5, "costo_usd": 0.0012})
    datos.insertar("uso_ia", {"negocio_id": NEGOCIO_DEMO, "proveedor": "gemini", "modelo": "x", "para": "whatsapp",
                              "tokens_entrada": 10, "tokens_cache": 0, "tokens_salida": 5, "costo_usd": 0.5,
                              "created_at": (AHORA - timedelta(days=1)).isoformat()})  # Ayer: no cuenta
    datos.insertar("uso_ia", {"negocio_id": NEGOCIO_OTRO, "proveedor": "gemini", "modelo": "x", "para": "whatsapp",
                              "tokens_entrada": 10, "tokens_cache": 0, "tokens_salida": 5, "costo_usd": 0.7})
    res = cliente.get(f"{BASE}/estado", headers=TOKEN)
    assert res.status_code == 200
    assert res.json() == {
        "bot_activo": True,
        "whatsapp": {"configurado": True, "conectado": True, "numero": "+1 555-000-0000",
                     "nombre_verificado": "Huellitas Demo"},
        "ia": {"proveedor": "gemini", "modelo": "gemini-falso"},
        "uso_hoy": {"llamadas_ia": 1, "costo_usd": 0.0012},
    }


def test_estado_sin_conexion_con_meta(cliente, datos, meta):
    meta.falla_info = True
    whatsapp = cliente.get(f"{BASE}/estado", headers=TOKEN).json()["whatsapp"]
    assert whatsapp == {"configurado": True, "conectado": False, "numero": "+1 555 000 0000", "nombre_verificado": None}
    datos.t["whatsapp_cuentas"].clear()
    whatsapp = cliente.get(f"{BASE}/estado", headers=TOKEN).json()["whatsapp"]
    assert whatsapp == {"configurado": False, "conectado": False, "numero": None, "nombre_verificado": None}


def test_recordar_cita(cliente, datos, meta):
    platica(datos)
    c = cita(datos)
    res = cliente.post(f"{BASE}/citas/{c['id']}/recordar", headers=TOKEN)
    assert res.status_code == 200 and res.json() == {"enviado": True}
    texto = meta.textos_a(NUMERO_ENVIO)[0]
    assert "le recordamos su cita" in texto and c["folio"] in texto and "(Mensaje de demostración)" in texto
    assert datos.cita(c["id"])["recordatorio_enviado_en"] == reloj.ahora().isoformat()


def test_recordar_errores(cliente, datos, meta, monkeypatch):
    cancelada = cita(datos, estado="CANCELADA")
    assert cliente.post(f"{BASE}/citas/{cancelada['id']}/recordar", headers=TOKEN).status_code == 409
    sin_ventana = cita(datos)
    platica(datos, horas_desde_cliente=30)
    res = cliente.post(f"{BASE}/citas/{sin_ventana['id']}/recordar", headers=TOKEN)
    assert res.status_code == 409 and "plantilla" in res.json()["detail"]
    assert meta.enviados == []
    # Con plantilla aprobada sí se manda
    from app.core.config import settings
    monkeypatch.setattr(settings, "WHATSAPP_PLANTILLA_RECORDATORIO", "recordatorio_cita")
    assert cliente.post(f"{BASE}/citas/{sin_ventana['id']}/recordar", headers=TOKEN).json() == {"enviado": True}
    plantilla = meta.enviados[0]
    assert plantilla["type"] == "template" and plantilla["to"] == NUMERO_ENVIO
    assert plantilla["template"]["name"] == "recordatorio_cita" and plantilla["template"]["language"] == {"code": "es_MX"}
    assert [p["text"] for p in plantilla["template"]["components"][0]["parameters"]][:2] == ["Ana", "Max"]


def test_probar(cliente, datos, ia_falsa, meta):
    ia_falsa.guion = lambda p: "¡Hola! ¿En qué le ayudo?"
    res = cliente.post(f"{BASE}/probar", json={"texto": "Hola", "conversacion_id": None}, headers=TOKEN)
    assert res.status_code == 200
    primera = res.json()
    assert primera["respuesta"] == "¡Hola! ¿En qué le ayudo?" and primera["accion"] == "SEGUIR"
    conv = datos.conversacion(primera["conversacion_id"])
    assert conv["canal"] == "prueba" and conv["contacto"].startswith("prueba-") and conv["negocio_id"] == NEGOCIO_DEMO

    # Sigue la misma conversación y agenda con origen "prueba"
    ia_falsa.guion = lambda p: (p.ejecutar("agendar_cita", {
        "servicio": "estetica", "fecha": "2026-12-02", "hora": "11:00", "nombre_dueno": "Jesús",
        "telefono": "5512345678", "mascota": "Coco", "especie": "perro"}), "¡Listo!")[1]
    segunda = cliente.post(f"{BASE}/probar", json={"texto": "Sí, agéndelo", "conversacion_id": conv["id"]},
                           headers=TOKEN).json()
    assert segunda["conversacion_id"] == conv["id"]
    assert segunda["respuesta"].startswith("¡Listo!") and "C-0001" in segunda["respuesta"] and "$350" in segunda["respuesta"]
    assert datos.filas("citas")[0]["origen"] == "prueba"
    assert len(ia_falsa.peticiones[-1].mensajes) == 3  # Recuerda la plática
    assert meta.enviados == []  # Nada sale por WhatsApp
    assert [u["para"] for u in datos.filas("uso_ia")] == ["prueba", "prueba"]


def test_probar_urgencia(cliente, datos, ia_falsa, meta):
    res = cliente.post(f"{BASE}/probar", json={"texto": "mi gato comió veneno para ratas"}, headers=TOKEN).json()
    assert res["accion"] == "TRANSFERIR" and "Tráigalo de inmediato" in res["respuesta"]
    assert datos.filas("urgencias")[0]["canal"] == "prueba" and ia_falsa.peticiones == []
    assert meta.enviados == []  # En la prueba no se molesta al médico de guardia
    luego = cliente.post(f"{BASE}/probar", json={"texto": "¿hola?", "conversacion_id": res["conversacion_id"]},
                         headers=TOKEN).json()
    assert "ya no contesta" in luego["respuesta"] and ia_falsa.peticiones == []


def test_terminar_prueba_cancela_sus_citas(cliente, datos, ia_falsa, meta):
    ia_falsa.guion = lambda p: (p.ejecutar("agendar_cita", {
        "servicio": "estetica", "fecha": "2026-12-02", "hora": "11:00", "nombre_dueno": "Jesús",
        "telefono": "5512345678", "mascota": "Coco", "especie": "perro"}), "¡Listo!")[1]
    cid = cliente.post(f"{BASE}/probar", json={"texto": "Agéndelo"}, headers=TOKEN).json()["conversacion_id"]
    assert datos.filas("citas")[0]["estado"] == "AGENDADA"

    res = cliente.post(f"{BASE}/probar/{cid}/terminar", headers=TOKEN)
    assert res.status_code == 200 and res.json() == {"ok": True, "citas_canceladas": 1}
    assert datos.filas("citas")[0]["estado"] == "CANCELADA" and datos.conversacion(cid)["estado"] == "CERRADA"
    # Ya no se puede seguir esa prueba, y terminarla otra vez no hace daño
    assert cliente.post(f"{BASE}/probar", json={"texto": "hola", "conversacion_id": cid}, headers=TOKEN).status_code == 409
    assert cliente.post(f"{BASE}/probar/{cid}/terminar", headers=TOKEN).json() == {"ok": True, "citas_canceladas": 0}


def test_terminar_prueba_errores(cliente, datos):
    wa = platica(datos)
    assert cliente.post(f"{BASE}/probar/{wa['id']}/terminar", headers=TOKEN).status_code == 400
    assert cliente.post(f"{BASE}/probar/{ID_FALSO}/terminar", headers=TOKEN).status_code == 404
    assert cliente.post(f"{BASE}/probar/{ID_FALSO}/terminar").status_code == 401


def test_probar_errores(cliente, datos):
    wa = platica(datos)
    res = cliente.post(f"{BASE}/probar", json={"texto": "hola", "conversacion_id": wa["id"]}, headers=TOKEN)
    assert res.status_code == 400
    res = cliente.post(f"{BASE}/probar", json={"texto": "hola", "conversacion_id": ID_FALSO}, headers=TOKEN)
    assert res.status_code == 404
    assert cliente.post(f"{BASE}/probar", json={"texto": ""}, headers=TOKEN).status_code == 422
