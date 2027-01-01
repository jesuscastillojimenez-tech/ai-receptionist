"""Recordatorios (CONTRATOS.md 6.4): qué citas se recuerdan y cómo."""
from datetime import timedelta

import pytest

from app.core.config import settings
from app.services import conversaciones, recordatorios
from tests.ayudas import NUMERO_ENVIO, WA_ID
from tests.conftest import AHORA
from tests.falsos import NEGOCIO_DEMO


def cita(horas_para_la_cita: float, horas_desde_que_se_agendo: float, **extra) -> dict:
    inicio = AHORA + timedelta(hours=horas_para_la_cita)
    fila = {"id": f"cita-{horas_para_la_cita}-{horas_desde_que_se_agendo}", "negocio_id": NEGOCIO_DEMO,
            "folio": "C-0001", "estado": "AGENDADA", "recordatorio_enviado_en": None, "inicio": inicio.isoformat(),
            "created_at": (AHORA - timedelta(hours=horas_desde_que_se_agendo)).isoformat()}
    fila.update(extra)
    return fila


@pytest.mark.parametrize("fila, elegida", [
    (cita(20, 48), True),                       # Mañana, agendada hace 2 días
    (cita(2, 30), True),                        # Justo 2 horas antes (borde)
    (cita(24, 1), True),                        # Justo 24 horas antes y agendada con 25 h de anticipación
    (cita(1.5, 48), False),                     # Faltan menos de 2 horas
    (cita(25, 48), False),                      # Faltan más de 24 horas
    (cita(20, 3), False),                       # Se agendó con solo 23 horas de anticipación
    (cita(20, 4), False),                       # Exactamente 24 h de anticipación: no es "más de 24"
    (cita(20, 48, estado="CANCELADA"), False),
    (cita(20, 48, recordatorio_enviado_en=AHORA.isoformat()), False),
])
def test_seleccion_de_citas_para_recordatorio(fila, elegida):
    assert (recordatorios.seleccionar([fila], AHORA) == [fila]) is elegida


def agendar_en_datos(datos, horas_para_la_cita=20, creada_hace_horas=48, telefono="5512345678"):
    servicio = datos.filas("servicios", clave="consulta")[0]
    inicio = AHORA + timedelta(hours=horas_para_la_cita)
    return datos.insertar("citas", {
        "negocio_id": NEGOCIO_DEMO, "folio": f"C-{len(datos.filas('citas')) + 1:04d}", "servicio_id": servicio["id"],
        "inicio": inicio.isoformat(), "fin": (inicio + timedelta(minutes=30)).isoformat(), "nombre_dueno": "Ana",
        "mascota": "Max", "especie": "perro", "telefono": telefono, "origen": "whatsapp",
        "created_at": (AHORA - timedelta(hours=creada_hace_horas)).isoformat()})


def test_revisar_manda_texto_si_la_ventana_esta_abierta(datos, meta):
    conv = conversaciones.de_whatsapp(NEGOCIO_DEMO, WA_ID, "Ana")
    conversaciones.guardar(conv, "cliente", "Gracias")  # Escribió hoy
    c = agendar_en_datos(datos)
    agendar_en_datos(datos, horas_para_la_cita=60)  # Todavía no toca
    assert recordatorios.revisar() == 1
    textos = meta.textos_a(NUMERO_ENVIO)
    assert len(textos) == 1 and "Max" in textos[0] and "Miércoles 2 de diciembre a las 06:00" in textos[0]
    assert datos.cita(c["id"])["recordatorio_enviado_en"]
    assert datos.mensajes_de(conv["id"], "asistente")[-1]["texto"] == textos[0]
    assert recordatorios.revisar() == 0  # No se repite


def test_revisar_sin_ventana_ni_plantilla_no_manda_nada(datos, meta, caplog):
    conv = conversaciones.de_whatsapp(NEGOCIO_DEMO, WA_ID, "Ana")
    conversaciones.guardar(conv, "cliente", "Hola")
    datos.actualizar_conversacion(conv["id"], {"ultimo_mensaje_cliente_en": (AHORA - timedelta(days=3)).isoformat()})
    c = agendar_en_datos(datos)
    assert recordatorios.revisar() == 0
    assert meta.enviados == [] and datos.cita(c["id"])["recordatorio_enviado_en"] is None
    assert "no hay plantilla" in caplog.text


def test_revisar_con_plantilla_y_sin_platica(datos, meta, monkeypatch):
    monkeypatch.setattr(settings, "WHATSAPP_PLANTILLA_RECORDATORIO", "recordatorio_cita")
    agendar_en_datos(datos, telefono="5587654321")  # Agendó por llamada: no hay plática de WhatsApp
    assert recordatorios.revisar() == 1
    enviado = meta.enviados[0]
    assert enviado["type"] == "template" and enviado["to"] == "525587654321"


def test_revisar_respeta_el_bot_apagado(datos, meta):
    datos.t["negocios"][0]["bot_activo"] = False
    conv = conversaciones.de_whatsapp(NEGOCIO_DEMO, WA_ID, "Ana")
    conversaciones.guardar(conv, "cliente", "Hola")
    agendar_en_datos(datos)
    assert recordatorios.revisar() == 0 and meta.enviados == []
