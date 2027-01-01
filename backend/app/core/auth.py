"""Quién llama al backend: el panel (JWT de Supabase) o la voz (X-Clave-Interna)."""
import hmac
import logging
from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import limpiar_llave, settings
from app.services.datos import bd

logger = logging.getLogger(__name__)
_bearer = HTTPBearer(auto_error=False)


@dataclass
class Usuario:
    user_id: str
    negocio_id: str
    rol: str
    nombre: str = ""


def usuario_del_panel(credenciales: Optional[HTTPAuthorizationCredentials] = Depends(_bearer)) -> Usuario:
    """Valida el access_token de Supabase y saca el negocio de `perfiles_usuarios`. Sin negocio por defecto."""
    if not credenciales or not credenciales.credentials:
        raise HTTPException(status_code=401, detail="Inicie sesión para continuar")
    user_id = bd().usuario_de_token(credenciales.credentials)
    if not user_id:
        raise HTTPException(status_code=401, detail="Sesión inválida o expirada")
    perfil = bd().perfil_de_usuario(user_id)
    if not perfil or not perfil.get("negocio_id"):
        raise HTTPException(status_code=403, detail="Usuario sin negocio asignado")
    return Usuario(user_id=user_id, negocio_id=str(perfil["negocio_id"]), rol=str(perfil.get("rol") or "").upper(),
                   nombre=perfil.get("nombre") or "")


def clave_interna(x_clave_interna: Optional[str] = Header(default=None, alias="X-Clave-Interna")) -> None:
    """Solo el servicio de voz conoce CLAVE_INTERNA. Si está vacía, se rechaza todo."""
    esperada = limpiar_llave(settings.CLAVE_INTERNA)
    if not esperada or not x_clave_interna or not hmac.compare_digest(esperada.encode(), x_clave_interna.strip().encode()):
        raise HTTPException(status_code=401, detail="Clave interna incorrecta")
