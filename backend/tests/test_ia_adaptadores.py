"""Adaptadores de Gemini y Claude con clientes falsos de sus SDK (sin red)."""
from types import SimpleNamespace

import pytest
from google.genai import types

from app.core.config import settings
from app.services import ia
from app.services.ia import ErrorIA, Herramienta, PeticionIA
from app.services.ia.claude import ProveedorClaude
from app.services.ia.gemini import ProveedorGemini

HERRAMIENTA = Herramienta("consultar_disponibilidad", "Horarios libres",
                          {"type": "object", "properties": {"fecha": {"type": "string"}}, "required": ["fecha"]})


def peticion(**extra):
    usos, llamadas = [], []

    def ejecutar(nombre, args):
        llamadas.append((nombre, args))
        return "Horarios libres: 10:00, 10:30.", False

    p = PeticionIA(sistema="Eres Lucía.", mensajes=[{"rol": "usuario", "texto": "¿Hay lugar mañana?"}],
                   herramientas=[HERRAMIENTA], ejecutar=ejecutar, anotar_uso=usos.append,
                   nota="Dato del sistema: hoy es martes.", para="whatsapp", **extra)
    return p, usos, llamadas


# --- Gemini ---

def respuesta_gemini(partes, prompt=100, cache=20, salida=10):
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=partes))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=prompt, cached_content_token_count=cache, candidates_token_count=salida,
            thoughts_token_count=5),
    )


class ModelosFalsos:
    def __init__(self, respuestas, fallan=()):
        self.respuestas = list(respuestas)
        self.fallan = set(fallan)
        self.llamadas = []

    def generate_content(self, model, contents, config):
        self.llamadas.append({"model": model, "contents": list(contents), "config": config})
        if model in self.fallan:
            raise RuntimeError("429 RESOURCE_EXHAUSTED")
        return self.respuestas.pop(0)


def test_gemini_usa_herramientas_y_anota_el_uso():
    llamada = types.Part(function_call=types.FunctionCall(id="fc1", name="consultar_disponibilidad",
                                                          args={"fecha": "2026-12-02"}))
    modelos = ModelosFalsos([respuesta_gemini([llamada]),
                             respuesta_gemini([types.Part.from_text(text="Tengo a las 10:00.")])])
    proveedor = ProveedorGemini("llave", ["gemini-3.8-flash"], cliente=SimpleNamespace(models=modelos))
    p, usos, llamadas = peticion()
    assert proveedor.responder(p) == "Tengo a las 10:00."
    assert llamadas == [("consultar_disponibilidad", {"fecha": "2026-12-02"})]

    primera, segunda = modelos.llamadas
    assert primera["config"].system_instruction == "Eres Lucía."
    assert primera["config"].automatic_function_calling.disable is True
    declaracion = primera["config"].tools[0].function_declarations[0]
    assert declaracion.name == "consultar_disponibilidad" and declaracion.parameters_json_schema["required"] == ["fecha"]
    assert [part.text for part in primera["contents"][0].parts] == ["¿Hay lugar mañana?", "Dato del sistema: hoy es martes."]
    respuesta = segunda["contents"][-1].parts[0].function_response
    assert respuesta.id == "fc1" and respuesta.name == "consultar_disponibilidad"
    assert respuesta.response == {"resultado": "Horarios libres: 10:00, 10:30."}
    assert segunda["contents"][-2].parts[0].function_call.name == "consultar_disponibilidad"  # Se devuelve tal cual

    assert len(usos) == 2
    assert (usos[0].proveedor, usos[0].modelo, usos[0].tokens_entrada, usos[0].tokens_cache, usos[0].tokens_salida) == \
        ("gemini", "gemini-3.8-flash", 80, 20, 15)
    assert usos[0].costo_usd > 0


def test_gemini_pasa_al_siguiente_modelo_si_uno_falla():
    modelos = ModelosFalsos([respuesta_gemini([types.Part.from_text(text="Hola")])], fallan={"gemini-3.8-flash"})
    proveedor = ProveedorGemini("llave", ["gemini-3.8-flash", "gemini-3.5-flash-lite"],
                                cliente=SimpleNamespace(models=modelos))
    p, usos, _ = peticion()
    assert proveedor.responder(p) == "Hola"
    assert [c["model"] for c in modelos.llamadas] == ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
    assert proveedor.modelo == "gemini-3.5-flash-lite" and usos[0].modelo == "gemini-3.5-flash-lite"
    # El que falló se deja al final de la fila un rato
    modelos.respuestas.append(respuesta_gemini([types.Part.from_text(text="Otra vez")]))
    proveedor.responder(peticion()[0])
    assert modelos.llamadas[-1]["model"] == "gemini-3.5-flash-lite"


def test_gemini_si_todos_fallan_lanza_error_y_sin_llave_tambien():
    modelos = ModelosFalsos([], fallan={"a", "b"})
    with pytest.raises(ErrorIA):
        ProveedorGemini("llave", ["a", "b"], cliente=SimpleNamespace(models=modelos)).responder(peticion()[0])
    with pytest.raises(ErrorIA):
        ProveedorGemini("", ["a"]).responder(peticion()[0])


def test_gemini_transcribe_audio():
    modelos = ModelosFalsos([respuesta_gemini([types.Part.from_text(text="Quiero una cita para mañana")]),
                             respuesta_gemini([types.Part.from_text(text="(no se entiende)")])])
    proveedor = ProveedorGemini("llave", ["gemini-3.8-flash"], cliente=SimpleNamespace(models=modelos))
    usos = []
    assert proveedor.puede_oir
    assert proveedor.transcribir(b"OggS", "audio/ogg", usos.append) == "Quiero una cita para mañana"
    audio = modelos.llamadas[0]["contents"][0].parts[1]
    assert audio.inline_data.mime_type == "audio/ogg" and audio.inline_data.data == b"OggS"
    assert proveedor.transcribir(b"OggS", "audio/ogg", usos.append) is None
    assert len(usos) == 2


# --- Claude ---

def uso_claude(entrada=50, escritura=1000, lectura=0, salida=40):
    return SimpleNamespace(input_tokens=entrada, cache_creation_input_tokens=escritura,
                           cache_read_input_tokens=lectura, output_tokens=salida)


class MensajesFalsos:
    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = []

    def create(self, **kwargs):
        self.llamadas.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.respuestas.pop(0)


def test_claude_usa_herramientas_con_cache_y_esfuerzo_bajo():
    contenido = [SimpleNamespace(type="thinking", thinking="", signature="firma"),
                 SimpleNamespace(type="text", text="Permítame reviso."),
                 SimpleNamespace(type="tool_use", id="toolu_1", name="consultar_disponibilidad",
                                 input={"fecha": "2026-12-02"})]
    mensajes = MensajesFalsos([
        SimpleNamespace(stop_reason="tool_use", content=contenido, usage=uso_claude()),
        SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="Tengo a las 10:00.")],
                        usage=uso_claude(escritura=0, lectura=1000)),
    ])
    proveedor = ProveedorClaude("llave", "claude-haiku-5-5", cliente=SimpleNamespace(messages=mensajes))
    p, usos, llamadas = peticion()
    assert proveedor.responder(p) == "Tengo a las 10:00."
    assert llamadas == [("consultar_disponibilidad", {"fecha": "2026-12-02"})]

    primera, segunda = mensajes.llamadas
    assert primera["model"] == "claude-haiku-5-5"
    assert primera["system"] == [{"type": "text", "text": "Eres Lucía.", "cache_control": {"type": "ephemeral"}}]
    assert primera["output_config"] == {"effort": "low"}
    assert "temperature" not in primera and "thinking" not in primera
    assert primera["tools"][0]["input_schema"]["additionalProperties"] is False
    assert primera["messages"][0] == {"role": "user", "content": [
        {"type": "text", "text": "¿Hay lugar mañana?"}, {"type": "text", "text": "Dato del sistema: hoy es martes."}]}
    # El turno del asistente se devuelve completo (con su razonamiento) y los resultados van juntos
    assert segunda["messages"][1] == {"role": "assistant", "content": contenido}
    assert segunda["messages"][2] == {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "toolu_1", "content": "Horarios libres: 10:00, 10:30.", "is_error": False}]}

    assert (usos[0].tokens_entrada, usos[0].tokens_cache, usos[0].tokens_salida) == (1050, 0, 40)
    assert usos[1].tokens_cache == 1000
    assert usos[0].costo_usd == pytest.approx((50 * 0.10 + 1000 * 0.125 + 40 * 0.50) / 1_000_000)


def test_claude_rechazo_y_errores_del_sdk():
    import anthropic
    import httpx2

    rechazo = MensajesFalsos([SimpleNamespace(stop_reason="refusal", content=[], usage=uso_claude())])
    with pytest.raises(ErrorIA):
        ProveedorClaude("llave", "claude-haiku-5-5", cliente=SimpleNamespace(messages=rechazo)).responder(peticion()[0])

    class SinConexion:
        def create(self, **kwargs):
            raise anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))

    with pytest.raises(ErrorIA):
        ProveedorClaude("llave", "claude-haiku-5-5", cliente=SimpleNamespace(messages=SinConexion())).responder(
            peticion()[0])


def test_claude_no_oye_audios():
    proveedor = ProveedorClaude("llave", "claude-haiku-5-5", cliente=object())
    assert not proveedor.puede_oir and proveedor.transcribir(b"x", "audio/ogg", lambda u: None) is None


def test_se_elige_el_proveedor_por_variable(monkeypatch):
    ia.usar(None)
    monkeypatch.setattr(settings, "IA_PROVEEDOR", "claude")
    assert ia.proveedor().nombre == "claude" and ia.proveedor().modelo == settings.CLAUDE_MODELO
    monkeypatch.setattr(settings, "IA_PROVEEDOR", "gemini")
    assert ia.proveedor().nombre == "gemini" and ia.proveedor().modelo == settings.lista_modelos[0]
    monkeypatch.setattr(settings, "IA_PROVEEDOR", "cualquier-cosa")
    assert ia.proveedor().nombre == "gemini"  # Default
    ia.usar(None)
