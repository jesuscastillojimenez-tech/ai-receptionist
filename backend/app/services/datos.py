"""Capa delgada de acceso a datos. Todo lo que el backend lee o escribe en Supabase pasa por aquí.

Las tablas, columnas, estados y la función `agendar_cita` son las de CONTRATOS.md sección 3, tal cual.
Las pruebas cambian la implementación con `usar(DatosFalsos())` para no tocar la red.
"""
import abc
import logging
import uuid
from typing import Optional

from app.services import reloj

logger = logging.getLogger(__name__)

CODIGOS_AGENDA = ("NEGOCIO_NO_EXISTE", "SERVICIO_NO_EXISTE", "HORARIO_OCUPADO", "CONVERSACION_NO_EXISTE")


class ErrorAgenda(Exception):
    """La función agendar_cita rechazó la cita. `codigo` es uno de CODIGOS_AGENDA (o 'DESCONOCIDO')."""

    def __init__(self, codigo: str, mensaje: str = ""):
        super().__init__(mensaje or codigo)
        self.codigo = codigo


def es_uuid(valor: object) -> bool:
    try:
        uuid.UUID(str(valor))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


class Datos(abc.ABC):
    # --- Negocio ---
    @abc.abstractmethod
    def negocio(self, negocio_id: str) -> Optional[dict]: ...

    @abc.abstractmethod
    def servicios(self, negocio_id: str) -> list[dict]:
        """Servicios activos ordenados por `orden`."""

    @abc.abstractmethod
    def servicio(self, servicio_id: str) -> Optional[dict]: ...

    @abc.abstractmethod
    def preguntas_frecuentes(self, negocio_id: str) -> list[dict]:
        """Preguntas activas ordenadas por `orden`."""

    # --- WhatsApp ---
    @abc.abstractmethod
    def cuenta_por_phone_number_id(self, phone_number_id: str) -> Optional[dict]: ...

    @abc.abstractmethod
    def cuenta_de_negocio(self, negocio_id: str) -> Optional[dict]: ...

    @abc.abstractmethod
    def registrar_mensaje_procesado(self, wa_message_id: str, negocio_id: str) -> bool:
        """True la primera vez; False si ya se había procesado (reintento de Meta)."""

    # --- Conversaciones y mensajes ---
    @abc.abstractmethod
    def conversacion(self, conversacion_id: str) -> Optional[dict]: ...

    @abc.abstractmethod
    def conversacion_whatsapp(self, negocio_id: str, contacto: str) -> Optional[dict]: ...

    @abc.abstractmethod
    def conversacion_whatsapp_por_telefono(self, negocio_id: str, telefono: str) -> Optional[dict]:
        """La plática de WhatsApp más reciente de un teléfono de 10 dígitos."""

    @abc.abstractmethod
    def crear_conversacion(self, fila: dict) -> dict: ...

    @abc.abstractmethod
    def actualizar_conversacion(self, conversacion_id: str, cambios: dict) -> Optional[dict]: ...

    @abc.abstractmethod
    def guardar_mensaje(self, fila: dict) -> dict: ...

    @abc.abstractmethod
    def mensajes(self, conversacion_id: str, limite: int = 30) -> list[dict]:
        """Los últimos `limite` mensajes, del más viejo al más nuevo."""

    # --- Citas ---
    @abc.abstractmethod
    def citas_agendadas_entre(self, negocio_id: str, desde: str, hasta: str) -> list[dict]:
        """Citas AGENDADA que se enciman con [desde, hasta)."""

    @abc.abstractmethod
    def citas_proximas_por_telefono(self, negocio_id: str, telefono: str, desde: str) -> list[dict]: ...

    @abc.abstractmethod
    def cita(self, cita_id: str) -> Optional[dict]: ...

    @abc.abstractmethod
    def cita_por_folio(self, negocio_id: str, folio: str) -> Optional[dict]: ...

    @abc.abstractmethod
    def citas_de_conversacion(self, conversacion_id: str) -> list[dict]: ...

    @abc.abstractmethod
    def citas_sin_recordatorio(self, desde: str, hasta: str) -> list[dict]:
        """Citas AGENDADA sin recordatorio cuyo inicio cae en [desde, hasta] (todos los negocios)."""

    @abc.abstractmethod
    def actualizar_cita(self, cita_id: str, cambios: dict) -> Optional[dict]: ...

    @abc.abstractmethod
    def agendar_cita(self, *, negocio_id: str, servicio_clave: str, inicio: str, nombre_dueno: str, telefono: str,
                     mascota: str, especie: str, motivo: str, origen: str, conversacion_id: Optional[str]) -> dict:
        """RPC `agendar_cita`. Lanza ErrorAgenda con el código de la función."""

    # --- Urgencias, pendientes y uso de IA ---
    @abc.abstractmethod
    def crear_urgencia(self, fila: dict) -> dict: ...

    @abc.abstractmethod
    def crear_pendiente(self, fila: dict) -> dict: ...

    @abc.abstractmethod
    def registrar_uso_ia(self, fila: dict) -> None: ...

    @abc.abstractmethod
    def uso_ia_desde(self, negocio_id: str, desde: str) -> tuple[int, float]:
        """(número de llamadas, costo estimado en USD) desde `desde`."""

    # --- Panel ---
    @abc.abstractmethod
    def usuario_de_token(self, token: str) -> Optional[str]:
        """user_id de Supabase Auth si el access_token es válido."""

    @abc.abstractmethod
    def perfil_de_usuario(self, user_id: str) -> Optional[dict]: ...


def _primera(res) -> Optional[dict]:
    data = getattr(res, "data", None)
    if isinstance(data, list):
        return data[0] if data else None
    return data or None


class DatosSupabase(Datos):
    """Implementación real con el cliente de Supabase (llave secreta, un cliente por hilo)."""

    @property
    def _sb(self):
        from app.services.database import supabase
        return supabase

    def _tabla(self, nombre: str):
        return self._sb.table(nombre)

    # --- Negocio ---
    def negocio(self, negocio_id):
        if not es_uuid(negocio_id):
            return None
        return _primera(self._tabla("negocios").select("*").eq("id", negocio_id).limit(1).execute())

    def servicios(self, negocio_id):
        res = self._tabla("servicios").select("*").eq("negocio_id", negocio_id).eq("activo", True).execute()
        return sorted(res.data or [], key=lambda s: (s.get("orden") or 0, s.get("nombre") or ""))

    def servicio(self, servicio_id):
        if not es_uuid(servicio_id):
            return None
        return _primera(self._tabla("servicios").select("*").eq("id", servicio_id).limit(1).execute())

    def preguntas_frecuentes(self, negocio_id):
        res = self._tabla("preguntas_frecuentes").select("*").eq("negocio_id", negocio_id).eq("activa", True).execute()
        return sorted(res.data or [], key=lambda p: (p.get("orden") or 0, p.get("pregunta") or ""))

    # --- WhatsApp ---
    def cuenta_por_phone_number_id(self, phone_number_id):
        return _primera(self._tabla("whatsapp_cuentas").select("*").eq("phone_number_id", phone_number_id)
                        .limit(1).execute())

    def cuenta_de_negocio(self, negocio_id):
        res = self._tabla("whatsapp_cuentas").select("*").eq("negocio_id", negocio_id).execute()
        filas = sorted(res.data or [], key=lambda c: not c.get("activo"))  # Primero la activa
        return filas[0] if filas else None

    def registrar_mensaje_procesado(self, wa_message_id, negocio_id):
        res = (
            self._tabla("whatsapp_mensajes_procesados")
            .upsert({"wa_message_id": wa_message_id, "negocio_id": negocio_id},
                    on_conflict="wa_message_id", ignore_duplicates=True)
            .execute()
        )
        return bool(res.data)

    # --- Conversaciones y mensajes ---
    def conversacion(self, conversacion_id):
        if not es_uuid(conversacion_id):
            return None
        return _primera(self._tabla("conversaciones").select("*").eq("id", conversacion_id).limit(1).execute())

    def conversacion_whatsapp(self, negocio_id, contacto):
        return _primera(self._tabla("conversaciones").select("*").eq("negocio_id", negocio_id)
                        .eq("canal", "whatsapp").eq("contacto", contacto).limit(1).execute())

    def conversacion_whatsapp_por_telefono(self, negocio_id, telefono):
        return _primera(self._tabla("conversaciones").select("*").eq("negocio_id", negocio_id)
                        .eq("canal", "whatsapp").eq("telefono", telefono)
                        .order("ultimo_mensaje_en", desc=True).limit(1).execute())

    def crear_conversacion(self, fila):
        return _primera(self._tabla("conversaciones").insert(fila).execute())

    def actualizar_conversacion(self, conversacion_id, cambios):
        return _primera(self._tabla("conversaciones").update(cambios).eq("id", conversacion_id).execute())

    def guardar_mensaje(self, fila):
        return _primera(self._tabla("mensajes").insert(fila).execute())

    def mensajes(self, conversacion_id, limite=30):
        res = (self._tabla("mensajes").select("*").eq("conversacion_id", conversacion_id)
               .order("created_at", desc=True).limit(limite).execute())
        return list(reversed(res.data or []))

    # --- Citas ---
    def citas_agendadas_entre(self, negocio_id, desde, hasta):
        res = (self._tabla("citas").select("*").eq("negocio_id", negocio_id).eq("estado", "AGENDADA")
               .lt("inicio", hasta).gt("fin", desde).execute())
        return res.data or []

    def citas_proximas_por_telefono(self, negocio_id, telefono, desde):
        res = (self._tabla("citas").select("*").eq("negocio_id", negocio_id).eq("telefono", telefono)
               .eq("estado", "AGENDADA").gte("inicio", desde).order("inicio").execute())
        return res.data or []

    def cita(self, cita_id):
        if not es_uuid(cita_id):
            return None
        return _primera(self._tabla("citas").select("*").eq("id", cita_id).limit(1).execute())

    def cita_por_folio(self, negocio_id, folio):
        return _primera(self._tabla("citas").select("*").eq("negocio_id", negocio_id).eq("folio", folio)
                        .limit(1).execute())

    def citas_de_conversacion(self, conversacion_id):
        res = self._tabla("citas").select("*").eq("conversacion_id", conversacion_id).order("created_at").execute()
        return res.data or []

    def citas_sin_recordatorio(self, desde, hasta):
        res = (self._tabla("citas").select("*").eq("estado", "AGENDADA").is_("recordatorio_enviado_en", "null")
               .gte("inicio", desde).lte("inicio", hasta).execute())
        return res.data or []

    def actualizar_cita(self, cita_id, cambios):
        return _primera(self._tabla("citas").update(cambios).eq("id", cita_id).execute())

    def agendar_cita(self, *, negocio_id, servicio_clave, inicio, nombre_dueno, telefono, mascota, especie, motivo,
                     origen, conversacion_id):
        params = {
            "p_negocio_id": negocio_id, "p_servicio_clave": servicio_clave, "p_inicio": inicio,
            "p_nombre_dueno": nombre_dueno, "p_telefono": telefono, "p_mascota": mascota, "p_especie": especie,
            "p_motivo": motivo, "p_origen": origen, "p_conversacion_id": conversacion_id,
        }
        try:
            res = self._sb.rpc("agendar_cita", params).execute()
        except Exception as e:  # postgrest.exceptions.APIError trae el texto del raise exception
            texto = " ".join(str(getattr(e, attr, "") or "") for attr in ("message", "details", "hint")) or str(e)
            texto = f"{texto} {e}"
            codigo = next((c for c in CODIGOS_AGENDA if c in texto), "DESCONOCIDO")
            if codigo == "DESCONOCIDO":
                logger.exception("agendar_cita falló sin un código conocido")
            raise ErrorAgenda(codigo, texto) from e
        fila = _primera(res)
        if not fila:
            raise ErrorAgenda("DESCONOCIDO", "agendar_cita no devolvió la cita")
        return fila

    # --- Urgencias, pendientes y uso de IA ---
    def crear_urgencia(self, fila):
        return _primera(self._tabla("urgencias").insert(fila).execute())

    def crear_pendiente(self, fila):
        return _primera(self._tabla("pendientes").insert(fila).execute())

    def registrar_uso_ia(self, fila):
        self._tabla("uso_ia").insert(fila).execute()

    def uso_ia_desde(self, negocio_id, desde):
        res = self._tabla("uso_ia").select("costo_usd").eq("negocio_id", negocio_id).gte("created_at", desde).execute()
        filas = res.data or []
        return len(filas), round(sum(float(f.get("costo_usd") or 0) for f in filas), 6)

    # --- Panel ---
    def usuario_de_token(self, token):
        try:
            res = self._sb.auth.get_user(token)
        except Exception:
            logger.info("Token del panel rechazado por Supabase")
            return None
        usuario = getattr(res, "user", None)
        return str(usuario.id) if usuario and getattr(usuario, "id", None) else None

    def perfil_de_usuario(self, user_id):
        return _primera(self._tabla("perfiles_usuarios").select("*").eq("user_id", user_id).limit(1).execute())


_actual: Optional[Datos] = None


def bd() -> Datos:
    global _actual
    if _actual is None:
        _actual = DatosSupabase()
    return _actual


def usar(datos: Optional[Datos]) -> None:
    """Cambia la implementación (las pruebas usan una en memoria)."""
    global _actual
    _actual = datos


def ahora_iso() -> str:
    return reloj.iso(reloj.ahora())
