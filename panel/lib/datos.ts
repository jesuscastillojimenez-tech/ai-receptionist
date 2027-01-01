import { supabase } from './supabase'
import { COLUMNAS_MENSAJE, type Mensaje } from './tipos'

/** El último mensaje de cada conversación (para la vista previa de las listas). */
export async function ultimosMensajes(ids: string[]): Promise<Record<string, Mensaje>> {
  if (ids.length === 0) return {}
  const { data } = await supabase
    .from('mensajes')
    .select(COLUMNAS_MENSAJE)
    .in('conversacion_id', ids)
    .order('created_at', { ascending: false })
    .limit(Math.min(1000, ids.length * 15))
  const resultado: Record<string, Mensaje> = {}
  for (const m of (data as Mensaje[] | null) ?? []) {
    if (!resultado[m.conversacion_id]) resultado[m.conversacion_id] = m
  }
  return resultado
}

/** Texto en sencillo cuando Supabase no contesta o no deja. */
export function textoErrorBase(error: { message?: string; code?: string } | null | undefined, accion = 'cargar los datos'): string {
  if (!error) return ''
  if (error.code === '42501' || /permission|policy/i.test(error.message ?? '')) return `No tienes permiso para ${accion}.`
  if (/fetch|network|Failed/i.test(error.message ?? '')) return `No hay conexión con la base de datos; no se pudo ${accion}. Revisa el internet.`
  return `No se pudo ${accion}. Intenta otra vez.`
}
