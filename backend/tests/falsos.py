"""Dobles falsos para las pruebas: base de datos en memoria, Meta (Cloud API) y la IA. Nada usa la red."""
import json
import threading
import uuid
from datetime import timedelta
from typing import Callable, Optional

import httpx

from app.services import reloj
from app.services.datos import Datos, ErrorAgenda
from app.services.ia import PeticionIA, UsoIA

NEGOCIO_DEMO = "00000000-0000-4000-8000-000000000001"
NEGOCIO_OTRO = "00000000-0000-4000-8000-000000000002"
PHONE_NUMBER_ID = "100000000000001"
PHONE_NUMBER_ID_OTRO = "100000000000002"

HORARIO_DEMO = {
    "lunes": ["09:00", "20:00"], "martes": ["09:00", "20:00"], "miercoles": ["09:00", "20:00"],
    "jueves": ["09:00", "20:00"], "viernes": ["09:00", "20:00"], "sabado": ["09:00", "15:00"], "domingo": None,
}

SERVICIOS_DEMO = [
    ("consulta", "Consulta general", 450, 30),
    ("vacuna", "Vacunación", 380, 20),
    ("desparasitacion", "Desparasitación", 250, 20),
    ("estetica", "Baño y corte (estética)", 350, 60),
    ("especialidad", "Consulta con especialista", 850, 45),
    ("urgencia", "Consulta de urgencia (24 horas)", 900, 30),
]


def _ahora_iso() -> str:
    return reloj.ahora().isoformat()


class DatosFalsos(Datos):
    """Las tablas de CONTRATOS.md sección 3 en memoria, con los triggers y la función agendar_cita."""

    def __init__(self):
        self.t: dict[str, list[dict]] = {n: [] for n in (
            "negocios", "servicios", "preguntas_frecuentes", "whatsapp_cuentas", "whatsapp_mensajes_procesados",
            "conversaciones", "mensajes", "citas", "urgencias", "pendientes", "uso_ia", "perfiles_usuarios")}
        self.tokens: dict[str, str] = {}  # access_token -> user_id
        self.llamadas_agendar: list[dict] = []
        self.forzar_error_agenda: Optional[str] = None
        self._candado = threading.RLock()

    # --- ayudantes de las pruebas ---
    def insertar(self, tabla: str, fila: dict) -> dict:
        with self._candado:
            fila = dict(fila)
            if tabla != "uso_ia":
                fila.setdefault("id", str(uuid.uuid4()))
            fila.setdefault("created_at", _ahora_iso())
            if tabla in ("conversaciones", "citas"):
                fila.setdefault("updated_at", fila["created_at"])
            if tabla == "conversaciones":
                fila.setdefault("estado", "BOT")
                fila.setdefault("nombre_contacto", "")
                fila.setdefault("telefono", "")
                fila.setdefault("tomada_por", None)
                fila.setdefault("ultimo_mensaje_en", fila["created_at"])
                fila.setdefault("ultimo_mensaje_cliente_en", None)
                fila.setdefault("resumen", "")
                if fila["canal"] == "whatsapp" and self._uno("conversaciones", negocio_id=fila["negocio_id"],
                                                             canal="whatsapp", contacto=fila["contacto"]):
                    raise RuntimeError("duplicate key value violates unique constraint")
            if tabla == "citas":
                fila.setdefault("estado", "AGENDADA")
                fila.setdefault("motivo", "")
                fila.setdefault("recordatorio_enviado_en", None)
                fila.setdefault("conversacion_id", None)
            if tabla == "urgencias":
                fila.setdefault("estado", "NUEVA")
            if tabla == "pendientes":
                fila.setdefault("estado", "NUEVO")
            self.t[tabla].append(fila)
            return dict(fila)

    def filas(self, tabla: str, **filtros) -> list[dict]:
        with self._candado:
            return [dict(f) for f in self.t[tabla] if all(f.get(k) == v for k, v in filtros.items())]

    def _uno(self, tabla: str, **filtros) -> Optional[dict]:
        filas = self.filas(tabla, **filtros)
        return filas[0] if filas else None

    def _actualizar(self, tabla: str, fila_id: str, cambios: dict) -> Optional[dict]:
        with self._candado:
            for f in self.t[tabla]:
                if f.get("id") == fila_id:
                    f.update(cambios)
                    if tabla in ("conversaciones", "citas"):
                        f["updated_at"] = _ahora_iso()
                    return dict(f)
        return None

    def mensajes_de(self, conversacion_id: str, rol: Optional[str] = None) -> list[dict]:
        filtros = {"conversacion_id": conversacion_id}
        if rol:
            filtros["rol"] = rol
        return self.filas("mensajes", **filtros)

    # --- Datos ---
    def negocio(self, negocio_id):
        return self._uno("negocios", id=negocio_id)

    def servicios(self, negocio_id):
        return sorted(self.filas("servicios", negocio_id=negocio_id, activo=True), key=lambda s: s.get("orden", 0))

    def servicio(self, servicio_id):
        return self._uno("servicios", id=servicio_id)

    def preguntas_frecuentes(self, negocio_id):
        return sorted(self.filas("preguntas_frecuentes", negocio_id=negocio_id, activa=True), key=lambda p: p.get("orden", 0))

    def cuenta_por_phone_number_id(self, phone_number_id):
        return self._uno("whatsapp_cuentas", phone_number_id=phone_number_id)

    def cuenta_de_negocio(self, negocio_id):
        filas = sorted(self.filas("whatsapp_cuentas", negocio_id=negocio_id), key=lambda c: not c.get("activo"))
        return filas[0] if filas else None

    def registrar_mensaje_procesado(self, wa_message_id, negocio_id):
        with self._candado:
            if self._uno("whatsapp_mensajes_procesados", wa_message_id=wa_message_id):
                return False
            self.t["whatsapp_mensajes_procesados"].append(
                {"wa_message_id": wa_message_id, "negocio_id": negocio_id, "created_at": _ahora_iso()})
            return True

    def conversacion(self, conversacion_id):
        return self._uno("conversaciones", id=conversacion_id)

    def conversacion_whatsapp(self, negocio_id, contacto):
        return self._uno("conversaciones", negocio_id=negocio_id, canal="whatsapp", contacto=contacto)

    def conversacion_whatsapp_por_telefono(self, negocio_id, telefono):
        filas = self.filas("conversaciones", negocio_id=negocio_id, canal="whatsapp", telefono=telefono)
        filas.sort(key=lambda c: c.get("ultimo_mensaje_en") or "", reverse=True)
        return filas[0] if filas else None

    def crear_conversacion(self, fila):
        return self.insertar("conversaciones", fila)

    def actualizar_conversacion(self, conversacion_id, cambios):
        return self._actualizar("conversaciones", conversacion_id, cambios)

    def guardar_mensaje(self, fila):
        with self._candado:
            fila = dict(fila)
            fila.setdefault("tipo", "texto")
            fila.setdefault("wa_message_id", None)
            nuevo = self.insertar("mensajes", fila)
            # Trigger de CONTRATOS.md 3.2
            cambios = {"ultimo_mensaje_en": nuevo["created_at"]}
            if nuevo["rol"] == "cliente":
                cambios["ultimo_mensaje_cliente_en"] = nuevo["created_at"]
            for c in self.t["conversaciones"]:
                if c["id"] == nuevo["conversacion_id"]:
                    c.update(cambios)
            return nuevo

    def mensajes(self, conversacion_id, limite=30):
        return self.mensajes_de(conversacion_id)[-limite:]

    def citas_agendadas_entre(self, negocio_id, desde, hasta):
        d, h = reloj.a_fecha(desde), reloj.a_fecha(hasta)
        return [c for c in self.filas("citas", negocio_id=negocio_id, estado="AGENDADA")
                if reloj.a_fecha(c["inicio"]) < h and reloj.a_fecha(c["fin"]) > d]

    def citas_proximas_por_telefono(self, negocio_id, telefono, desde):
        d = reloj.a_fecha(desde)
        filas = [c for c in self.filas("citas", negocio_id=negocio_id, telefono=telefono, estado="AGENDADA")
                 if reloj.a_fecha(c["inicio"]) >= d]
        return sorted(filas, key=lambda c: reloj.a_fecha(c["inicio"]))

    def cita(self, cita_id):
        return self._uno("citas", id=cita_id)

    def cita_por_folio(self, negocio_id, folio):
        return self._uno("citas", negocio_id=negocio_id, folio=folio)

    def citas_de_conversacion(self, conversacion_id):
        return self.filas("citas", conversacion_id=conversacion_id)

    def citas_sin_recordatorio(self, desde, hasta):
        d, h = reloj.a_fecha(desde), reloj.a_fecha(hasta)
        return [c for c in self.filas("citas", estado="AGENDADA") if not c.get("recordatorio_enviado_en")
                and d <= reloj.a_fecha(c["inicio"]) <= h]

    def actualizar_cita(self, cita_id, cambios):
        return self._actualizar("citas", cita_id, cambios)

    def agendar_cita(self, *, negocio_id, servicio_clave, inicio, nombre_dueno, telefono, mascota, especie, motivo,
                     origen, conversacion_id):
        """Igual que la función de la base (CONTRATOS.md 3.3)."""
        with self._candado:
            self.llamadas_agendar.append(dict(
                negocio_id=negocio_id, servicio_clave=servicio_clave, inicio=inicio, nombre_dueno=nombre_dueno,
                telefono=telefono, mascota=mascota, especie=especie, motivo=motivo, origen=origen,
                conversacion_id=conversacion_id))
            if self.forzar_error_agenda:
                raise ErrorAgenda(self.forzar_error_agenda, f"{self.forzar_error_agenda}: forzado en la prueba")
            if not self.negocio(negocio_id):
                raise ErrorAgenda("NEGOCIO_NO_EXISTE")
            serv = self._uno("servicios", negocio_id=negocio_id, clave=servicio_clave, activo=True)
            if not serv:
                raise ErrorAgenda("SERVICIO_NO_EXISTE")
            ini = reloj.a_fecha(inicio)
            fin = ini + timedelta(minutes=serv["minutos"])
            if self.citas_agendadas_entre(negocio_id, ini.isoformat(), fin.isoformat()):
                raise ErrorAgenda("HORARIO_OCUPADO")
            folio = f"C-{len(self.filas('citas', negocio_id=negocio_id)) + 1:04d}"
            return self.insertar("citas", {
                "negocio_id": negocio_id, "folio": folio, "servicio_id": serv["id"], "inicio": ini.isoformat(),
                "fin": fin.isoformat(), "nombre_dueno": nombre_dueno, "mascota": mascota, "especie": especie,
                "telefono": telefono, "motivo": motivo, "origen": origen, "conversacion_id": conversacion_id,
            })

    def crear_urgencia(self, fila):
        return self.insertar("urgencias", fila)

    def crear_pendiente(self, fila):
        return self.insertar("pendientes", fila)

    def registrar_uso_ia(self, fila):
        self.insertar("uso_ia", fila)

    def uso_ia_desde(self, negocio_id, desde):
        d = reloj.a_fecha(desde)
        filas = [f for f in self.filas("uso_ia", negocio_id=negocio_id) if reloj.a_fecha(f["created_at"]) >= d]
        return len(filas), round(sum(f["costo_usd"] for f in filas), 6)

    def usuario_de_token(self, token):
        return self.tokens.get(token)

    def perfil_de_usuario(self, user_id):
        return self._uno("perfiles_usuarios", user_id=user_id)


def sembrar(datos: DatosFalsos) -> None:
    """Negocio demo (como la semilla de supabase/), un segundo negocio, su WhatsApp y usuarios del panel."""
    datos.insertar("negocios", {
        "id": NEGOCIO_DEMO, "nombre": "Hospital Veterinario Huellitas", "nombre_asistente": "Lucía",
        "giro": "veterinaria", "direccion": "Av. Ejemplo 123, Colonia Ejemplo, CDMX",
        "referencias": "Frente al parque, con estacionamiento propio", "telefono": "5500000000",
        "telefono_guardia": "5511112222", "zona_horaria": "America/Mexico_City", "urgencias_24h": True,
        "horario_citas": HORARIO_DEMO, "bot_activo": True, "es_demo": True,
        "politicas": ["Aceptamos efectivo, tarjeta y transferencia."],
    })
    datos.insertar("negocios", {
        "id": NEGOCIO_OTRO, "nombre": "Clínica Otra", "nombre_asistente": "Ana", "giro": "veterinaria",
        "direccion": "Calle 2", "referencias": "", "telefono": "5599999999", "telefono_guardia": "",
        "zona_horaria": "America/Mexico_City", "urgencias_24h": True, "horario_citas": HORARIO_DEMO,
        "bot_activo": True, "es_demo": False, "politicas": [],
    })
    for i, (clave, nombre, precio, minutos) in enumerate(SERVICIOS_DEMO):
        datos.insertar("servicios", {"negocio_id": NEGOCIO_DEMO, "clave": clave, "nombre": nombre, "precio": precio,
                                     "minutos": minutos, "descripcion": "", "activo": True, "orden": i})
    datos.insertar("servicios", {"negocio_id": NEGOCIO_OTRO, "clave": "consulta", "nombre": "Consulta", "precio": 300,
                                 "minutos": 30, "descripcion": "", "activo": True, "orden": 0})
    datos.insertar("preguntas_frecuentes", {"negocio_id": NEGOCIO_DEMO, "pregunta": "¿Tienen estacionamiento?",
                                            "respuesta": "Sí, estacionamiento propio y gratuito.", "activa": True,
                                            "orden": 0})
    datos.insertar("whatsapp_cuentas", {"negocio_id": NEGOCIO_DEMO, "phone_number_id": PHONE_NUMBER_ID,
                                        "numero_visible": "+1 555 000 0000", "access_token": None, "activo": True})
    datos.insertar("whatsapp_cuentas", {"negocio_id": NEGOCIO_OTRO, "phone_number_id": PHONE_NUMBER_ID_OTRO,
                                        "numero_visible": "", "access_token": "token-propio", "activo": True})
    datos.insertar("perfiles_usuarios", {"user_id": "usuario-huellitas", "negocio_id": NEGOCIO_DEMO,
                                         "nombre": "Jesús", "rol": "ADMIN"})
    datos.insertar("perfiles_usuarios", {"user_id": "usuario-otro", "negocio_id": NEGOCIO_OTRO, "nombre": "Ana",
                                         "rol": "RECEPCION"})
    datos.tokens.update({"token-huellitas": "usuario-huellitas", "token-otro": "usuario-otro",
                         "token-sin-negocio": "usuario-sin-perfil"})


class FalsoMeta:
    """Responde como la Graph API de Meta y guarda todo lo que el backend le mandó."""

    def __init__(self):
        self.peticiones: list[dict] = []
        self.rechazar_a: set[str] = set()
        self.falla_info = False
        self._n = 0
        self._candado = threading.Lock()

    def manejar(self, request: httpx.Request) -> httpx.Response:
        cuerpo = json.loads(request.content) if request.content else None
        with self._candado:
            self.peticiones.append({"metodo": request.method, "url": str(request.url), "json": cuerpo,
                                    "auth": request.headers.get("Authorization")})
        ruta = request.url.path
        if request.method == "POST" and ruta.endswith("/messages"):
            if cuerpo.get("status") == "read":
                return httpx.Response(200, json={"success": True})
            if cuerpo.get("to") in self.rechazar_a:
                return httpx.Response(400, json={"error": {"code": 131047, "message": "Re-engagement message"}})
            with self._candado:
                self._n += 1
                return httpx.Response(200, json={"messages": [{"id": f"wamid.enviado{self._n}"}]})
        if request.method == "GET" and "lookaside" in request.url.host:
            return httpx.Response(200, content=b"OggS-audio-falso")
        if request.method == "GET" and ruta.endswith("/media-audio-1"):
            return httpx.Response(200, json={"url": "https://lookaside.fbsbx.com/audio/1",
                                             "mime_type": "audio/ogg; codecs=opus"})
        if request.method == "GET":
            if self.falla_info:
                return httpx.Response(401, json={"error": {"message": "token vencido"}})
            return httpx.Response(200, json={"display_phone_number": "+1 555-000-0000",
                                             "verified_name": "Huellitas Demo", "id": PHONE_NUMBER_ID})
        return httpx.Response(404, json={})

    @property
    def enviados(self) -> list[dict]:
        """Mensajes de texto o plantilla que se mandaron (sin las marcas de leído)."""
        with self._candado:
            return [p["json"] for p in self.peticiones if p["metodo"] == "POST" and p["json"]
                    and p["json"].get("type") in ("text", "template")]

    def textos_a(self, numero: str) -> list[str]:
        return [e["text"]["body"] for e in self.enviados if e["to"] == numero and e["type"] == "text"]

    @property
    def leidos(self) -> list[dict]:
        return [p["json"] for p in self.peticiones if p["json"] and p["json"].get("status") == "read"]


class FalsaIA:
    """Proveedor de IA de mentiras: `guion(peticion)` decide qué herramientas usar y qué contestar."""

    nombre = "gemini"
    modelo = "gemini-falso"

    def __init__(self, puede_oir: bool = True):
        self.puede_oir = puede_oir
        self.peticiones: list[PeticionIA] = []
        self.guion: Optional[Callable[[PeticionIA], str]] = None
        self.transcripcion: Optional[str] = "quiero saber el precio de la consulta"
        self.transcritos = 0

    def responder(self, p: PeticionIA) -> str:
        self.peticiones.append(p)
        p.anotar_uso(UsoIA("gemini", self.modelo, 1200, 300, 80, 0.00042))
        if self.guion:
            return self.guion(p)
        return "¡Hola! Soy Lucía, ¿en qué le ayudo?"

    def transcribir(self, audio: bytes, mime: str, anotar_uso) -> Optional[str]:
        self.transcritos += 1
        anotar_uso(UsoIA("gemini", self.modelo, 500, 0, 30, 0.0001))
        return self.transcripcion if self.puede_oir else None
