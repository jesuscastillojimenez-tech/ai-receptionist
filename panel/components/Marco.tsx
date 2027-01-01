'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { useState } from 'react'
import { useSesion } from '../lib/sesion'
import { useAlarma } from '../lib/alarma'
import { diaBonito } from '../lib/fechas'

interface Seccion {
  ruta: string
  nombre: string
  corto: string // Para la barra del celular
  icono: string
}

/** Pantallas del equipo. ADMIN y RECEPCION ven todas (en el demo los dos pueden hacer todo). */
export const SECCIONES: Seccion[] = [
  { ruta: '/hoy', nombre: 'Hoy', corto: 'Hoy', icono: '🏠' },
  { ruta: '/citas', nombre: 'Citas', corto: 'Citas', icono: '📅' },
  { ruta: '/platicas', nombre: 'Pláticas', corto: 'Pláticas', icono: '💬' },
  { ruta: '/negocio', nombre: 'Información del negocio', corto: 'Negocio', icono: '🏥' },
  { ruta: '/probar', nombre: 'Probar', corto: 'Probar', icono: '🧪' },
]

function seccionDe(ruta: string): Seccion | undefined {
  return SECCIONES.find(s => ruta === s.ruta || ruta.startsWith(`${s.ruta}/`))
}

const CLAVE_TEMA = 'recepcion:tema'

/** Claro u oscuro; se recuerda en este aparato. */
function useTema() {
  const [oscuro, setOscuro] = useState(() => {
    try { return localStorage.getItem(CLAVE_TEMA) === 'oscuro' } catch { return false }
  })
  const alternar = () => {
    setOscuro(v => {
      try { localStorage.setItem(CLAVE_TEMA, v ? 'claro' : 'oscuro') } catch {}
      return !v
    })
  }
  return { oscuro, alternar }
}

/** Botón para que el navegador deje sonar las urgencias. */
function BotonSonido() {
  const { sonido, activarSonido, apagarSonido } = useAlarma()
  if (sonido === 'activo') {
    return (
      <button
        onClick={apagarSonido}
        title="El sonido de urgencias está activado. Toca para apagarlo."
        aria-label="Apagar el sonido de urgencias"
        className="px-3 py-2 rounded-xl text-base border border-stone-200 hover:bg-stone-100"
      >
        🔔
      </button>
    )
  }
  return (
    <button
      onClick={activarSonido}
      title="Sin sonido, las urgencias no suenan"
      className="px-3 py-2 rounded-xl text-sm font-bold text-white bg-red-600 hover:bg-red-700 animate-pulse whitespace-nowrap"
    >
      🔇 <span className="hidden sm:inline">Activar sonido</span><span className="sm:hidden">Sonido</span>
    </button>
  )
}

/** Encabezado + pestañas comunes a todas las pantallas del equipo. */
export function Marco({ children }: { children: React.ReactNode }) {
  const { perfil, cerrarSesion } = useSesion()
  const { urgencias } = useAlarma()
  const ruta = usePathname()
  const { oscuro, alternar } = useTema()
  const actual = seccionDe(ruta)

  return (
    <div className={`min-h-screen bg-stone-100 text-stone-900 ${oscuro ? 'oscuro' : ''}`}>
      <header className="sticky top-0 z-30 bg-white/95 backdrop-blur border-b border-stone-200">
        <div className="max-w-6xl mx-auto px-4 py-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div className="h-10 w-10 shrink-0 rounded-xl bg-teal-600 flex items-center justify-center text-xl" aria-hidden="true">🐾</div>
            <div className="min-w-0">
              <p className="font-bold text-lg leading-tight truncate">{perfil.negocio}</p>
              <p className="text-sm text-stone-500 truncate">
                {diaBonito(new Date().toISOString(), perfil.zona_horaria, true)}
                {perfil.nombre ? ` · ${perfil.nombre}` : ''}
              </p>
            </div>
          </div>
          <div className="flex shrink-0 gap-2">
            <BotonSonido />
            <button
              onClick={alternar}
              aria-label={oscuro ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro'}
              title={oscuro ? 'Modo claro' : 'Modo oscuro'}
              className="px-3 py-2 rounded-xl text-base border border-stone-200 hover:bg-stone-100"
            >
              {oscuro ? '☀️' : '🌙'}
            </button>
            <button
              onClick={cerrarSesion}
              className="px-4 py-2 rounded-xl text-sm font-semibold text-stone-600 hover:bg-stone-100 border border-stone-200"
            >
              Salir
            </button>
          </div>
        </div>

        {/* Pestañas en computadora y tablet */}
        <nav className="hidden sm:block max-w-6xl mx-auto px-4" aria-label="Pantallas">
          <ul className="flex gap-1 -mb-px overflow-x-auto">
            {SECCIONES.map(s => {
              const activa = actual?.ruta === s.ruta
              return (
                <li key={s.ruta}>
                  <Link
                    href={s.ruta}
                    aria-current={activa ? 'page' : undefined}
                    className={`flex items-center gap-2 px-4 py-3 text-base font-semibold border-b-4 whitespace-nowrap transition-colors ${
                      activa ? 'border-teal-600 text-teal-700' : 'border-transparent text-stone-500 hover:text-stone-900'
                    }`}
                  >
                    <span aria-hidden="true">{s.icono}</span>
                    {s.nombre}
                  </Link>
                </li>
              )
            })}
          </ul>
        </nav>
      </header>

      {/* En las demás pantallas, una urgencia nueva se ve arriba (en Hoy ya sale en grande) */}
      {urgencias.length > 0 && actual?.ruta !== '/hoy' && (
        <div className="bg-red-600 text-white">
          <div className="max-w-6xl mx-auto px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <p className="text-lg font-bold">
              🚨 {urgencias.length === 1 ? 'Hay una urgencia sin atender' : `Hay ${urgencias.length} urgencias sin atender`}
            </p>
            <Link href="/hoy" className="self-start sm:self-auto px-5 py-2.5 rounded-xl bg-white text-red-700 font-bold hover:bg-red-50">
              Ver urgencias
            </Link>
          </div>
        </div>
      )}

      <main className="max-w-6xl mx-auto px-4 py-6 pb-28 sm:pb-10">{children}</main>

      {/* Barra inferior en el celular, como en las apps */}
      <nav className="sm:hidden fixed bottom-0 inset-x-0 z-30 bg-white border-t border-stone-200 pb-[env(safe-area-inset-bottom)]" aria-label="Pantallas">
        <ul className="grid" style={{ gridTemplateColumns: `repeat(${SECCIONES.length}, minmax(0, 1fr))` }}>
          {SECCIONES.map(s => {
            const activa = actual?.ruta === s.ruta
            return (
              <li key={s.ruta}>
                <Link
                  href={s.ruta}
                  aria-current={activa ? 'page' : undefined}
                  className={`flex flex-col items-center gap-0.5 py-2 text-xs font-semibold ${activa ? 'text-teal-700' : 'text-stone-500'}`}
                >
                  <span className="text-2xl leading-none" aria-hidden="true">{s.icono}</span>
                  <span className="truncate max-w-full px-1">{s.corto}</span>
                </Link>
              </li>
            )
          })}
        </ul>
      </nav>
    </div>
  )
}
