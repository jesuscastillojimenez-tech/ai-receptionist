"""API interna para la voz (CONTRATOS.md 5.2)."""
import pytest

from app.core.config import settings
from tests.falsos import NEGOCIO_DEMO

CLAVE = {"X-Clave-Interna": "clave-interna-de-prueba"}
BASE = "/api/v1/interno/llamadas"
ID_FALSO = "11111111-1111-4111-8111-111111111111"


def iniciar(cliente):
    res = cliente.post(BASE, json={"negocio_id": NEGOCIO_DEMO}, headers=CLAVE)
    assert res.status_code == 200, res.text
    return res.json()


@pytest.mark.parametrize("metodo, ruta, cuerpo", [
    ("post", BASE, {"negocio_id": NEGOCIO_DEMO}),
    ("post", f"{BASE}/{ID_FALSO}/turno", {"texto": "hola"}),
    ("post", f"{BASE}/{ID_FALSO}/terminar", {}),
])
def test_rutas_internas_sin_clave_401(cliente, metodo, ruta, cuerpo):
    assert getattr(cliente, metodo)(ruta, json=cuerpo).status_code == 401
    otra = getattr(cliente, metodo)(ruta, json=cuerpo, headers={"X-Clave-Interna": "otra"})
    assert otra.status_code == 401 and otra.json() == {"detail": "Clave interna incorrecta"}


def test_con_clave_interna_vacia_se_rechaza_todo(cliente, monkeypatch):
    monkeypatch.setattr(settings, "CLAVE_INTERNA", "")
    assert cliente.post(BASE, json={"negocio_id": NEGOCIO_DEMO}, headers={"X-Clave-Interna": ""}).status_code == 401
    assert cliente.post(BASE, json={"negocio_id": NEGOCIO_DEMO}, headers=CLAVE).status_code == 401


def test_iniciar_llamada(cliente, datos):
    llamada = iniciar(cliente)
    assert llamada["saludo"] == ("Hospital Veterinario Huellitas, le atiende Lucía, asistente virtual. Esta llamada "
                                 "puede grabarse. ¿En qué le puedo ayudar?")
    assert llamada["negocio"] == {"nombre": "Hospital Veterinario Huellitas", "nombre_asistente": "Lucía"}
    conv = datos.conversacion(llamada["conversacion_id"])
    assert conv["canal"] == "llamada" and conv["estado"] == "BOT"
    assert conv["contacto"].startswith("llamada-") and len(conv["contacto"]) == len("llamada-") + 8
    assert datos.mensajes_de(conv["id"])[0]["rol"] == "asistente"


def test_iniciar_errores(cliente, datos):
    assert cliente.post(BASE, json={"negocio_id": ID_FALSO}, headers=CLAVE).status_code == 404
    assert cliente.post(BASE, json={"negocio_id": "no-es-uuid"}, headers=CLAVE).status_code == 404
    assert cliente.post(BASE, json={}, headers=CLAVE).status_code == 422
    datos.t["negocios"][0]["bot_activo"] = False
    res = cliente.post(BASE, json={"negocio_id": NEGOCIO_DEMO}, headers=CLAVE)
    assert res.status_code == 409 and isinstance(res.json()["detail"], str)


def test_turno_normal_con_texto_para_voz(cliente, datos, ia_falsa):
    ia_falsa.guion = lambda p: "**Claro** 😊\n- La consulta cuesta $450.\n¿Le agendo una?"
    llamada = iniciar(cliente)
    res = cliente.post(f"{BASE}/{llamada['conversacion_id']}/turno", json={"texto": "cuánto cuesta la consulta"},
                       headers=CLAVE)
    assert res.status_code == 200
    cuerpo = res.json()
    assert cuerpo["accion"] == "SEGUIR" and cuerpo["telefono_transferencia"] is None
    assert "*" not in cuerpo["respuesta"] and "😊" not in cuerpo["respuesta"] and "\n" not in cuerpo["respuesta"]
    assert "450 pesos" in cuerpo["respuesta"]
    peticion = ia_falsa.peticiones[0]
    assert peticion.para == "llamada" and "terminar_llamada" in [h.nombre for h in peticion.herramientas]
    assert peticion.mensajes[0]["rol"] == "usuario" and peticion.mensajes[1]["rol"] == "asistente"  # El saludo
    roles = [m["rol"] for m in datos.mensajes_de(llamada["conversacion_id"])]
    assert roles == ["asistente", "cliente", "asistente"]
    assert datos.filas("uso_ia")[0]["para"] == "llamada"


def test_cita_por_llamada(cliente, datos, ia_falsa, meta):
    def guion(p):
        texto, error = p.ejecutar("agendar_cita", {
            "servicio": "consulta", "fecha": "2026-12-02", "hora": "16:30", "nombre_dueno": "Pedro",
            "telefono": "5587654321", "mascota": "Firulais", "especie": "perro"})
        assert not error and "dile el folio" in texto  # No hay WhatsApp abierto con ese número
        return "Listo, su folio es C-0001."

    ia_falsa.guion = guion
    llamada = iniciar(cliente)
    cliente.post(f"{BASE}/{llamada['conversacion_id']}/turno", json={"texto": "sí, agéndela"}, headers=CLAVE)
    cita = datos.filas("citas")[0]
    assert cita["origen"] == "llamada" and cita["conversacion_id"] == llamada["conversacion_id"]
    conv = datos.conversacion(llamada["conversacion_id"])
    assert conv["telefono"] == "5587654321" and conv["nombre_contacto"] == "Pedro"
    assert meta.enviados == []  # El bot nunca empieza una conversación de WhatsApp


def test_cita_por_llamada_confirma_por_whatsapp_si_hay_ventana(cliente, datos, ia_falsa, meta):
    from app.services import conversaciones
    conv_wa = conversaciones.de_whatsapp(NEGOCIO_DEMO, "5215587654321", "Pedro")
    conversaciones.guardar(conv_wa, "cliente", "Hola")  # Escribió hoy: ventana abierta
    resultados = []
    ia_falsa.guion = lambda p: (resultados.append(p.ejecutar("agendar_cita", {
        "servicio": "consulta", "fecha": "2026-12-02", "hora": "16:30", "nombre_dueno": "Pedro",
        "telefono": "5587654321", "mascota": "Firulais", "especie": "perro"})), "Listo.")[1]
    llamada = iniciar(cliente)
    cliente.post(f"{BASE}/{llamada['conversacion_id']}/turno", json={"texto": "sí"}, headers=CLAVE)
    assert "Se le mandó la confirmación por WhatsApp" in resultados[0][0]
    assert "C-0001" in meta.textos_a("525587654321")[0]


def test_urgencia_en_llamada_transfiere(cliente, datos, ia_falsa):
    llamada = iniciar(cliente)
    url = f"{BASE}/{llamada['conversacion_id']}/turno"
    res = cliente.post(url, json={"texto": "mi perro está convulsionando"}, headers=CLAVE).json()
    assert res["accion"] == "TRANSFERIR" and res["telefono_transferencia"] == "5511112222"
    assert "Tráigalo de inmediato" in res["respuesta"] and "Av. Ejemplo 123" in res["respuesta"]
    assert "📍" not in res["respuesta"]
    assert ia_falsa.peticiones == []
    urgencia = datos.filas("urgencias")[0]
    assert urgencia["canal"] == "llamada" and urgencia["conversacion_id"] == llamada["conversacion_id"]
    assert datos.conversacion(llamada["conversacion_id"])["estado"] == "URGENCIA"
    # Si sigue hablando, se repite la indicación sin crear otra urgencia
    otra = cliente.post(url, json={"texto": "¿bueno?"}, headers=CLAVE).json()
    assert otra["accion"] == "TRANSFERIR" and len(datos.filas("urgencias")) == 1


def test_urgencia_marcada_por_la_ia_en_llamada(cliente, datos, ia_falsa):
    ia_falsa.guion = lambda p: (p.ejecutar("registrar_urgencia", {"descripcion": "jadea y está morado",
                                                                  "nombre_dueno": "Pedro", "telefono": "5587654321"}),
                                "no se dice")[1]
    llamada = iniciar(cliente)
    res = cliente.post(f"{BASE}/{llamada['conversacion_id']}/turno", json={"texto": "jadea raro"}, headers=CLAVE).json()
    assert res["accion"] == "TRANSFERIR" and res["telefono_transferencia"] == "5511112222"
    assert datos.filas("urgencias")[0]["telefono"] == "5587654321"


def test_despedida_cuelga(cliente, datos, ia_falsa):
    ia_falsa.guion = lambda p: (p.ejecutar("terminar_llamada", {}), "Con gusto. Que le vaya muy bien a Firulais.")[1]
    llamada = iniciar(cliente)
    res = cliente.post(f"{BASE}/{llamada['conversacion_id']}/turno", json={"texto": "no, gracias"}, headers=CLAVE).json()
    assert res == {"respuesta": "Con gusto. Que le vaya muy bien a Firulais.", "accion": "COLGAR",
                   "telefono_transferencia": None}


def test_terminar_dos_veces_devuelve_el_mismo_resumen(cliente, datos, ia_falsa):
    llamada = iniciar(cliente)
    url = f"{BASE}/{llamada['conversacion_id']}"
    cliente.post(f"{url}/turno", json={"texto": "quiero una vacuna para Max"}, headers=CLAVE)
    ia_falsa.guion = lambda p: "Preguntó por una vacuna para Max; no agendó."
    primera = cliente.post(f"{url}/terminar", json={}, headers=CLAVE)
    assert primera.status_code == 200 and primera.json() == {"resumen": "Preguntó por una vacuna para Max; no agendó."}
    peticiones = len(ia_falsa.peticiones)
    segunda = cliente.post(f"{url}/terminar", json={}, headers=CLAVE)
    assert segunda.json() == primera.json() and len(ia_falsa.peticiones) == peticiones
    conv = datos.conversacion(llamada["conversacion_id"])
    assert conv["estado"] == "CERRADA" and conv["resumen"] == primera.json()["resumen"]
    assert any(u["para"] == "resumen" for u in datos.filas("uso_ia"))
    # Ya no acepta turnos
    tarde = cliente.post(f"{url}/turno", json={"texto": "¿sigue ahí?"}, headers=CLAVE)
    assert tarde.status_code == 409 and isinstance(tarde.json()["detail"], str)


def test_terminar_sin_hablar_y_resumen_sin_ia(cliente, datos, ia_falsa):
    llamada = iniciar(cliente)
    res = cliente.post(f"{BASE}/{llamada['conversacion_id']}/terminar", json={}, headers=CLAVE).json()
    assert res == {"resumen": "La persona colgó sin decir nada."} and ia_falsa.peticiones == []

    from app.services.ia import ErrorIA

    def falla(p):
        if p.para == "resumen":
            raise ErrorIA("sin internet")
        return p.ejecutar("agendar_cita", {"servicio": "vacuna", "fecha": "2026-12-03", "hora": "10:00",
                                           "nombre_dueno": "Pedro", "telefono": "5587654321", "mascota": "Max",
                                           "especie": "perro"})[0]

    ia_falsa.guion = falla
    otra = iniciar(cliente)
    cliente.post(f"{BASE}/{otra['conversacion_id']}/turno", json={"texto": "sí"}, headers=CLAVE)
    resumen = cliente.post(f"{BASE}/{otra['conversacion_id']}/terminar", json={}, headers=CLAVE).json()["resumen"]
    assert resumen == "Agendó vacunación para Max el jueves 3 de diciembre a las 10:00 (folio C-0001)."


def test_turno_errores(cliente, datos):
    assert cliente.post(f"{BASE}/{ID_FALSO}/turno", json={"texto": "hola"}, headers=CLAVE).status_code == 404
    assert cliente.post(f"{BASE}/no-uuid/terminar", json={}, headers=CLAVE).status_code == 404
    llamada = iniciar(cliente)
    vacio = cliente.post(f"{BASE}/{llamada['conversacion_id']}/turno", json={"texto": "  "}, headers=CLAVE)
    assert vacio.status_code == 422 and isinstance(vacio.json()["detail"], str)
    # Una conversación de WhatsApp no es una llamada
    from app.services import conversaciones
    wa = conversaciones.de_whatsapp(NEGOCIO_DEMO, "5215512345678", "Ana")
    assert cliente.post(f"{BASE}/{wa['id']}/turno", json={"texto": "hola"}, headers=CLAVE).status_code == 404
