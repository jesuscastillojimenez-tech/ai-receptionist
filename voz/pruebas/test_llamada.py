"""Flujo de la llamada con backend simulado (httpx.MockTransport) y motores de voz falsos."""

from __future__ import annotations

import csv

from app.main import FRASE_ERROR, FRASE_MUCHOS_ERRORES, FRASE_NO_ENTENDI, FRASE_NO_EXISTE, FRASE_TERMINADA
from conftest import CLAVE, CONVERSACION, NEGOCIO_DEMO, SALUDO, armar_entorno, es_wav, eventos, wav_de_prueba

TURNO = f"/api/llamadas/{CONVERSACION}/turno"
TERMINAR = f"/api/llamadas/{CONVERSACION}/terminar"


def iniciar(e):
    r = e.cliente.post("/api/llamadas")
    assert r.status_code == 200, r.text
    return eventos(r)


def turno_con_audio(e, segundos=1.0):
    return e.cliente.post(TURNO, files={"audio": ("frase.wav", wav_de_prueba(segundos), "audio/wav")})


# ------------------------------------------------------------------------------------------- página


def test_pagina_llamada_responde_200(entorno):
    r = entorno.cliente.get("/llamada")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "Llamar" in r.text and "/estatico/llamada.js" in r.text
    assert entorno.cliente.get("/estatico/llamada.js").status_code == 200
    assert entorno.cliente.get("/estatico/llamada.css").status_code == 200


def test_raiz_lleva_a_la_pagina(entorno):
    r = entorno.cliente.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/llamada"


def test_estado_dice_que_la_voz_esta_lista(entorno):
    d = entorno.cliente.get("/api/estado").json()
    assert d["listo"] is True and d["error"] is None and d["faltan"] == []


# ------------------------------------------------------------------------------------------ iniciar


def test_iniciar_manda_negocio_id_y_clave_correctos(entorno):
    ev = iniciar(entorno)
    assert entorno.backend.rutas() == ["/api/v1/interno/llamadas"]
    peticion = entorno.backend.peticiones[0]
    assert peticion.method == "POST"
    assert peticion.headers["X-Clave-Interna"] == CLAVE
    assert entorno.backend.cuerpo(0) == {"negocio_id": NEGOCIO_DEMO}

    primera = ev[0]
    assert primera["tipo"] == "llamada"
    assert primera["conversacion_id"] == CONVERSACION
    assert primera["saludo"] == SALUDO
    assert primera["negocio"] == {"nombre": "Hospital Veterinario Huellitas", "nombre_asistente": "Lucía"}
    audios = [x for x in ev if x["tipo"] == "audio"]
    assert len(audios) >= 2 and all(es_wav(a["audio_wav_base64"]) for a in audios)
    assert " ".join(entorno.kokoro.textos) == SALUDO  # el saludo se dice completo, frase por frase
    fin = ev[-1]
    assert fin["tipo"] == "fin"
    assert {"backend_ms", "sintetizar_ms", "total_ms", "primer_audio_ms"} <= set(fin["tiempos"])


def test_iniciar_sin_negocio_configurado_no_llama_al_backend(tmp_path):
    cliente, backend, *_ = armar_entorno(tmp_path, negocio_id="")
    with cliente:
        r = cliente.post("/api/llamadas")
    assert r.status_code == 503
    assert "NEGOCIO_ID" in r.json()["detail"]
    assert backend.peticiones == []


def test_iniciar_con_backend_caido_avisa_y_habla(entorno):
    entorno.backend.caido = True
    r = entorno.cliente.post("/api/llamadas")
    assert r.status_code == 503
    d = r.json()
    assert "backend" in d["detail"]
    assert es_wav(d["audio_wav_base64"])  # "Por el momento no podemos atender su llamada..."


def test_iniciar_con_bot_apagado_409(entorno):
    entorno.backend.status_iniciar = 409
    r = entorno.cliente.post("/api/llamadas")
    assert r.status_code == 409
    assert "apagada" in r.json()["detail"]


def test_iniciar_negocio_inexistente_404(entorno):
    entorno.backend.status_iniciar = 404
    r = entorno.cliente.post("/api/llamadas")
    assert r.status_code == 404
    assert "NEGOCIO_ID" in r.json()["detail"]


def test_iniciar_con_clave_equivocada(tmp_path):
    cliente, backend, *_ = armar_entorno(tmp_path, clave_interna="otra-clave")
    with cliente:
        r = cliente.post("/api/llamadas")
    assert r.status_code == 502
    assert "CLAVE_INTERNA" in r.json()["detail"]


# -------------------------------------------------------------------------------------------- turno


def test_turno_normal_transcribe_pregunta_al_backend_y_habla(entorno):
    iniciar(entorno)
    entorno.kokoro.textos.clear()
    r = turno_con_audio(entorno, segundos=1.0)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/x-ndjson")
    ev = eventos(r)

    muestras, prompt = entorno.whisper.llamadas[0]
    assert muestras == 16000  # 1 s a 16 kHz
    assert "Hospital Veterinario Huellitas" in prompt

    assert entorno.backend.rutas()[-1] == f"/api/v1/interno/llamadas/{CONVERSACION}/turno"
    assert entorno.backend.peticiones[-1].headers["X-Clave-Interna"] == CLAVE
    assert entorno.backend.cuerpo(-1) == {"texto": "quiero una cita para vacunar a mi perro mañana"}

    primera = ev[0]
    assert primera == {
        "tipo": "respuesta",
        "texto_usuario": "quiero una cita para vacunar a mi perro mañana",
        "respuesta": "Claro. ¿A qué hora le acomoda mañana?",
        "accion": "SEGUIR",
        "telefono_transferencia": None,
        "aviso": "",
    }
    audios = [x for x in ev if x["tipo"] == "audio"]
    assert [a["texto"] for a in audios] == ["Claro.", "¿A qué hora le acomoda mañana?"]
    assert entorno.kokoro.textos == ["Claro.", "¿A qué hora le acomoda mañana?"]
    tiempos = ev[-1]["tiempos"]
    for paso in ("audio_ms", "transcribir_ms", "backend_ms", "sintetizar_ms", "total_ms", "primer_audio_ms"):
        assert paso in tiempos, paso


def test_turno_registra_latencias_en_csv(entorno):
    iniciar(entorno)
    turno_con_audio(entorno)
    with open(entorno.config.archivo_latencias, encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
    assert [f["paso"] for f in filas] == ["saludo", "turno"]
    assert filas[1]["transcribir_ms"] != "" and filas[1]["backend_ms"] != "" and filas[1]["sintetizar_ms"] != ""
    assert filas[1]["accion"] == "SEGUIR"


def test_turno_con_texto_escrito_no_usa_whisper(entorno):
    iniciar(entorno)
    r = entorno.cliente.post(TURNO, data={"texto": "¿cuánto cuesta la consulta?"})
    assert eventos(r)[0]["texto_usuario"] == "¿cuánto cuesta la consulta?"
    assert entorno.whisper.llamadas == []
    assert entorno.backend.cuerpo(-1) == {"texto": "¿cuánto cuesta la consulta?"}


def test_turno_transferir_devuelve_telefono_y_cierra(entorno):
    entorno.backend.respuesta_turno = {
        "respuesta": "Tráigalo de inmediato, no necesita cita. Estamos en Av. Siempre Viva 123.",
        "accion": "TRANSFERIR",
        "telefono_transferencia": "5598765432",
    }
    iniciar(entorno)
    ev = eventos(turno_con_audio(entorno))
    assert ev[0]["accion"] == "TRANSFERIR"
    assert ev[0]["telefono_transferencia"] == "5598765432"
    assert any(x["tipo"] == "audio" for x in ev)  # primero dice la respuesta
    # La llamada ya quedó cerrada: otro turno no vuelve a preguntar al backend.
    llamadas_antes = len(entorno.backend.peticiones)
    ev2 = eventos(turno_con_audio(entorno))
    assert ev2[0]["accion"] == "COLGAR" and ev2[0]["aviso"] == "llamada_terminada"
    assert len(entorno.backend.peticiones) == llamadas_antes


def test_turno_colgar_despues_de_despedirse(entorno):
    entorno.backend.respuesta_turno = {
        "respuesta": "Con gusto. Que tenga buen día, saludos a Max.",
        "accion": "COLGAR",
        "telefono_transferencia": None,
    }
    iniciar(entorno)
    ev = eventos(turno_con_audio(entorno))
    assert ev[0]["accion"] == "COLGAR"
    assert ev[0]["respuesta"] == "Con gusto. Que tenga buen día, saludos a Max."
    assert [x["texto"] for x in ev if x["tipo"] == "audio"] == ["Con gusto.", "Que tenga buen día, saludos a Max."]


def test_turno_con_accion_desconocida_sigue_la_llamada(entorno):
    entorno.backend.respuesta_turno = {"respuesta": "Ok.", "accion": "BAILAR", "telefono_transferencia": None}
    iniciar(entorno)
    assert eventos(turno_con_audio(entorno))[0]["accion"] == "SEGUIR"


def test_respuesta_se_limpia_antes_de_decirla(entorno):
    entorno.backend.respuesta_turno = {
        "respuesta": "¡Listo! 🐶 **Su cita** quedó a las 10:30.\n- Folio C-0007",
        "accion": "SEGUIR",
        "telefono_transferencia": None,
    }
    iniciar(entorno)
    entorno.kokoro.textos.clear()
    ev = eventos(turno_con_audio(entorno))
    assert ev[0]["respuesta"].startswith("¡Listo! 🐶")  # en pantalla va el texto original
    dicho = " ".join(entorno.kokoro.textos)
    assert "🐶" not in dicho and "*" not in dicho and "-" not in dicho
    assert "diez y media de la mañana" in dicho
    assert "C 0 0 0 7" in dicho


# --------------------------------------------------------------------------- errores del backend en el turno


def test_backend_caido_en_turno_pide_que_repita(entorno):
    iniciar(entorno)
    entorno.backend.caido = True
    ev = eventos(turno_con_audio(entorno))
    assert ev[0]["respuesta"] == FRASE_ERROR
    assert ev[0]["accion"] == "SEGUIR" and ev[0]["aviso"] == "error_backend"
    assert any(x["tipo"] == "audio" for x in ev)


def test_backend_caido_tres_veces_cuelga(entorno):
    iniciar(entorno)
    entorno.backend.caido = True
    ultimos = [eventos(turno_con_audio(entorno))[0] for _ in range(3)]
    assert [u["accion"] for u in ultimos] == ["SEGUIR", "SEGUIR", "COLGAR"]
    assert ultimos[-1]["respuesta"] == FRASE_MUCHOS_ERRORES


def test_backend_error_500_pide_que_repita(entorno):
    iniciar(entorno)
    entorno.backend.status_turno = 500
    ev = eventos(turno_con_audio(entorno))
    assert ev[0]["respuesta"] == FRASE_ERROR and ev[0]["accion"] == "SEGUIR"


def test_backend_409_llamada_terminada_cuelga(entorno):
    iniciar(entorno)
    entorno.backend.status_turno = 409
    ev = eventos(turno_con_audio(entorno))
    assert ev[0]["respuesta"] == FRASE_TERMINADA
    assert ev[0]["accion"] == "COLGAR" and ev[0]["aviso"] == "llamada_terminada"


def test_backend_404_llamada_no_existe_cuelga(entorno):
    iniciar(entorno)
    entorno.backend.status_turno = 404
    ev = eventos(turno_con_audio(entorno))
    assert ev[0]["respuesta"] == FRASE_NO_EXISTE and ev[0]["accion"] == "COLGAR"


# ------------------------------------------------------------------------------------ problemas de audio


def test_sin_voz_no_llama_al_backend_y_a_la_segunda_pide_repetir(entorno):
    iniciar(entorno)
    entorno.whisper.texto = ""
    primera = eventos(turno_con_audio(entorno))
    assert primera[0]["aviso"] == "sin_voz" and primera[0]["respuesta"] == ""
    assert not any(x["tipo"] == "audio" for x in primera)
    segunda = eventos(turno_con_audio(entorno))
    assert segunda[0]["respuesta"] == FRASE_NO_ENTENDI
    assert entorno.backend.rutas() == ["/api/v1/interno/llamadas"]


def test_whisper_falla_pide_repetir(entorno):
    iniciar(entorno)
    entorno.whisper.texto = RuntimeError("se trabó")
    ev = eventos(turno_con_audio(entorno))
    assert ev[0]["respuesta"] == FRASE_NO_ENTENDI and ev[0]["aviso"] == "error_transcribir"


def test_audio_que_no_es_audio(entorno):
    iniciar(entorno)
    r = entorno.cliente.post(TURNO, files={"audio": ("x.wav", b"esto no es audio", "audio/wav")})
    assert eventos(r)[0]["aviso"] == "audio_no_valido"


def test_id_de_llamada_invalido(entorno):
    r = entorno.cliente.post("/api/llamadas/abc%24%25/turno", data={"texto": "hola"})
    assert r.status_code == 400
    assert entorno.backend.peticiones == []


# ------------------------------------------------------------------------------------------- terminar


def test_terminar_devuelve_resumen(entorno):
    iniciar(entorno)
    r = entorno.cliente.post(TERMINAR)
    assert r.status_code == 200
    d = r.json()
    assert d["resumen"] == "Agendó vacuna para Max el jueves 4 a las 10:00."
    assert d["duracion_segundos"] is not None
    assert entorno.backend.rutas()[-1] == f"/api/v1/interno/llamadas/{CONVERSACION}/terminar"
    assert entorno.backend.cuerpo(-1) == {}
    assert entorno.backend.peticiones[-1].headers["X-Clave-Interna"] == CLAVE
    # Se puede llamar dos veces (el backend devuelve el mismo resumen).
    assert entorno.cliente.post(TERMINAR).json()["resumen"] == d["resumen"]


def test_terminar_con_backend_caido(entorno):
    iniciar(entorno)
    entorno.backend.caido = True
    r = entorno.cliente.post(TERMINAR)
    assert r.status_code == 502
    assert "resumen" in r.json()["detail"]
