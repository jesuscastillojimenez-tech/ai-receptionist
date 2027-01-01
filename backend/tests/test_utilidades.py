"""Lógica pura: números de México, horarios libres, detector de urgencias, textos y costos."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.services import horarios, urgencias
from app.services.ia import costos
from app.services.telefonos import numero_de_telefono_10, numero_para_enviar, telefono_10
from app.services.texto import fecha_larga, formato_precio, limpiar_para_voz, partir_en_burbujas
from tests.falsos import HORARIO_DEMO

CDMX = ZoneInfo("America/Mexico_City")
MARTES = date(2026, 12, 1)
SABADO = date(2026, 12, 5)
DOMINGO = date(2026, 12, 6)


# --- Números de México (CONTRATOS.md 6.5) ---

@pytest.mark.parametrize("wa_id, para", [
    ("5215512345678", "525512345678"),   # Celular de México: se quita el 1
    ("525512345678", "525512345678"),    # Ya viene sin el 1
    ("15550001111", "15550001111"),      # Otro país: igual
])
def test_conversion_521_a_52_para_enviar(wa_id, para):
    assert numero_para_enviar(wa_id) == para


@pytest.mark.parametrize("texto, diez", [
    ("5215512345678", "5512345678"),
    ("525512345678", "5512345678"),
    ("5512345678", "5512345678"),
    ("55 1234 5678", "5512345678"),
    ("+52 1 55-1234-5678", "5512345678"),
    ("12345", None),
    ("15550001111", None),
])
def test_telefono_a_10_digitos(texto, diez):
    assert telefono_10(texto) == diez


def test_numero_de_telefono_10():
    assert numero_de_telefono_10("5511112222") == "525511112222"
    assert numero_de_telefono_10("") is None


# --- Horarios libres ---

def libres(dia, minutos=30, ocupados=(), ahora=datetime(2026, 11, 30, 8, 0, tzinfo=CDMX)):
    return horarios.horarios_libres(dia, HORARIO_DEMO, minutos, list(ocupados), ahora, CDMX)


def test_dia_cerrado_no_tiene_horarios():
    assert libres(DOMINGO) == []
    assert libres(MARTES, ocupados=()) and horarios.horarios_libres(MARTES, {}, 30, [], datetime(2026, 11, 30, tzinfo=CDMX), CDMX) == []


def test_pasos_de_30_minutos_y_borde_del_cierre():
    todos = libres(MARTES)
    assert todos[0] == "09:00" and todos[1] == "09:30"
    assert todos[-1] == "19:30"                     # Consulta de 30 min termina justo a las 20:00
    assert libres(MARTES, minutos=60)[-1] == "19:00"  # Estética de 60 min
    assert libres(MARTES, minutos=20)[-1] == "19:30"  # Vacuna de 20 min: sigue en pasos de 30
    assert libres(SABADO)[-1] == "14:30"             # Sábado cierra a las 15:00


def test_anticipacion_de_30_minutos():
    # A las 10:00 la primera hora que se ofrece es 10:30 (justo 30 min: sí se ofrece)
    assert libres(MARTES, ahora=datetime(2026, 12, 1, 10, 0, tzinfo=CDMX))[0] == "10:30"
    # A las 10:01 ya no alcanza para las 10:30
    assert libres(MARTES, ahora=datetime(2026, 12, 1, 10, 1, tzinfo=CDMX))[0] == "11:00"
    # Ya cerró: nada
    assert libres(MARTES, ahora=datetime(2026, 12, 1, 19, 45, tzinfo=CDMX)) == []
    # La anticipación se compara en horas reales aunque el "ahora" venga en UTC
    utc = datetime(2026, 12, 1, 16, 0, tzinfo=ZoneInfo("UTC"))  # = 10:00 en CDMX
    assert libres(MARTES, ahora=utc)[0] == "10:30"


def test_no_ofrece_horas_que_chocan_con_citas():
    cita = (datetime(2026, 12, 1, 10, 0, tzinfo=CDMX), datetime(2026, 12, 1, 11, 0, tzinfo=CDMX))
    todos = libres(MARTES, ocupados=[cita])
    assert "10:00" not in todos and "10:30" not in todos
    assert "09:30" in todos   # Termina 10:00 justo cuando empieza la otra: no choca
    assert "11:00" in todos
    # Un servicio de 60 min a las 09:30 sí choca (09:30-10:30)
    assert "09:30" not in libres(MARTES, minutos=60, ocupados=[cita])


def test_describir_horario():
    texto = horarios.describir_horario(HORARIO_DEMO)
    assert "- Lunes: de 09:00 a 20:00" in texto
    assert "- Domingo: no hay citas" in texto


# --- Horario con descanso (CONTRATOS.md 8.2) ---

CON_DESCANSO = {**HORARIO_DEMO, "martes": [["09:00", "14:00"], ["16:00", "20:00"]]}


def test_horario_con_descanso_no_ofrece_la_hora_de_comer():
    todos = horarios.horarios_libres(MARTES, CON_DESCANSO, 30, [], datetime(2026, 11, 30, 8, 0, tzinfo=CDMX), CDMX)
    assert "13:30" in todos and "16:00" in todos and "19:30" in todos
    assert not {"14:00", "14:30", "15:00", "15:30"} & set(todos)
    # Un servicio de 60 min no puede empezar a las 13:30 porque se cruzaría con el descanso
    largos = horarios.horarios_libres(MARTES, CON_DESCANSO, 60, [], datetime(2026, 11, 30, 8, 0, tzinfo=CDMX), CDMX)
    assert "13:00" in largos and "13:30" not in largos


def test_horario_con_descanso_abierto_y_descripcion():
    assert horarios.esta_abierto(CON_DESCANSO, datetime(2026, 12, 1, 12, 0, tzinfo=CDMX), CDMX)
    assert not horarios.esta_abierto(CON_DESCANSO, datetime(2026, 12, 1, 15, 0, tzinfo=CDMX), CDMX)
    assert horarios.esta_abierto(CON_DESCANSO, datetime(2026, 12, 1, 16, 0, tzinfo=CDMX), CDMX)
    assert "- Martes: de 09:00 a 14:00 y de 16:00 a 20:00" in horarios.describir_horario(CON_DESCANSO)


@pytest.mark.parametrize("valor, esperado", [
    (["09:00", "20:00"], [("09:00", "20:00")]),
    ([["16:00", "20:00"], ["09:00", "14:00"]], [("09:00", "14:00"), ("16:00", "20:00")]),  # se ordenan
    ([["09:00", "15:00"], ["14:00", "18:00"]], [("09:00", "18:00")]),  # se enciman: se juntan
    ([["09:00", "08:00"], ["xx", "10:00"], ["10:00", "12:00"]], [("10:00", "12:00")]),  # lo inválido se ignora
    (None, []), ([], []), ("09:00-20:00", []),
])
def test_rangos_crudos(valor, esperado):
    assert [(a.strftime("%H:%M"), c.strftime("%H:%M")) for a, c in horarios.rangos_crudos(valor)] == esperado


# --- Detector de urgencias (sin IA) ---

@pytest.mark.parametrize("texto", [
    "Mi perro no respira bien", "le cuesta respirar", "tiene las encías moradas", "Está convulsionando",
    "lo atropellaron hace rato", "sangra mucho de la pata", "no para de sangrar", "creo que se envenenó",
    "comió raticida", "Mi perrita comió chocolate", "se comió un chocolate entero", "no puede orinar",
    "tiene el abdomen hinchado y duro", "vomita sangre", "se desmayó", "no se levanta", "le dio un golpe de calor",
    "SE TRAGÓ UN CALCETÍN", "mi gato tragó una aguja",
])
def test_detecta_urgencias(texto):
    assert urgencias.es_urgencia(texto)


@pytest.mark.parametrize("texto", [
    "¿Cuánto cuesta la consulta?", "Quiero vacunar a mi perro mañana", "¿Atienden urgencias?",
    "¿Cuánto cuesta la consulta de urgencia?", "Mi gato está bien, solo quiero baño y corte", "", None,
])
def test_no_confunde_preguntas_normales(texto):
    assert not urgencias.es_urgencia(texto)


# --- Textos ---

def test_formato_de_precio_y_fecha():
    assert formato_precio(450) == "$450"
    assert formato_precio("1250.00") == "$1,250"
    assert formato_precio(99.5) == "$99.50"
    assert fecha_larga(date(2026, 12, 3)) == "jueves 3 de diciembre"


def test_limpiar_para_voz():
    texto = limpiar_para_voz("**Claro** 😊\n- Consulta: $450\n- Vacuna: $380\n¿Le aparto una?")
    assert "*" not in texto and "😊" not in texto and "\n" not in texto and "- " not in texto
    assert "450 pesos" in texto and "380 pesos" in texto
    assert texto.endswith("¿Le aparto una?")


def test_burbujas():
    assert partir_en_burbujas("Hola") == ["Hola"]
    assert partir_en_burbujas("") == []
    largo = "\n\n".join(["Uno.", "x" * 200, "y" * 200, "z" * 50, "¿Algo más?"])
    burbujas = partir_en_burbujas(largo)
    assert len(burbujas) == 3 and burbujas[0] == "Uno." and burbujas[-1] == "¿Algo más?"


# --- Costos estimados ---

def test_costos_estimados():
    # Claude Haiku 5.5: 1M de entrada = $0.10, 1M de salida = $0.50, leer caché = 0.1x, escribirla = 1.25x
    assert costos.estimar("claude-haiku-5-5", 1_000_000, 0, 0) == pytest.approx(0.10)
    assert costos.estimar("claude-haiku-5-5", 0, 1_000_000, 0) == pytest.approx(0.01)
    assert costos.estimar("claude-haiku-5-5", 0, 0, 1_000_000) == pytest.approx(0.50)
    assert costos.estimar("claude-haiku-5-5", 0, 0, 0, escritura_cache=1_000_000) == pytest.approx(0.125)
    # Modelos de Gemini desconocidos se estiman por familia
    assert costos.precios_de("gemini-3.5-flash-lite") == costos.PRECIOS["gemini-flash-lite"]
    assert costos.precios_de("gemini-3.8-flash") == costos.PRECIOS["gemini-flash"]
    assert costos.estimar("gemini-3.8-flash", 1000, 0, 100) > 0


def test_horarios_cruzan_bien_la_medianoche_utc():
    # 19:30 en CDMX son 01:30 UTC del día siguiente: debe contar como el mismo día local
    ahora = datetime(2026, 12, 1, 8, 0, tzinfo=CDMX)
    cita = (datetime(2026, 12, 2, 1, 30, tzinfo=ZoneInfo("UTC")), datetime(2026, 12, 2, 2, 0, tzinfo=ZoneInfo("UTC")))
    assert "19:30" not in horarios.horarios_libres(MARTES, HORARIO_DEMO, 30, [cita], ahora, CDMX)
    assert timedelta(minutes=horarios.PASO_MINUTOS) == timedelta(minutes=30)
