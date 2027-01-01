"""La implementación real de la capa de datos, con un cliente de Supabase falso (sin red)."""
from types import SimpleNamespace

import pytest
from postgrest.exceptions import APIError

from app.services.datos import DatosSupabase, ErrorAgenda, es_uuid


class RPCFalso:
    def __init__(self, resultado=None, error=None):
        self.resultado, self.error, self.llamadas = resultado, error, []

    def rpc(self, nombre, params):
        self.llamadas.append((nombre, params))
        return self

    def execute(self):
        if self.error:
            raise self.error
        return SimpleNamespace(data=self.resultado)


class DatosConRPC(DatosSupabase):
    def __init__(self, sb):
        self._falso = sb

    @property
    def _sb(self):
        return self._falso


ARGS = dict(negocio_id="00000000-0000-4000-8000-000000000001", servicio_clave="vacuna",
            inicio="2026-12-02T10:00:00-06:00", nombre_dueno="Ana", telefono="5512345678", mascota="Max",
            especie="perro", motivo="", origen="whatsapp", conversacion_id=None)


def test_agendar_cita_manda_los_parametros_del_contrato():
    sb = RPCFalso(resultado={"id": "c1", "folio": "C-0001"})
    assert DatosConRPC(sb).agendar_cita(**ARGS) == {"id": "c1", "folio": "C-0001"}
    nombre, params = sb.llamadas[0]
    assert nombre == "agendar_cita"
    assert params == {"p_negocio_id": ARGS["negocio_id"], "p_servicio_clave": "vacuna", "p_inicio": ARGS["inicio"],
                      "p_nombre_dueno": "Ana", "p_telefono": "5512345678", "p_mascota": "Max", "p_especie": "perro",
                      "p_motivo": "", "p_origen": "whatsapp", "p_conversacion_id": None}
    # PostgREST también puede devolver la fila dentro de una lista
    assert DatosConRPC(RPCFalso(resultado=[{"folio": "C-0002"}])).agendar_cita(**ARGS) == {"folio": "C-0002"}


@pytest.mark.parametrize("mensaje, codigo", [
    ("HORARIO_OCUPADO: ya hay una cita a esa hora", "HORARIO_OCUPADO"),
    ("SERVICIO_NO_EXISTE", "SERVICIO_NO_EXISTE"),
    ("NEGOCIO_NO_EXISTE: 123", "NEGOCIO_NO_EXISTE"),
    ("permission denied for function agendar_cita", "DESCONOCIDO"),
])
def test_errores_de_agendar_cita(mensaje, codigo):
    error = APIError({"message": mensaje, "code": "P0001", "details": None, "hint": None})
    with pytest.raises(ErrorAgenda) as e:
        DatosConRPC(RPCFalso(error=error)).agendar_cita(**ARGS)
    assert e.value.codigo == codigo


def test_es_uuid():
    assert es_uuid("00000000-0000-4000-8000-000000000001")
    assert not es_uuid("no") and not es_uuid(None) and not es_uuid("")
    # Con un id que no es UUID ni se consulta la base
    assert DatosSupabase().negocio("no-es-uuid") is None
