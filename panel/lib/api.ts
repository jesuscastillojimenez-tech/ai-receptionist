import { supabase } from './supabase'

const CONFIGURADA = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').replace(/\/$/, '')

/**
 * Dónde está el backend. Si el panel se abre desde otro aparato de la misma red (el celular con el WiFi
 * del local: http://192.168.x.x:3000) y la URL configurada es "localhost", el backend está en esa misma
 * computadora, puerto 8000.
 */
function apiBase(): string {
  if (typeof window === 'undefined' || !/\/\/(localhost|127\.0\.0\.1)(:|\/|$)/.test(CONFIGURADA)) return CONFIGURADA
  const { protocol, hostname } = window.location
  if (hostname === 'localhost' || hostname === '127.0.0.1') return CONFIGURADA
  return `${protocol}//${hostname}:${new URL(CONFIGURADA).port || '8000'}`
}

/** Error del backend con el texto listo para mostrar y el código HTTP (por ejemplo 409). */
export class ErrorApi extends Error {
  constructor(mensaje: string, public estado: number) {
    super(mensaje)
    this.name = 'ErrorApi'
  }
}

const SIN_SERVIDOR = 'No hay comunicación con el servidor de la recepcionista. Revisa que esté encendido.'

/** Texto en palabras sencillas para cada error, usando el `detail` del backend cuando viene. */
function textoDeError(estado: number, detalle: unknown): string {
  if (typeof detalle === 'string' && detalle.trim()) return detalle
  if (estado === 401) return 'Tu sesión se venció. Sal y vuelve a entrar.'
  if (estado === 403) return 'Tu usuario no tiene permiso para esto.'
  if (estado === 404) return 'Ya no se encontró. Recarga la página.'
  if (estado === 422) return 'Faltan datos o hay un dato mal escrito.'
  if (estado >= 500) return 'El servidor tuvo un problema. Intenta otra vez en un momento.'
  return `No se pudo (error ${estado}).`
}

/** Llama al backend FastAPI con el JWT de la sesión actual. Lanza `ErrorApi` con el texto para el usuario. */
export async function llamarApi<T = unknown>(ruta: string, opciones: { metodo?: string; cuerpo?: unknown } = {}): Promise<T> {
  const { data } = await supabase.auth.getSession()
  const token = data.session?.access_token
  let res: Response
  try {
    res = await fetch(`${apiBase()}${ruta}`, {
      method: opciones.metodo ?? 'GET',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: opciones.cuerpo === undefined ? undefined : JSON.stringify(opciones.cuerpo),
    })
  } catch {
    throw new ErrorApi(SIN_SERVIDOR, 0)
  }
  const json = await res.json().catch(() => ({}))
  if (!res.ok) throw new ErrorApi(textoDeError(res.status, (json as { detail?: unknown }).detail), res.status)
  return json as T
}

/** El texto de cualquier error, para mostrarlo al usuario. */
export function textoError(e: unknown, siNoSeSabe = 'Algo falló. Intenta otra vez.'): string {
  if (e instanceof Error && e.message) return e.message
  return siNoSeSabe
}
