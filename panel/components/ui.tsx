'use client'

import { useCallback, useEffect, useRef, useState } from 'react'

/** Título de cada pantalla, con explicación corta y botones a la derecha. */
export function Encabezado({ titulo, descripcion, children }: { titulo: string; descripcion?: string; children?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
      <div>
        <h1 className="text-3xl font-bold text-stone-900">{titulo}</h1>
        {descripcion && <p className="mt-1 text-base text-stone-600">{descripcion}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  )
}

/** Número grande con su etiqueta (pláticas de hoy, citas, etc.). */
export function Dato({ etiqueta, valor, detalle, tono = 'normal' }: {
  etiqueta: string
  valor: React.ReactNode
  detalle?: string
  tono?: 'normal' | 'bien' | 'alerta' | 'mal'
}) {
  const colores = { normal: 'text-stone-900', bien: 'text-green-700', alerta: 'text-amber-700', mal: 'text-red-700' }
  return (
    <div className="bg-white rounded-2xl border border-stone-200 p-4">
      <p className="text-sm font-semibold text-stone-500">{etiqueta}</p>
      <p className={`mt-1 text-3xl font-bold ${colores[tono]}`}>{valor}</p>
      {detalle && <p className="mt-1 text-sm text-stone-500">{detalle}</p>}
    </div>
  )
}

/** Caja blanca para agrupar contenido. */
export function Tarjeta({ children, className = '' }: { children: React.ReactNode; className?: string }) {
  return <section className={`bg-white rounded-2xl border border-stone-200 p-5 ${className}`}>{children}</section>
}

export function Vacio({ icono, titulo, texto }: { icono: string; titulo: string; texto: string }) {
  return (
    <div className="py-14 px-4 text-center bg-white rounded-2xl border border-dashed border-stone-300">
      <p className="text-5xl" aria-hidden="true">{icono}</p>
      <p className="mt-3 text-xl font-bold text-stone-700">{titulo}</p>
      <p className="mt-1 text-base text-stone-500">{texto}</p>
    </div>
  )
}

/** Rueda de "cargando". */
export function Cargando({ texto }: { texto?: string }) {
  return (
    <div className="py-24 flex flex-col items-center gap-3" role="status" aria-live="polite">
      <div className="animate-spin rounded-full h-10 w-10 border-b-2 border-teal-600" />
      <p className="text-base text-stone-500">{texto ?? 'Cargando…'}</p>
    </div>
  )
}

/** Aviso que se queda en pantalla (no se quita solo), por ejemplo "no hay conexión". */
export function Alerta({ tono = 'mal', children, className = '' }: { tono?: 'mal' | 'alerta' | 'info'; children: React.ReactNode; className?: string }) {
  const clases = {
    mal: 'bg-red-50 border-red-200 text-red-900',
    alerta: 'bg-amber-50 border-amber-200 text-amber-900',
    info: 'bg-teal-50 border-teal-200 text-teal-900',
  }
  return <div role={tono === 'mal' ? 'alert' : 'status'} className={`p-4 rounded-2xl border text-base ${clases[tono]} ${className}`}>{children}</div>
}

/** Etiqueta redonda de color (estado, canal). */
export function Etiqueta({ clase, children }: { clase: string; children: React.ReactNode }) {
  return <span className={`inline-flex items-center gap-1 shrink-0 px-2.5 py-0.5 rounded-full border text-sm font-bold whitespace-nowrap ${clase}`}>{children}</span>
}

/** Botones para elegir una opción (filtros como Hoy / Mañana). */
export function Selector<T extends string>({ opciones, valor, onCambiar, etiqueta }: {
  opciones: { valor: T; texto: string }[]
  valor: T
  onCambiar: (v: T) => void
  etiqueta: string
}) {
  return (
    <div role="radiogroup" aria-label={etiqueta} className="inline-flex flex-wrap gap-1 p-1 rounded-2xl bg-white border border-stone-200">
      {opciones.map(o => {
        const activa = o.valor === valor
        return (
          <button
            key={o.valor}
            type="button"
            role="radio"
            aria-checked={activa}
            onClick={() => onCambiar(o.valor)}
            className={`px-4 py-2 rounded-xl text-base font-semibold transition-colors ${
              activa ? 'bg-teal-600 text-white' : 'text-stone-600 hover:bg-stone-100'
            }`}
          >
            {o.texto}
          </button>
        )
      })}
    </div>
  )
}

export const estiloBoton = {
  principal: 'px-5 py-3 rounded-xl text-base font-bold text-white bg-teal-600 hover:bg-teal-700 disabled:opacity-50 transition-colors',
  secundario: 'px-5 py-3 rounded-xl text-base font-semibold text-stone-700 bg-white border border-stone-300 hover:bg-stone-50 disabled:opacity-50 transition-colors',
  peligro: 'px-5 py-3 rounded-xl text-base font-semibold text-red-700 bg-white border border-red-200 hover:bg-red-50 disabled:opacity-50 transition-colors',
  chico: 'px-3 py-2 rounded-xl text-base font-semibold text-stone-700 bg-white border border-stone-300 hover:bg-stone-50 disabled:opacity-50 transition-colors',
  chicoPrincipal: 'px-3 py-2 rounded-xl text-base font-bold text-white bg-teal-600 hover:bg-teal-700 disabled:opacity-50 transition-colors',
  chicoPeligro: 'px-3 py-2 rounded-xl text-base font-semibold text-red-700 bg-white border border-red-200 hover:bg-red-50 disabled:opacity-50 transition-colors',
}

/** Clases de las cajas de texto. */
export const estiloCampo =
  'w-full px-4 py-3 rounded-xl bg-white border border-stone-300 text-lg text-stone-900 focus:outline-none focus:border-teal-500 focus:ring-2 focus:ring-teal-200 disabled:opacity-60'

/** Caja de texto con su etiqueta arriba y una ayuda opcional abajo. */
export function Campo({ etiqueta, ayuda, children }: { etiqueta: string; ayuda?: string; children: React.ReactNode }) {
  return (
    <label className="block space-y-1.5">
      <span className="text-base font-semibold text-stone-700">{etiqueta}</span>
      {children}
      {ayuda && <span className="block text-sm text-stone-500">{ayuda}</span>}
    </label>
  )
}

/** Mensaje flotante que se quita solo. */
export function useAviso() {
  const [aviso, setAviso] = useState<{ texto: string; tipo: 'ok' | 'error' } | null>(null)
  const temporizador = useRef<ReturnType<typeof setTimeout> | null>(null)

  const avisar = useCallback((texto: string, tipo: 'ok' | 'error' = 'ok') => {
    if (temporizador.current) clearTimeout(temporizador.current)
    setAviso({ texto, tipo })
    temporizador.current = setTimeout(() => setAviso(null), tipo === 'error' ? 7000 : 4000)
  }, [])

  useEffect(() => () => { if (temporizador.current) clearTimeout(temporizador.current) }, [])

  const elemento = aviso ? (
    <div
      role={aviso.tipo === 'error' ? 'alert' : 'status'}
      className={`fixed z-50 bottom-24 sm:bottom-6 inset-x-4 sm:inset-x-auto sm:right-6 sm:max-w-md px-5 py-4 rounded-2xl text-base font-semibold shadow-lg border ${
        aviso.tipo === 'error' ? 'bg-red-50 border-red-200 text-red-800' : 'bg-green-50 border-green-200 text-green-800'
      }`}
    >
      {aviso.texto}
    </div>
  ) : null

  return { avisar, aviso: elemento }
}

/** Interruptor de encendido/apagado grande y fácil de tocar. */
export function Interruptor({ encendido, onCambiar, etiqueta, deshabilitado = false }: {
  encendido: boolean
  onCambiar: () => void
  etiqueta: string
  deshabilitado?: boolean
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={encendido}
      aria-label={etiqueta}
      onClick={onCambiar}
      disabled={deshabilitado}
      className={`relative h-8 w-14 shrink-0 rounded-full transition-colors disabled:opacity-50 ${encendido ? 'bg-green-600' : 'bg-stone-300'}`}
    >
      <span className={`absolute top-1 h-6 w-6 rounded-full bg-[#ffffff] shadow transition-all ${encendido ? 'left-7' : 'left-1'}`} />
    </button>
  )
}
