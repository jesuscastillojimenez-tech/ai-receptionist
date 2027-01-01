'use client'

import { useEffect, useRef, useState } from 'react'
import { supabase, supabaseConfigurado } from './supabase'

/** Tablas que la base manda en tiempo real (CONTRATOS.md 3.5). */
export type TablaEnVivo = 'mensajes' | 'conversaciones' | 'citas' | 'urgencias' | 'pendientes'

export interface Suscripcion {
  tabla: TablaEnVivo
  /** Filtro de Supabase Realtime, por ejemplo `conversacion_id=eq.<uuid>`. Si no se da, se filtra por negocio. */
  filtro?: string
}

let contador = 0

/**
 * Llama a `cargar` al mostrar la pantalla y cada vez que la función cambia (debe venir de `useCallback`).
 * Se llama en un `setTimeout` para que el estado se cambie fuera del cuerpo del efecto.
 */
export function useAlCargar(cargar: () => void) {
  useEffect(() => {
    const t = setTimeout(() => cargar(), 0)
    return () => clearTimeout(t)
  }, [cargar])
}

/**
 * Llama a `alCambiar`: al empezar (y cada vez que la función cambia, por ejemplo con otro filtro), cuando
 * cambia algo en esas tablas (tiempo real de Supabase), de respaldo cada `cadaMs` (30 s) y al volver a la
 * pestaña. RLS decide qué cambios llegan; además se filtra por negocio.
 * Devuelve si la conexión en vivo está funcionando.
 */
export function useTiempoReal(
  suscripciones: Suscripcion[],
  negocioId: string,
  alCambiar: () => void,
  cadaMs = 30_000,
): boolean {
  const llamada = useRef(alCambiar)
  const [enVivo, setEnVivo] = useState(false)
  useEffect(() => { llamada.current = alCambiar }, [alCambiar])

  // Primera carga, y otra vez cada vez que cambia la función (por ejemplo, al cambiar un filtro)
  useAlCargar(alCambiar)

  const clave = suscripciones.map(s => `${s.tabla}|${s.filtro ?? ''}`).join(',')

  useEffect(() => {
    let espera: ReturnType<typeof setTimeout> | null = null
    // Varios cambios juntos (por ejemplo, un mensaje y la conversación) se juntan en una sola recarga
    const avisar = () => {
      if (espera) clearTimeout(espera)
      espera = setTimeout(() => llamada.current(), 350)
    }

    let canal: ReturnType<typeof supabase.channel> | null = null
    if (supabaseConfigurado && clave) {
      contador += 1
      canal = supabase.channel(`panel-${contador}-${Date.now()}`)
      for (const parte of clave.split(',')) {
        const [tabla, filtro] = parte.split('|')
        canal = canal.on(
          'postgres_changes',
          { event: '*', schema: 'public', table: tabla, filter: filtro || `negocio_id=eq.${negocioId}` },
          avisar,
        )
      }
      let yaConecto = false
      canal.subscribe(estado => {
        setEnVivo(estado === 'SUBSCRIBED')
        // Si la conexión se cayó y volvió, recargamos por si nos perdimos algo
        if (estado === 'SUBSCRIBED') {
          if (yaConecto) avisar()
          yaConecto = true
        }
      })
    }

    const intervalo = setInterval(() => llamada.current(), cadaMs)
    const alVolver = () => { if (document.visibilityState === 'visible') avisar() }
    document.addEventListener('visibilitychange', alVolver)

    return () => {
      if (espera) clearTimeout(espera)
      clearInterval(intervalo)
      document.removeEventListener('visibilitychange', alVolver)
      if (canal) supabase.removeChannel(canal)
    }
  }, [clave, negocioId, cadaMs])

  return enVivo
}
