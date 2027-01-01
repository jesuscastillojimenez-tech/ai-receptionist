"""Limpieza del texto antes de Kokoro."""

from __future__ import annotations

import pytest

from app.texto_voz import hora_a_palabras, limpiar_para_voz, numero_a_palabras, partir_frases


def test_quita_emojis():
    assert limpiar_para_voz("Claro 😊. Lo esperamos 🐶👍🏽 ✅") == "Claro. Lo esperamos"


def test_quita_markdown_y_vinetas():
    texto = "## Precios\n- **Consulta**: $450\n* _Vacuna_ triple\n1. Baño\n> Nota `importante`"
    assert limpiar_para_voz(texto) == "Precios. Consulta: 450 pesos. Vacuna triple. Baño. Nota importante"


def test_quita_ligas():
    assert limpiar_para_voz("Vea [el mapa](https://maps.example.com/x) aquí") == "Vea el mapa aquí"
    assert "http" not in limpiar_para_voz("Entre a https://huellitas.example.com para más")


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("a las 10:30", "a las diez y media de la mañana"),
        ("a las 10:00", "a las diez de la mañana"),
        ("a las 16:15", "a las cuatro y cuarto de la tarde"),
        ("a las 09:45", "a las nueve cuarenta y cinco de la mañana"),
        ("a las 13:00", "a la una de la tarde"),
        ("a las 1:00 pm", "a la una de la tarde"),
        ("a las 12:00", "a las doce del día"),
        ("a las 20:00 hrs", "a las ocho de la noche"),
        ("a las 8:00 de la noche", "a las ocho de la noche"),
        ("de 9:00-20:00", "de nueve de la mañana a ocho de la noche"),
    ],
)
def test_horas_se_dicen_bien(texto, esperado):
    assert limpiar_para_voz(texto) == esperado


def test_telefono_por_pares():
    esperado = "cincuenta y cinco, doce, treinta y cuatro, cincuenta y seis, setenta y ocho"
    assert limpiar_para_voz("5512345678") == esperado
    assert limpiar_para_voz("55 1234 5678") == esperado
    assert limpiar_para_voz("55-1234-5678") == esperado
    assert limpiar_para_voz("5501020304").startswith("cincuenta y cinco, cero uno, cero dos")


def test_precios_y_folios():
    assert limpiar_para_voz("Cuesta $1,200.00 MXN") == "Cuesta 1200 pesos"
    assert limpiar_para_voz("Cuesta $450.50") == "Cuesta 450 pesos con 50 centavos"
    assert limpiar_para_voz("Su folio es C-0007.") == "Su folio es C 0 0 0 7."


def test_abreviaturas():
    assert limpiar_para_voz("Dr. Pérez, Av. Reforma No. 12, 30 min") == (
        "doctor Pérez, avenida Reforma número 12, 30 minutos"
    )


def test_texto_vacio():
    assert limpiar_para_voz("") == ""
    assert limpiar_para_voz(None) == ""
    assert limpiar_para_voz("🐶 ** - ") == ""


def test_guiones_sueltos_son_pausas():
    assert limpiar_para_voz("Claro — le espero mañana - sin falta") == "Claro, le espero mañana, sin falta"
    assert limpiar_para_voz("Es un perro mestizo, de pelo corto-mediano") == "Es un perro mestizo, de pelo corto-mediano"


def test_texto_normal_no_cambia():
    frase = "Claro. ¿A qué hora le acomoda mañana?"
    assert limpiar_para_voz(frase) == frase


def test_numeros_y_horas_en_palabras():
    assert numero_a_palabras(0) == "cero"
    assert numero_a_palabras(22) == "veintidós"
    assert numero_a_palabras(45) == "cuarenta y cinco"
    assert hora_a_palabras(0, 0) == "doce de la noche"
    assert hora_a_palabras(18, 30, con_periodo=False) == "seis y media"


def test_partir_frases():
    assert partir_frases("Claro. ¿A qué hora le acomoda mañana?") == ["Claro.", "¿A qué hora le acomoda mañana?"]
    assert partir_frases("") == []
    # Después de la primera, las frases muy cortas se juntan.
    assert partir_frases("Sí. Perfecto. Listo. Le espero mañana temprano. ¿Algo más en que le pueda ayudar?") == [
        "Sí.",
        "Perfecto. Listo. Le espero mañana temprano.",
        "¿Algo más en que le pueda ayudar?",
    ]
    largo = "Tenemos consulta general, vacunas, desparasitación, baño, corte de pelo, " * 6
    assert all(len(f) <= 220 for f in partir_frases(largo.strip()))


def test_primera_frase_larga_se_corta_en_la_coma():
    frases = partir_frases("Tráigalo de inmediato, no necesita cita. Estamos en Avenida Siempre Viva 123.")
    assert frases[0] == "Tráigalo de inmediato,"
    assert " ".join(frases) == "Tráigalo de inmediato, no necesita cita. Estamos en Avenida Siempre Viva 123."
