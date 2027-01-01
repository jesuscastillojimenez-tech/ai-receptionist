"""Variables de entorno del backend (CONTRATOS.md, sección 4). Se leen de `backend/.env`."""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=RAIZ / ".env", env_file_encoding="utf-8", extra="ignore")

    # "desarrollo" acepta el webhook sin firma si no hay WHATSAPP_APP_SECRET. En "produccion" la firma es obligatoria.
    ENTORNO: str = "desarrollo"

    # Supabase con la llave SECRETA (sb_secret_… o service_role): el backend salta RLS y filtra por negocio él mismo
    SUPABASE_URL: str = ""
    SUPABASE_KEY: str = ""

    # IA de la recepcionista: "gemini" (default) o "claude"
    IA_PROVEEDOR: str = "gemini"
    GEMINI_API_KEY: str = ""
    GEMINI_MODELOS: str = "gemini-3.8-flash,gemini-3.5-flash-lite"  # Se prueban en orden
    ANTHROPIC_API_KEY: str = ""
    CLAUDE_MODELO: str = "claude-haiku-5-5"

    # WhatsApp Cloud API (Meta)
    WHATSAPP_VERIFY_TOKEN: str = ""
    WHATSAPP_APP_SECRET: str = ""
    WHATSAPP_ACCESS_TOKEN: str = ""
    WHATSAPP_API_VERSION: str = "v24.0"
    WHATSAPP_PLANTILLA_RECORDATORIO: str = ""  # Vacío en el demo
    WHATSAPP_PLANTILLA_IDIOMA: str = "es_MX"   # Extra (no está en el contrato): idioma de la plantilla

    # Llave compartida con el servicio de voz (voz/.env). Vacía = se rechazan todas las rutas internas.
    CLAVE_INTERNA: str = ""

    CORS_ORIGINS: str = "http://localhost:3000"
    # Extra (como en CocinaEnOrden): deja abrir el panel desde otro aparato de la misma red
    CORS_RED_LOCAL: bool = True

    BOT_ESPERA_SEGUNDOS: float = 4.0
    RECORDATORIOS_ACTIVOS: bool = True

    @property
    def es_produccion(self) -> bool:
        return self.ENTORNO.strip().lower() in ("produccion", "producción", "production")

    @property
    def proveedor_ia(self) -> str:
        return "claude" if self.IA_PROVEEDOR.strip().lower() == "claude" else "gemini"

    @property
    def lista_cors(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def patron_cors(self) -> str | None:
        if not self.CORS_RED_LOCAL:
            return None
        return (r"^http://(localhost|127\.0\.0\.1|192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
                r"|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(:\d+)?$")

    @property
    def lista_modelos(self) -> list[str]:
        return [m.strip() for m in self.GEMINI_MODELOS.split(",") if m.strip()]


def limpiar_llave(valor: str) -> str:
    """Quita espacios y comillas que a veces quedan al copiar una llave al .env."""
    return (valor or "").strip().strip('"').strip("'").strip()


settings = Settings()
