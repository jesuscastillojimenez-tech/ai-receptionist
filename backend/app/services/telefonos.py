"""Números de México (CONTRATOS.md 6.5).

- Meta manda el `from` (wa_id) como 521 + 10 dígitos. Para ENVIAR se quita el 1: 5215512345678 → 525512345678
  (así lo acepta la lista de números permitidos del número de prueba).
- Teléfono de personas (citas, urgencias, pendientes): 10 dígitos, solo números.
"""
from typing import Optional


def solo_digitos(texto: object) -> str:
    return "".join(c for c in str(texto or "") if c.isdigit())


def telefono_10(texto: object) -> Optional[str]:
    """Los 10 dígitos de un teléfono de México (quita 521 o 52 al inicio). None si no lo parece."""
    digitos = solo_digitos(texto)
    if len(digitos) == 13 and digitos.startswith("521"):
        digitos = digitos[3:]
    elif len(digitos) == 12 and digitos.startswith("52"):
        digitos = digitos[2:]
    return digitos if len(digitos) == 10 else None


def numero_para_enviar(wa_id: str) -> str:
    """El `to` para la Cloud API a partir del wa_id que mandó Meta."""
    digitos = solo_digitos(wa_id)
    if len(digitos) == 13 and digitos.startswith("521"):
        return "52" + digitos[3:]
    return digitos


def numero_de_telefono_10(telefono: str) -> Optional[str]:
    """El `to` para escribirle a un teléfono de 10 dígitos (guardia, recordatorio)."""
    tel = telefono_10(telefono)
    return f"52{tel}" if tel else None
