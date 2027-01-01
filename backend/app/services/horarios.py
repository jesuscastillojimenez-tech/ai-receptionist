"""Horarios libres para citas (CONTRATOS.md 6.1). Lógica pura: sin base de datos ni red.

- Se calculan con `negocios.horario_citas` ({"lunes": ["09:00","20:00"], ..., "domingo": null}).
- Un día también puede tener descanso: {"lunes": [["09:00","14:00"],["16:00","20:00"]]} (CONTRATOS.md 8.2).
- Pasos de 30 minutos; la cita debe terminar a más tardar al cierre de su rango (antes del descanso).
- No se ofrecen horas con menos de 30 minutos de anticipación.
- No se ofrecen horas que choquen con citas AGENDADA.
"""
from datetime import date, datetime, time, timedelta
from typing import Iterable, Optional
from zoneinfo import ZoneInfo

from app.services.texto import DIAS

PASO_MINUTOS = 30
ANTICIPACION_MINUTOS = 30

NOMBRES_DIA = {"lunes": "Lunes", "martes": "Martes", "miercoles": "Miércoles", "jueves": "Jueves",
               "viernes": "Viernes", "sabado": "Sábado", "domingo": "Domingo"}


def _hora(texto) -> Optional[time]:
    try:
        return time.fromisoformat(str(texto).strip())
    except (TypeError, ValueError):
        return None


def _es_rango(valor) -> bool:
    return isinstance(valor, (list, tuple)) and len(valor) == 2 and all(isinstance(v, str) for v in valor)


def rangos_crudos(valor) -> list[tuple[time, time]]:
    """Los rangos (abre, cierra) válidos de un día, ordenados y sin encimarse.

    Acepta `["09:00","20:00"]` o `[["09:00","14:00"],["16:00","20:00"]]`; lo que no se entienda se ignora.
    """
    if _es_rango(valor):
        candidatos = [valor]
    elif isinstance(valor, (list, tuple)):
        candidatos = [v for v in valor if _es_rango(v)]
    else:
        return []
    rangos = []
    for crudo in candidatos:
        abre, cierra = _hora(crudo[0]), _hora(crudo[1])
        if abre is not None and cierra is not None and abre < cierra:
            rangos.append((abre, cierra))
    rangos.sort()
    limpios: list[tuple[time, time]] = []
    for abre, cierra in rangos:
        if limpios and abre < limpios[-1][1]:  # se enciman: se juntan
            limpios[-1] = (limpios[-1][0], max(limpios[-1][1], cierra))
        else:
            limpios.append((abre, cierra))
    return limpios


def rangos_del_dia(horario_citas: Optional[dict], dia: date, zona: ZoneInfo) -> list[tuple[datetime, datetime]]:
    """Los rangos (abre, cierra) de ese día en la zona del negocio; lista vacía si no hay citas ese día."""
    crudos = rangos_crudos((horario_citas or {}).get(DIAS[dia.weekday()]))
    return [(datetime.combine(dia, abre, zona), datetime.combine(dia, cierra, zona)) for abre, cierra in crudos]


def horarios_libres(
    dia: date,
    horario_citas: Optional[dict],
    minutos: int,
    ocupados: Iterable[tuple[datetime, datetime]],
    ahora: datetime,
    zona: ZoneInfo,
    paso: int = PASO_MINUTOS,
    anticipacion: int = ANTICIPACION_MINUTOS,
) -> list[str]:
    """Horas 'HH:MM' en las que cabe un servicio de `minutos` ese día."""
    if minutos <= 0:
        return []
    duracion = timedelta(minutes=minutos)
    minimo = ahora + timedelta(minutes=anticipacion)
    ocupados = list(ocupados)
    libres = []
    for abre, cierra in rangos_del_dia(horario_citas, dia, zona):
        inicio = abre
        while inicio + duracion <= cierra:
            fin = inicio + duracion
            choca = any(inicio < o_fin and o_ini < fin for o_ini, o_fin in ocupados)
            if inicio >= minimo and not choca:
                libres.append(inicio.astimezone(zona).strftime("%H:%M"))
            inicio += timedelta(minutes=paso)
    return libres


def esta_abierto(horario_citas: Optional[dict], momento: datetime, zona: ZoneInfo) -> bool:
    local = momento.astimezone(zona)
    return any(abre <= local < cierra for abre, cierra in rangos_del_dia(horario_citas, local.date(), zona))


def describir_horario(horario_citas: Optional[dict]) -> str:
    lineas = []
    for dia in DIAS:
        rangos = rangos_crudos((horario_citas or {}).get(dia))
        if rangos:
            tramos = " y ".join(f"de {a.strftime('%H:%M')} a {c.strftime('%H:%M')}" for a, c in rangos)
            lineas.append(f"- {NOMBRES_DIA[dia]}: {tramos}")
        else:
            lineas.append(f"- {NOMBRES_DIA[dia]}: no hay citas")
    return "\n".join(lineas)
