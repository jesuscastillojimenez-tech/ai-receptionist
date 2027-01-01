'use client'

import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { usePathname, useRouter } from 'next/navigation'
import type { Session } from '@supabase/supabase-js'
import { supabase } from './supabase'
import { Cargando } from '../components/ui'

export interface Perfil {
  negocio_id: string
  /** ADMIN o RECEPCION. En el demo los dos pueden hacer todo. */
  rol: 'ADMIN' | 'RECEPCION' | string
  /** Nombre de la persona que entró (puede venir vacío). */
  nombre: string
  negocio: string
  zona_horaria: string
  nombre_asistente: string
}

interface ValorSesion {
  sesion: Session
  perfil: Perfil
  /** Vuelve a leer el nombre del negocio, la zona y el nombre de la asistente (después de editarlos). */
  recargarPerfil: () => Promise<void>
  cerrarSesion: () => Promise<void>
}

const ContextoSesion = createContext<ValorSesion | null>(null)

export function useSesion(): ValorSesion {
  const valor = useContext(ContextoSesion)
  if (!valor) throw new Error('useSesion debe usarse dentro de <Protegido>')
  return valor
}

interface FilaPerfil {
  negocio_id: string
  rol: string
  nombre: string
  negocios: { nombre: string; zona_horaria: string; nombre_asistente: string } | null
}

async function leerPerfil(userId: string): Promise<Perfil | null> {
  const { data, error } = await supabase
    .from('perfiles_usuarios')
    .select('negocio_id, rol, nombre, negocios ( nombre, zona_horaria, nombre_asistente )')
    .eq('user_id', userId)
    .limit(1)
    .maybeSingle()
  if (error || !data) return null
  const fila = data as unknown as FilaPerfil
  return {
    negocio_id: fila.negocio_id,
    rol: String(fila.rol).toUpperCase(),
    nombre: fila.nombre ?? '',
    negocio: fila.negocios?.nombre || 'Mi veterinaria',
    zona_horaria: fila.negocios?.zona_horaria || 'America/Mexico_City',
    nombre_asistente: fila.negocios?.nombre_asistente || 'Lucía',
  }
}

/** Envuelve las pantallas del equipo: sin sesión manda a /login. */
export function Protegido({ children }: { children: React.ReactNode }) {
  const router = useRouter()
  const ruta = usePathname()
  const rutaActual = useRef(ruta)
  const [sesion, setSesion] = useState<Session | null>(null)
  const [perfil, setPerfil] = useState<Perfil | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => { rutaActual.current = ruta }, [ruta])

  useEffect(() => {
    let activo = true

    async function cargar(s: Session | null) {
      if (!s) {
        router.replace(`/login?siguiente=${encodeURIComponent(rutaActual.current)}`)
        return
      }
      const p = await leerPerfil(s.user.id)
      if (!activo) return
      if (!p) {
        setError('Tu usuario no tiene una veterinaria asignada, o no hay conexión con la base de datos. Pide al administrador que te dé acceso.')
        return
      }
      setSesion(s)
      setPerfil(p)
    }

    supabase.auth.getSession().then(({ data }) => cargar(data.session))
    const { data: suscripcion } = supabase.auth.onAuthStateChange((_evento, s) => {
      if (!s) router.replace('/login')
      else setSesion(s)
    })
    return () => {
      activo = false
      suscripcion.subscription.unsubscribe()
    }
  }, [router])

  const recargarPerfil = useCallback(async () => {
    if (!sesion) return
    const p = await leerPerfil(sesion.user.id)
    if (p) setPerfil(p)
  }, [sesion])

  if (error) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center gap-4 bg-stone-100 text-stone-800 text-lg p-6 text-center">
        <p className="max-w-lg">{error}</p>
        <button onClick={() => supabase.auth.signOut()} className="px-5 py-3 rounded-xl bg-white border border-stone-300 text-base font-semibold">
          Cerrar sesión
        </button>
      </div>
    )
  }

  if (!sesion || !perfil) {
    return (
      <div className="min-h-screen bg-stone-100">
        <Cargando />
      </div>
    )
  }

  return (
    <ContextoSesion.Provider value={{ sesion, perfil, recargarPerfil, cerrarSesion: async () => { await supabase.auth.signOut() } }}>
      {children}
    </ContextoSesion.Provider>
  )
}
