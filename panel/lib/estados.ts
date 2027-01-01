import type { Canal, Conversacion, EstadoCita, EstadoConversacion, OrigenCita, RolMensaje } from './tipos'
import { telefonoBonito } from './fechas'

/** Cómo se muestra cada canal. */
export const CANALES: Record<Canal, { texto: string; icono: string; clase: string }> = {
  whatsapp: { texto: 'WhatsApp', icono: '💬', clase: 'bg-green-100 text-green-800 border-green-300' },
  llamada: { texto: 'Llamada', icono: '📞', clase: 'bg-sky-100 text-sky-800 border-sky-300' },
  prueba: { texto: 'Prueba', icono: '🧪', clase: 'bg-stone-100 text-stone-700 border-stone-300' },
}

/** Estados de una conversación (CONTRATOS.md 6.3) en palabras sencillas. */
export const ESTADOS_CONVERSACION: Record<EstadoConversacion, { texto: string; explicacion: string; clase: string }> = {
  BOT: {
    texto: 'Contesta la asistente',
    explicacion: 'La recepcionista virtual está contestando.',
    clase: 'bg-teal-100 text-teal-800 border-teal-300',
  },
  HUMANO: {
    texto: 'La atiende el equipo',
    explicacion: 'La recepcionista virtual está callada en este chat; aquí contesta una persona.',
    clase: 'bg-amber-100 text-amber-800 border-amber-300',
  },
  URGENCIA: {
    texto: 'Urgencia',
    explicacion: 'Se detectó una urgencia: la recepcionista virtual se calló y espera a una persona.',
    clase: 'bg-red-100 text-red-800 border-red-300',
  },
  CERRADA: {
    texto: 'Terminada',
    explicacion: 'La llamada o la prueba ya terminó.',
    clase: 'bg-stone-100 text-stone-600 border-stone-300',
  },
}

export const ESTADOS_CITA: Record<EstadoCita, { texto: string; clase: string }> = {
  AGENDADA: { texto: 'Agendada', clase: 'bg-teal-100 text-teal-800 border-teal-300' },
  ATENDIDA: { texto: 'Atendida', clase: 'bg-green-100 text-green-800 border-green-300' },
  NO_ASISTIO: { texto: 'No asistió', clase: 'bg-amber-100 text-amber-800 border-amber-300' },
  CANCELADA: { texto: 'Cancelada', clase: 'bg-stone-100 text-stone-600 border-stone-300' },
}

export const ORIGENES_CITA: Record<OrigenCita, { texto: string; icono: string }> = {
  whatsapp: { texto: 'WhatsApp', icono: '💬' },
  llamada: { texto: 'Llamada', icono: '📞' },
  panel: { texto: 'Panel', icono: '🖥️' },
  prueba: { texto: 'Prueba', icono: '🧪' },
}

export const ROLES_MENSAJE: Record<RolMensaje, string> = {
  cliente: 'Cliente',
  asistente: 'Asistente',
  humano: 'Equipo',
  sistema: 'Aviso',
}

/** Nombre para mostrar de una conversación: nombre, teléfono o lo que haya. */
export function nombreDe(c: Pick<Conversacion, 'canal' | 'nombre_contacto' | 'telefono' | 'contacto'>): string {
  if (c.nombre_contacto.trim()) return c.nombre_contacto.trim()
  const tel = telefonoDe(c)
  if (tel) return telefonoBonito(tel)
  if (c.canal === 'whatsapp') return `+${c.contacto}`
  if (c.canal === 'llamada') return 'Llamada sin nombre'
  return 'Prueba del panel'
}

/** Teléfono de 10 dígitos de una conversación, si se conoce (de WhatsApp se saca del wa_id, CONTRATOS 6.5). */
export function telefonoDe(c: Pick<Conversacion, 'canal' | 'telefono' | 'contacto'>): string {
  if (c.telefono) return c.telefono
  if (c.canal === 'whatsapp') {
    const n = c.contacto.replace(/\D/g, '')
    if (n.startsWith('521') && n.length === 13) return n.slice(3)
    if (n.startsWith('52') && n.length === 12) return n.slice(2)
  }
  return ''
}

/** Texto corto del último mensaje según su tipo. */
export function vistaPrevia(texto: string, tipo: string): string {
  if (tipo === 'audio') return `🎤 ${texto || 'Audio'}`
  if (tipo === 'imagen') return `📷 ${texto || 'Foto'}`
  return texto
}
