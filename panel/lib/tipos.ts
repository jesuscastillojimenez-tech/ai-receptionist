/** Filas de la base tal como las define CONTRATOS.md, sección 3 (solo las columnas que el panel lee). */

export type Canal = 'whatsapp' | 'llamada' | 'prueba'
export type EstadoConversacion = 'BOT' | 'HUMANO' | 'URGENCIA' | 'CERRADA'
export type RolMensaje = 'cliente' | 'asistente' | 'humano' | 'sistema'
export type EstadoCita = 'AGENDADA' | 'CANCELADA' | 'ATENDIDA' | 'NO_ASISTIO'
export type OrigenCita = 'whatsapp' | 'llamada' | 'panel' | 'prueba'

export interface Conversacion {
  id: string
  canal: Canal
  contacto: string
  nombre_contacto: string
  telefono: string
  estado: EstadoConversacion
  tomada_por: string | null
  ultimo_mensaje_en: string
  ultimo_mensaje_cliente_en: string | null
  resumen: string
  created_at: string
}

export const COLUMNAS_CONVERSACION =
  'id, canal, contacto, nombre_contacto, telefono, estado, tomada_por, ultimo_mensaje_en, ultimo_mensaje_cliente_en, resumen, created_at'

export interface Mensaje {
  id: string
  conversacion_id: string
  rol: RolMensaje
  texto: string
  tipo: 'texto' | 'audio' | 'imagen' | 'otro'
  created_at: string
}

export const COLUMNAS_MENSAJE = 'id, conversacion_id, rol, texto, tipo, created_at'

export interface Cita {
  id: string
  folio: string
  servicio_id: string
  inicio: string
  fin: string
  nombre_dueno: string
  mascota: string
  especie: string
  telefono: string
  motivo: string
  estado: EstadoCita
  origen: OrigenCita
  conversacion_id: string | null
  recordatorio_enviado_en: string | null
  created_at: string
  servicios: { nombre: string; precio: number } | null
}

export const COLUMNAS_CITA =
  'id, folio, servicio_id, inicio, fin, nombre_dueno, mascota, especie, telefono, motivo, estado, origen, conversacion_id, recordatorio_enviado_en, created_at, servicios ( nombre, precio )'

export interface Urgencia {
  id: string
  conversacion_id: string | null
  canal: Canal
  nombre_dueno: string
  telefono: string
  descripcion: string
  estado: 'NUEVA' | 'ATENDIDA'
  atendida_por: string | null
  atendida_en: string | null
  created_at: string
}

export const COLUMNAS_URGENCIA = 'id, conversacion_id, canal, nombre_dueno, telefono, descripcion, estado, atendida_por, atendida_en, created_at'

export interface Pendiente {
  id: string
  conversacion_id: string | null
  canal: Canal
  nombre: string
  telefono: string
  motivo: string
  estado: 'NUEVO' | 'RESUELTO'
  resuelto_en: string | null
  created_at: string
}

export const COLUMNAS_PENDIENTE = 'id, conversacion_id, canal, nombre, telefono, motivo, estado, resuelto_en, created_at'

export interface Servicio {
  id: string
  clave: string
  nombre: string
  precio: number
  minutos: number
  descripcion: string
  activo: boolean
  orden: number
}

export interface PreguntaFrecuente {
  id: string
  pregunta: string
  respuesta: string
  activa: boolean
  orden: number
}

export const DIAS = ['lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado', 'domingo'] as const
export type Dia = (typeof DIAS)[number]
/** Un rango de horas `["09:00","14:00"]`. */
export type RangoHoras = [string, string]
/** Por día: un rango, o una lista de rangos si hay descanso (CONTRATOS.md 8.2); `null` = sin citas. */
export type HorarioCitas = Partial<Record<Dia, RangoHoras | RangoHoras[] | null>>

export interface Negocio {
  id: string
  nombre: string
  nombre_asistente: string
  giro: string
  direccion: string
  referencias: string
  telefono: string
  telefono_guardia: string
  zona_horaria: string
  urgencias_24h: boolean
  horario_citas: HorarioCitas
  politicas: string[]
  bot_activo: boolean
  es_demo: boolean
}

/** Lo que el panel puede cambiar en `negocios` (sección 3.4). Nada más se manda en un `update`. */
export const COLUMNAS_NEGOCIO_EDITABLES = [
  'nombre', 'nombre_asistente', 'direccion', 'referencias', 'telefono', 'telefono_guardia',
  'zona_horaria', 'urgencias_24h', 'horario_citas', 'politicas', 'bot_activo',
] as const
export type CambioNegocio = Partial<Pick<Negocio, (typeof COLUMNAS_NEGOCIO_EDITABLES)[number]>>

/** Respuesta de `GET /api/v1/admin/estado` (sección 5.3). */
export interface EstadoSistema {
  bot_activo: boolean
  whatsapp: { configurado: boolean; conectado: boolean; numero: string | null; nombre_verificado: string | null }
  ia: { proveedor: string; modelo: string }
  uso_hoy: { llamadas_ia: number; costo_usd: number }
}
