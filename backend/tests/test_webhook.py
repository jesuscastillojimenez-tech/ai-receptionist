"""Webhook de la WhatsApp Cloud API: verificación, firma, idempotencia y negocio por phone_number_id."""
from app.core.config import settings
from tests.ayudas import NUMERO_ENVIO, URL_WEBHOOK, WA_ID, mensaje_meta, publicar, webhook
from tests.falsos import NEGOCIO_DEMO, PHONE_NUMBER_ID_OTRO


def test_salud(cliente):
    assert cliente.get("/").json() == {"estado": "activo", "servicio": "Recepcionista API"}


def test_verificacion_get_correcta(cliente):
    res = cliente.get(URL_WEBHOOK, params={"hub.mode": "subscribe", "hub.verify_token": "token-de-verificacion",
                                           "hub.challenge": "1158201444"})
    assert res.status_code == 200
    assert res.text == "1158201444"
    assert res.headers["content-type"].startswith("text/plain")


def test_verificacion_get_incorrecta(cliente):
    malo = cliente.get(URL_WEBHOOK, params={"hub.mode": "subscribe", "hub.verify_token": "otro", "hub.challenge": "1"})
    assert malo.status_code == 403
    sin_modo = cliente.get(URL_WEBHOOK, params={"hub.verify_token": "token-de-verificacion", "hub.challenge": "1"})
    assert sin_modo.status_code == 403


def test_verificacion_sin_token_configurado_siempre_falla(cliente, monkeypatch):
    monkeypatch.setattr(settings, "WHATSAPP_VERIFY_TOKEN", "")
    res = cliente.get(URL_WEBHOOK, params={"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "1"})
    assert res.status_code == 403


def test_firma_invalida_401(cliente, datos, meta, lotes):
    payload = webhook(mensaje_meta("Hola"))
    assert publicar(cliente, payload, firma="sha256=" + "0" * 64).status_code == 401
    assert publicar(cliente, payload, firma=None).status_code == 401
    assert datos.filas("mensajes") == [] and meta.enviados == []


def test_sin_secreto_se_acepta_solo_en_desarrollo(cliente, monkeypatch, lotes):
    monkeypatch.setattr(settings, "WHATSAPP_APP_SECRET", "")
    payload = webhook(mensaje_meta("Hola"))
    monkeypatch.setattr(settings, "ENTORNO", "produccion")
    assert publicar(cliente, payload, firma=None).status_code == 401
    monkeypatch.setattr(settings, "ENTORNO", "desarrollo")
    assert publicar(cliente, payload, firma=None).status_code == 200
    lotes.esperar(1)


def test_mensaje_de_texto_se_contesta_y_se_guarda(cliente, datos, meta, ia_falsa, lotes):
    ia_falsa.guion = lambda p: "¡Hola! Soy Lucía, de Huellitas. ¿En qué le ayudo?"
    res = publicar(cliente, webhook(mensaje_meta("Hola, buenas tardes")))
    assert res.status_code == 200 and res.json() == {"status": "ok"}
    lotes.esperar(1)

    # Se contestó a Meta con el número convertido (521 → 52) y con el token del .env
    assert meta.textos_a(NUMERO_ENVIO) == ["¡Hola! Soy Lucía, de Huellitas. ¿En qué le ayudo?"]
    envio = next(p for p in meta.peticiones if p["json"] and p["json"].get("type") == "text")
    assert envio["url"].endswith("/v24.0/100000000000001/messages")
    assert envio["auth"] == "Bearer token-de-meta"
    # Palomitas azules y "escribiendo…"
    assert meta.leidos and meta.leidos[0]["message_id"] == "wamid.cliente1"
    assert meta.leidos[0]["typing_indicator"] == {"type": "text"}

    conv = datos.filas("conversaciones")[0]
    assert conv["negocio_id"] == NEGOCIO_DEMO and conv["canal"] == "whatsapp" and conv["contacto"] == WA_ID
    assert conv["telefono"] == "5512345678" and conv["nombre_contacto"] == "Ana López" and conv["estado"] == "BOT"
    guardados = [(m["rol"], m["texto"], m["wa_message_id"]) for m in datos.mensajes_de(conv["id"])]
    assert guardados == [("cliente", "Hola, buenas tardes", "wamid.cliente1"),
                         ("asistente", "¡Hola! Soy Lucía, de Huellitas. ¿En qué le ayudo?", "wamid.enviado1")]
    # Y el gasto de IA quedó anotado
    uso = datos.filas("uso_ia")
    assert len(uso) == 1 and uso[0]["negocio_id"] == NEGOCIO_DEMO and uso[0]["para"] == "whatsapp"
    assert uso[0]["tokens_entrada"] == 1200 and uso[0]["costo_usd"] > 0


def test_mensaje_duplicado_se_ignora(cliente, datos, meta, ia_falsa, lotes):
    payload = webhook(mensaje_meta("Hola", msg_id="wamid.repetido"))
    publicar(cliente, payload)
    lotes.esperar(1)
    publicar(cliente, payload)  # Meta reintenta el mismo mensaje
    publicar(cliente, payload)
    assert len(datos.filas("whatsapp_mensajes_procesados")) == 1
    assert len(datos.filas("mensajes", rol="cliente")) == 1
    assert len(meta.enviados) == 1 and len(ia_falsa.peticiones) == 1


def test_numero_de_cuenta_desconocido_se_ignora(cliente, datos, meta, ia_falsa, lotes):
    res = publicar(cliente, webhook(mensaje_meta("Hola"), phone_number_id="999999999"))
    assert res.status_code == 200
    assert datos.filas("conversaciones") == [] and datos.filas("whatsapp_mensajes_procesados") == []
    assert meta.enviados == [] and ia_falsa.peticiones == []
    assert lotes.terminados == 0


def test_cuenta_inactiva_se_ignora(cliente, datos, meta, lotes):
    for c in datos.t["whatsapp_cuentas"]:
        c["activo"] = False
    publicar(cliente, webhook(mensaje_meta("Hola")))
    assert datos.filas("conversaciones") == [] and meta.enviados == []


def test_el_negocio_sale_del_phone_number_id(cliente, datos, meta, ia_falsa, lotes):
    publicar(cliente, webhook(mensaje_meta("Hola"), phone_number_id=PHONE_NUMBER_ID_OTRO))
    lotes.esperar(1)
    conv = datos.filas("conversaciones")[0]
    assert conv["negocio_id"] == "00000000-0000-4000-8000-000000000002"
    # Esa cuenta trae su propio token
    envio = next(p for p in meta.peticiones if p["json"] and p["json"].get("type") == "text")
    assert envio["auth"] == "Bearer token-propio" and PHONE_NUMBER_ID_OTRO in envio["url"]


def test_mensajes_seguidos_se_contestan_juntos(cliente, datos, meta, ia_falsa, lotes, monkeypatch):
    from app.api.v1 import webhooks
    monkeypatch.setattr(webhooks.agrupador, "_espera", 0.6)  # Margen para que lleguen los tres
    publicar(cliente, webhook(mensaje_meta("Hola", msg_id="wamid.a")))
    publicar(cliente, webhook(mensaje_meta("quiero una cita", msg_id="wamid.b")))
    publicar(cliente, webhook(mensaje_meta("para mi gato", msg_id="wamid.c")))
    lotes.esperar(1)
    assert len(ia_falsa.peticiones) == 1  # Una sola respuesta para los tres
    assert ia_falsa.peticiones[0].mensajes[-1] == {"rol": "usuario", "texto": "Hola\nquiero una cita\npara mi gato"}
    assert len(datos.filas("mensajes", rol="cliente")) == 3
    assert len(meta.enviados) == 1


def test_avisos_de_entrega_no_hacen_nada(cliente, datos, meta, lotes):
    payload = {"entry": [{"changes": [{"value": {"metadata": {"phone_number_id": "100000000000001"},
                                                 "statuses": [{"id": "wamid.x", "status": "delivered"}]}}]}]}
    assert publicar(cliente, payload).status_code == 200
    assert datos.filas("mensajes") == [] and meta.enviados == []


def test_json_invalido_400(cliente):
    from tests.ayudas import firmar
    cuerpo = b"esto no es json"
    res = cliente.post(URL_WEBHOOK, content=cuerpo, headers={"X-Hub-Signature-256": firmar(cuerpo)})
    assert res.status_code == 400 and "detail" in res.json()


def test_cors_del_panel(cliente):
    res = cliente.options("/api/v1/admin/estado", headers={
        "Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "Authorization"})
    assert res.headers.get("access-control-allow-origin") == "http://localhost:3000"
    red_local = cliente.options("/api/v1/admin/estado", headers={
        "Origin": "http://192.168.1.20:3000", "Access-Control-Request-Method": "GET"})
    assert red_local.headers.get("access-control-allow-origin") == "http://192.168.1.20:3000"
    ajeno = cliente.options("/api/v1/admin/estado", headers={
        "Origin": "https://sitio-ajeno.com", "Access-Control-Request-Method": "GET"})
    assert ajeno.headers.get("access-control-allow-origin") is None
