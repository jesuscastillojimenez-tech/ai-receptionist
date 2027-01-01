"""Cliente de la API interna del backend (CONTRATOS.md, sección 5.2).

Todo lo que "piensa" la recepcionista lo hace el backend. Aquí solo se hacen las tres llamadas del contrato con el
header `X-Clave-Interna`.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

log = logging.getLogger("voz.backend")

ACCIONES = ("SEGUIR", "TRANSFERIR", "COLGAR")
RUTA_LLAMADAS = "/api/v1/interno/llamadas"


def _sin_localhost(url: str) -> str:
    """`localhost` -> `127.0.0.1`.

    En Windows, "localhost" primero intenta IPv6 (::1); uvicorn escucha solo en 127.0.0.1 y cada llamada perdía
    ~0.3 s (medido en la laptop: 352 ms contra 24 ms).
    """
    try:
        u = httpx.URL(url)
    except Exception:  # noqa: BLE001 - si la URL está rara, que falle después con un error claro
        return url
    if u.host == "localhost":
        return str(u.copy_with(host="127.0.0.1")).rstrip("/")
    return url


class ErrorBackend(Exception):
    """El backend no contestó (status None) o contestó con error HTTP (status = código)."""

    def __init__(self, status: int | None, detalle: str):
        super().__init__(f"{status or 'sin conexión'}: {detalle}")
        self.status = status
        self.detalle = detalle

    @property
    def sin_conexion(self) -> bool:
        return self.status is None


class ClienteBackend:
    def __init__(
        self,
        url: str,
        clave_interna: str,
        transporte: httpx.AsyncBaseTransport | None = None,
        espera_segundos: float = 45.0,
    ):
        self.url = _sin_localhost(url.rstrip("/"))
        self.clave_interna = clave_interna
        self.transporte = transporte
        # La IA puede tardar varios segundos (herramientas de agenda); conectar debe ser rápido.
        self.timeout = httpx.Timeout(espera_segundos, connect=3.0)

    async def _post(self, ruta: str, cuerpo: dict[str, Any]) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(
                base_url=self.url,
                headers={"X-Clave-Interna": self.clave_interna},
                timeout=self.timeout,
                transport=self.transporte,
            ) as cliente:
                r = await cliente.post(ruta, json=cuerpo)
        except httpx.TimeoutException as e:
            log.warning("El backend tardó demasiado en %s: %s", ruta, e)
            raise ErrorBackend(None, "El backend tardó demasiado en contestar") from e
        except httpx.HTTPError as e:
            log.warning("No se pudo conectar con el backend en %s: %s", ruta, e)
            raise ErrorBackend(None, "No se pudo conectar con el backend") from e

        if r.status_code >= 400:
            try:
                detalle = str(r.json().get("detail") or "")
            except (ValueError, AttributeError):
                detalle = r.text[:200]
            log.warning("El backend respondió %s en %s: %s", r.status_code, ruta, detalle)
            raise ErrorBackend(r.status_code, detalle or f"Error {r.status_code}")
        try:
            datos = r.json()
        except ValueError as e:
            raise ErrorBackend(502, "El backend mandó una respuesta que no es JSON") from e
        if not isinstance(datos, dict):
            raise ErrorBackend(502, "El backend mandó una respuesta con forma inesperada")
        return datos

    async def iniciar_llamada(self, negocio_id: str) -> dict[str, Any]:
        datos = await self._post(RUTA_LLAMADAS, {"negocio_id": negocio_id})
        conversacion_id = str(datos.get("conversacion_id") or "")
        if not conversacion_id:
            raise ErrorBackend(502, "El backend no mandó conversacion_id")
        negocio = datos.get("negocio") if isinstance(datos.get("negocio"), dict) else {}
        return {
            "conversacion_id": conversacion_id,
            "saludo": str(datos.get("saludo") or ""),
            "negocio": {
                "nombre": str(negocio.get("nombre") or ""),
                "nombre_asistente": str(negocio.get("nombre_asistente") or ""),
            },
        }

    async def turno(self, conversacion_id: str, texto: str) -> dict[str, Any]:
        datos = await self._post(f"{RUTA_LLAMADAS}/{conversacion_id}/turno", {"texto": texto})
        accion = str(datos.get("accion") or "SEGUIR").upper()
        if accion not in ACCIONES:
            log.warning("Acción desconocida del backend (%r); se sigue la llamada", accion)
            accion = "SEGUIR"
        telefono = datos.get("telefono_transferencia")
        return {
            "respuesta": str(datos.get("respuesta") or ""),
            "accion": accion,
            "telefono_transferencia": str(telefono) if telefono else None,
        }

    async def terminar(self, conversacion_id: str) -> dict[str, Any]:
        datos = await self._post(f"{RUTA_LLAMADAS}/{conversacion_id}/terminar", {})
        return {"resumen": str(datos.get("resumen") or "")}

    # --- Gemini Live (CONTRATOS.md 5.2.1) ---

    async def preparar_live(self, conversacion_id: str) -> dict[str, Any]:
        datos = await self._post(f"{RUTA_LLAMADAS}/{conversacion_id}/live", {})
        herramientas = datos.get("herramientas") if isinstance(datos.get("herramientas"), list) else []
        return {
            "sistema": str(datos.get("sistema") or ""),
            "herramientas": [h for h in herramientas if isinstance(h, dict) and h.get("nombre")],
            "saludo": str(datos.get("saludo") or ""),
        }

    async def mensaje_live(self, conversacion_id: str, rol: str, texto: str) -> dict[str, Any]:
        datos = await self._post(f"{RUTA_LLAMADAS}/{conversacion_id}/live/mensaje", {"rol": rol, "texto": texto})
        urgencia = datos.get("urgencia")
        return {"urgencia": urgencia if isinstance(urgencia, dict) else None}

    async def herramienta_live(self, conversacion_id: str, nombre: str, args: dict[str, Any]) -> dict[str, Any]:
        datos = await self._post(f"{RUTA_LLAMADAS}/{conversacion_id}/live/herramienta", {"nombre": nombre, "args": args})
        accion = str(datos.get("accion") or "SEGUIR").upper()
        telefono = datos.get("telefono_transferencia")
        return {
            "resultado": str(datos.get("resultado") or ""),
            "error": bool(datos.get("error")),
            "accion": accion if accion in ACCIONES else "SEGUIR",
            "telefono_transferencia": str(telefono) if telefono else None,
        }

    async def uso_live(self, conversacion_id: str, modelo: str, tokens_entrada: int, tokens_salida: int,
                       costo_usd: float) -> None:
        await self._post(f"{RUTA_LLAMADAS}/{conversacion_id}/live/uso", {
            "modelo": modelo, "tokens_entrada": tokens_entrada, "tokens_salida": tokens_salida, "costo_usd": costo_usd})
