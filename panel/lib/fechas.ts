/**
 * Fechas y horas siempre en la zona del negocio (`negocios.zona_horaria`), en español de México.
 * Las fechas "de calendario" se manejan como texto `YYYY-MM-DD` para no confundirlas con instantes.
 */

interface Partes { anio: number; mes: number; dia: number; hora: number; minuto: number; segundo: number }

function partesEn(fecha: Date, zona: string): Partes {
  const p = new Intl.DateTimeFormat('en-US', {
    timeZone: zona, hourCycle: 'h23',
    year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit',
  }).formatToParts(fecha)
  const v = (t: string) => Number(p.find(x => x.type === t)?.value ?? 0)
  return { anio: v('year'), mes: v('month'), dia: v('day'), hora: v('hour') % 24, minuto: v('minute'), segundo: v('second') }
}

/** Minutos que la zona está adelantada (o atrasada, negativo) respecto a UTC en ese instante. */
function desfaseMinutos(fecha: Date, zona: string): number {
  const p = partesEn(fecha, zona)
  const comoUtc = Date.UTC(p.anio, p.mes - 1, p.dia, p.hora, p.minuto, p.segundo)
  return Math.round((comoUtc - Math.floor(fecha.getTime() / 1000) * 1000) / 60000)
}

/** Fecha de calendario (YYYY-MM-DD) de un instante en la zona del negocio. */
export function diaLocal(fecha: Date | string, zona: string): string {
  const d = typeof fecha === 'string' ? new Date(fecha) : fecha
  return new Intl.DateTimeFormat('en-CA', { timeZone: zona }).format(d)
}

/** Fecha de hoy (YYYY-MM-DD) en la zona del negocio. */
export function hoyLocal(zona: string): string {
  return diaLocal(new Date(), zona)
}

/** Suma (o resta) días a una fecha de calendario. */
export function sumarDias(dia: string, n: number): string {
  const [a, m, d] = dia.split('-').map(Number)
  const t = new Date(Date.UTC(a, m - 1, d + n))
  return t.toISOString().slice(0, 10)
}

/** Instante en que empieza ese día (00:00) en la zona del negocio. */
export function inicioDelDia(dia: string, zona: string): Date {
  const [a, m, d] = dia.split('-').map(Number)
  const supuesto = Date.UTC(a, m - 1, d, 0, 0, 0)
  const primero = desfaseMinutos(new Date(supuesto), zona)
  let t = supuesto - primero * 60000
  const segundo = desfaseMinutos(new Date(t), zona)
  if (segundo !== primero) t = supuesto - segundo * 60000 // cambio de horario justo ese día
  return new Date(t)
}

const conMayuscula = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s)

/** "10:30" (24 h) en la zona del negocio. */
export function hora(iso: string | null | undefined, zona: string): string {
  if (!iso) return ''
  const p = partesEn(new Date(iso), zona)
  return `${String(p.hora).padStart(2, '0')}:${String(p.minuto).padStart(2, '0')}`
}

/** "jueves 4 de diciembre" para una fecha de calendario o un instante. */
export function diaBonito(fecha: string, zona: string, mayuscula = false): string {
  const instante = /^\d{4}-\d{2}-\d{2}$/.test(fecha) ? new Date(`${fecha}T12:00:00Z`) : new Date(fecha)
  const zonaUsada = /^\d{4}-\d{2}-\d{2}$/.test(fecha) ? 'UTC' : zona
  const f = new Intl.DateTimeFormat('es-MX', { timeZone: zonaUsada, weekday: 'long', day: 'numeric', month: 'long' }).formatToParts(instante)
  const v = (t: string) => f.find(x => x.type === t)?.value ?? ''
  const texto = `${v('weekday')} ${v('day')} de ${v('month')}`
  return mayuscula ? conMayuscula(texto) : texto
}

/** "jueves 4 de diciembre, 10:30" en la zona del negocio. */
export function fechaHora(iso: string | null | undefined, zona: string, mayuscula = false): string {
  if (!iso) return ''
  return `${diaBonito(iso, zona, mayuscula)}, ${hora(iso, zona)}`
}

/** Corto para listas: "10:30" si fue hoy, "ayer, 10:30", o "jueves 4 de diciembre, 10:30". */
export function cuando(iso: string | null | undefined, zona: string): string {
  if (!iso) return ''
  const dia = diaLocal(iso, zona)
  const hoy = hoyLocal(zona)
  if (dia === hoy) return hora(iso, zona)
  if (dia === sumarDias(hoy, -1)) return `ayer, ${hora(iso, zona)}`
  return fechaHora(iso, zona)
}

/** Teléfono de 10 dígitos más fácil de leer: "55 1234 5678". Si no son 10 dígitos, se deja igual. */
export function telefonoBonito(tel: string | null | undefined): string {
  const t = (tel ?? '').replace(/\D/g, '')
  if (t.length !== 10) return tel ?? ''
  return `${t.slice(0, 2)} ${t.slice(2, 6)} ${t.slice(6)}`
}

/** Pesos: "$450" o "$450.50". */
export function pesos(n: number | string | null | undefined): string {
  const v = Number(n ?? 0)
  return `$${v.toLocaleString('es-MX', { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`
}
