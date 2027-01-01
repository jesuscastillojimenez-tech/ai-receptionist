'use client'

import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { supabase } from './supabase'
import { useSesion } from './sesion'
import { useTiempoReal } from './tiempoReal'
import { COLUMNAS_URGENCIA, type Urgencia } from './tipos'

/**
 * Urgencias nuevas y su sonido, para todas las pantallas: aunque estés en Citas, si entra una urgencia suena
 * y sale el aviso rojo. El sonido se repite hasta que alguien pulsa "Ya la atendí".
 *
 * El navegador no deja sonar nada hasta que la persona hace clic en la página; por eso está el botón
 * "Activar sonido". El sonido se genera con Web Audio (no hay archivos de audio).
 */

export type EstadoSonido = 'apagado' | 'activo'

interface ValorAlarma {
  urgencias: Urgencia[]
  cargando: boolean
  sinConexion: boolean
  sonido: EstadoSonido
  activarSonido: () => void
  apagarSonido: () => void
  marcarAtendida: (id: string) => Promise<boolean>
  recargar: () => Promise<void>
}

const ContextoAlarma = createContext<ValorAlarma | null>(null)

export function useAlarma(): ValorAlarma {
  const valor = useContext(ContextoAlarma)
  if (!valor) throw new Error('useAlarma debe usarse dentro de <ProveedorAlarma>')
  return valor
}

const CLAVE_SONIDO = 'recepcion:sonido'
const CADA_MS = 3000

type ConstructorAudio = typeof AudioContext

function crearContexto(): AudioContext | null {
  if (typeof window === 'undefined') return null
  const Constructor: ConstructorAudio | undefined =
    window.AudioContext ?? (window as unknown as { webkitAudioContext?: ConstructorAudio }).webkitAudioContext
  return Constructor ? new Constructor() : null
}

/** Toca una sirena corta de cuatro tonos (agudo-grave-agudo-grave). */
function tocarSirena(ctx: AudioContext) {
  const t0 = ctx.currentTime + 0.02
  const tonos: [number, number][] = [[988, 0], [740, 0.3], [988, 0.6], [740, 0.9]]
  for (const [frecuencia, cuando] of tonos) {
    const osc = ctx.createOscillator()
    const volumen = ctx.createGain()
    osc.type = 'square'
    osc.frequency.value = frecuencia
    volumen.gain.setValueAtTime(0.0001, t0 + cuando)
    volumen.gain.exponentialRampToValueAtTime(0.25, t0 + cuando + 0.02)
    volumen.gain.exponentialRampToValueAtTime(0.0001, t0 + cuando + 0.26)
    osc.connect(volumen).connect(ctx.destination)
    osc.start(t0 + cuando)
    osc.stop(t0 + cuando + 0.28)
  }
}

/** Un "ding" suave para confirmar que el sonido quedó activado. */
function tocarPrueba(ctx: AudioContext) {
  const t0 = ctx.currentTime + 0.02
  const osc = ctx.createOscillator()
  const volumen = ctx.createGain()
  osc.type = 'sine'
  osc.frequency.value = 880
  volumen.gain.setValueAtTime(0.0001, t0)
  volumen.gain.exponentialRampToValueAtTime(0.3, t0 + 0.02)
  volumen.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.5)
  osc.connect(volumen).connect(ctx.destination)
  osc.start(t0)
  osc.stop(t0 + 0.55)
}

export function ProveedorAlarma({ children }: { children: React.ReactNode }) {
  const { perfil, sesion } = useSesion()
  const [urgencias, setUrgencias] = useState<Urgencia[]>([])
  const [cargando, setCargando] = useState(true)
  const [sinConexion, setSinConexion] = useState(false)
  const [sonido, setSonido] = useState<EstadoSonido>('apagado')
  const contexto = useRef<AudioContext | null>(null)

  const recargar = useCallback(async () => {
    const { data, error } = await supabase
      .from('urgencias')
      .select(COLUMNAS_URGENCIA)
      .eq('negocio_id', perfil.negocio_id)
      .eq('estado', 'NUEVA')
      .order('created_at', { ascending: false })
    setCargando(false)
    if (error) {
      setSinConexion(true)
      return
    }
    setSinConexion(false)
    setUrgencias((data as Urgencia[]) ?? [])
  }, [perfil.negocio_id])

  useTiempoReal([{ tabla: 'urgencias' }], perfil.negocio_id, recargar, 20_000)

  const activarSonido = useCallback(() => {
    if (!contexto.current) contexto.current = crearContexto()
    const ctx = contexto.current
    if (!ctx) return
    ctx.resume().then(() => {
      if (ctx.state !== 'running') return
      setSonido('activo')
      tocarPrueba(ctx)
      try { localStorage.setItem(CLAVE_SONIDO, 'si') } catch {}
    }).catch(() => {})
  }, [])

  const apagarSonido = useCallback(() => {
    setSonido('apagado')
    try { localStorage.setItem(CLAVE_SONIDO, 'no') } catch {}
  }, [])

  // Si en este aparato ya habían activado el sonido, se vuelve a activar con el primer clic o tecla
  useEffect(() => {
    let querian = false
    try { querian = localStorage.getItem(CLAVE_SONIDO) === 'si' } catch {}
    if (!querian) return
    const alTocar = () => {
      activarSonido()
      quitar()
    }
    const quitar = () => {
      window.removeEventListener('pointerdown', alTocar)
      window.removeEventListener('keydown', alTocar)
    }
    window.addEventListener('pointerdown', alTocar)
    window.addEventListener('keydown', alTocar)
    return quitar
  }, [activarSonido])

  // La sirena se repite mientras haya urgencias nuevas y el sonido esté activo
  const hayUrgencias = urgencias.length > 0
  useEffect(() => {
    const ctx = contexto.current
    if (!hayUrgencias || sonido !== 'activo' || !ctx) return
    const sonar = () => { if (ctx.state === 'running') tocarSirena(ctx) }
    sonar()
    const intervalo = setInterval(sonar, CADA_MS)
    return () => clearInterval(intervalo)
  }, [hayUrgencias, sonido])

  // El título de la pestaña también avisa, por si el panel está detrás de otra ventana
  useEffect(() => {
    if (!hayUrgencias) return
    const original = document.title
    document.title = `🚨 (${urgencias.length}) Urgencia · ${original}`
    return () => { document.title = original }
  }, [hayUrgencias, urgencias.length])

  useEffect(() => () => { contexto.current?.close().catch(() => {}) }, [])

  const marcarAtendida = useCallback(async (id: string) => {
    const { error } = await supabase
      .from('urgencias')
      .update({ estado: 'ATENDIDA', atendida_por: sesion.user.id, atendida_en: new Date().toISOString() })
      .eq('id', id)
      .eq('estado', 'NUEVA')
    if (error) return false
    setUrgencias(prev => prev.filter(u => u.id !== id))
    return true
  }, [sesion.user.id])

  return (
    <ContextoAlarma.Provider value={{ urgencias, cargando, sinConexion, sonido, activarSonido, apagarSonido, marcarAtendida, recargar }}>
      {children}
    </ContextoAlarma.Provider>
  )
}
