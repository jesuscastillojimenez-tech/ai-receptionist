'use client'

import { useState } from 'react'
import { supabase } from '../../lib/supabase'
import { textoErrorBase } from '../../lib/datos'
import { pesos } from '../../lib/fechas'
import type { Servicio } from '../../lib/tipos'
import { Campo, Etiqueta, Interruptor, Tarjeta, estiloBoton, estiloCampo } from '../ui'

type Avisar = (texto: string, tipo?: 'ok' | 'error') => void

/** "Consulta general" → "consulta_general" (sin acentos ni espacios). */
export function claveDe(nombre: string): string {
  return nombre.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '')
    .replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 40)
}

interface Borrador { nombre: string; clave: string; precio: string; minutos: string; descripcion: string }

const VACIO: Borrador = { nombre: '', clave: '', precio: '', minutos: '30', descripcion: '' }

function validar(b: Borrador): string | null {
  if (!b.nombre.trim()) return 'Escribe el nombre del servicio.'
  if (!claveDe(b.clave)) return 'Escribe la clave (por ejemplo: consulta).'
  const precio = Number(b.precio)
  if (b.precio.trim() === '' || !Number.isFinite(precio) || precio < 0) return 'El precio debe ser un número (0 o más).'
  const minutos = Number(b.minutos)
  if (!Number.isInteger(minutos) || minutos <= 0) return 'La duración debe ser un número entero de minutos, mayor que 0.'
  return null
}

function errorAlGuardar(error: { code?: string; message?: string }): string {
  if (error.code === '23505') return 'Ya existe un servicio con esa clave. Usa otra.'
  return textoErrorBase(error, 'guardar el servicio')
}

/** Formulario para agregar o editar un servicio. La clave solo se escribe al crear. */
function FormularioServicio({ inicial, esNuevo, alGuardar, alCancelar }: {
  inicial: Borrador
  esNuevo: boolean
  alGuardar: (b: Borrador) => Promise<string | null>
  alCancelar: () => void
}) {
  const [b, setB] = useState(inicial)
  const [claveTocada, setClaveTocada] = useState(!esNuevo)
  const [error, setError] = useState<string | null>(null)
  const [guardando, setGuardando] = useState(false)

  async function enviar(e: React.FormEvent) {
    e.preventDefault()
    const problema = validar(b)
    if (problema) return setError(problema)
    setError(null)
    setGuardando(true)
    const fallo = await alGuardar({ ...b, clave: claveDe(b.clave) })
    setGuardando(false)
    if (fallo) setError(fallo)
  }

  return (
    <form onSubmit={enviar} className="p-4 rounded-2xl bg-stone-50 border border-stone-200 space-y-3">
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <Campo etiqueta="Nombre del servicio">
          <input value={b.nombre} required className={estiloCampo} placeholder="Consulta general"
            onChange={e => setB(prev => ({ ...prev, nombre: e.target.value, clave: claveTocada ? prev.clave : claveDe(e.target.value) }))} />
        </Campo>
        <Campo etiqueta="Clave" ayuda={esNuevo ? 'Nombre corto interno, sin espacios. No se puede cambiar después.' : 'No se puede cambiar.'}>
          <input value={b.clave} disabled={!esNuevo} className={estiloCampo} placeholder="consulta"
            onChange={e => { setClaveTocada(true); setB(prev => ({ ...prev, clave: e.target.value })) }} />
        </Campo>
        <Campo etiqueta="Precio (pesos)">
          <input value={b.precio} inputMode="decimal" className={estiloCampo} placeholder="450"
            onChange={e => setB(prev => ({ ...prev, precio: e.target.value }))} />
        </Campo>
        <Campo etiqueta="Duración (minutos)" ayuda="Cuánto tiempo ocupa en la agenda.">
          <input value={b.minutos} inputMode="numeric" className={estiloCampo} placeholder="30"
            onChange={e => setB(prev => ({ ...prev, minutos: e.target.value }))} />
        </Campo>
      </div>
      <Campo etiqueta="Descripción" ayuda="Lo que incluye. La recepcionista lo usa para explicar el servicio.">
        <textarea value={b.descripcion} rows={2} className={estiloCampo}
          onChange={e => setB(prev => ({ ...prev, descripcion: e.target.value }))} />
      </Campo>
      {error && <p role="alert" className="text-base font-semibold text-red-700">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <button type="submit" disabled={guardando} className={estiloBoton.principal}>{guardando ? 'Guardando…' : esNuevo ? 'Agregar servicio' : 'Guardar'}</button>
        <button type="button" onClick={alCancelar} className={estiloBoton.secundario}>Cancelar</button>
      </div>
    </form>
  )
}

/** Servicios y precios: agregar, editar y activar/desactivar. Nunca se borran (las citas viejas los usan). */
export function Servicios({ negocioId, inicial, avisar }: { negocioId: string; inicial: Servicio[]; avisar: Avisar }) {
  const [lista, setLista] = useState<Servicio[]>(inicial)
  const [editando, setEditando] = useState<string | null>(null) // id, o 'nuevo'

  async function crear(b: Borrador): Promise<string | null> {
    const fila = {
      negocio_id: negocioId,
      clave: b.clave,
      nombre: b.nombre.trim(),
      precio: Number(b.precio),
      minutos: Number(b.minutos),
      descripcion: b.descripcion.trim(),
      activo: true,
      orden: lista.reduce((m, s) => Math.max(m, s.orden), 0) + 1,
    }
    const { data, error } = await supabase.from('servicios').insert(fila)
      .select('id, clave, nombre, precio, minutos, descripcion, activo, orden').single()
    if (error) return errorAlGuardar(error)
    setLista(prev => [...prev, data as Servicio])
    setEditando(null)
    avisar(`Servicio "${fila.nombre}" agregado`)
    return null
  }

  async function actualizar(s: Servicio, b: Borrador): Promise<string | null> {
    const cambio = { nombre: b.nombre.trim(), precio: Number(b.precio), minutos: Number(b.minutos), descripcion: b.descripcion.trim() }
    const { error } = await supabase.from('servicios').update(cambio).eq('id', s.id)
    if (error) return errorAlGuardar(error)
    setLista(prev => prev.map(x => (x.id === s.id ? { ...x, ...cambio } : x)))
    setEditando(null)
    avisar('Servicio guardado')
    return null
  }

  async function alternar(s: Servicio) {
    const activo = !s.activo
    const { error } = await supabase.from('servicios').update({ activo }).eq('id', s.id)
    if (error) return avisar(textoErrorBase(error, 'cambiar el servicio'), 'error')
    setLista(prev => prev.map(x => (x.id === s.id ? { ...x, activo } : x)))
    avisar(activo ? `"${s.nombre}" se vuelve a ofrecer` : `"${s.nombre}" ya no se ofrece (las citas que ya tiene siguen igual)`)
  }

  const ordenada = [...lista].sort((a, b) => a.orden - b.orden || a.nombre.localeCompare(b.nombre, 'es'))

  return (
    <Tarjeta>
      <div className="flex flex-wrap items-start justify-between gap-3 mb-3">
        <div>
          <h2 className="text-xl font-bold">Servicios y precios</h2>
          <p className="text-base text-stone-600">Lo que la recepcionista puede agendar. Los servicios no se borran: se desactivan.</p>
        </div>
        {editando !== 'nuevo' && (
          <button onClick={() => setEditando('nuevo')} className={estiloBoton.principal}>➕ Agregar servicio</button>
        )}
      </div>

      {editando === 'nuevo' && (
        <div className="mb-3">
          <FormularioServicio inicial={VACIO} esNuevo alGuardar={crear} alCancelar={() => setEditando(null)} />
        </div>
      )}

      {ordenada.length === 0 ? (
        <p className="text-base text-stone-500">Todavía no hay servicios.</p>
      ) : (
        <ul className="divide-y divide-stone-100">
          {ordenada.map(s => (
            <li key={s.id} className="py-3">
              {editando === s.id ? (
                <FormularioServicio
                  inicial={{ nombre: s.nombre, clave: s.clave, precio: String(s.precio), minutos: String(s.minutos), descripcion: s.descripcion }}
                  esNuevo={false}
                  alGuardar={b => actualizar(s, b)}
                  alCancelar={() => setEditando(null)}
                />
              ) : (
                <div className={`flex flex-col sm:flex-row sm:items-center gap-3 ${s.activo ? '' : 'opacity-60'}`}>
                  <div className="min-w-0 flex-1">
                    <p className="flex flex-wrap items-center gap-2">
                      <span className="text-lg font-bold">{s.nombre}</span>
                      <span className="text-lg font-semibold text-teal-700">{pesos(s.precio)}</span>
                      <span className="text-base text-stone-500">· {s.minutos} min</span>
                      {!s.activo && <Etiqueta clase="bg-stone-100 text-stone-600 border-stone-300">No se ofrece</Etiqueta>}
                    </p>
                    {s.descripcion && <p className="text-base text-stone-600">{s.descripcion}</p>}
                    <p className="text-sm text-stone-400">Clave: {s.clave}</p>
                  </div>
                  <div className="flex items-center gap-3 shrink-0">
                    <span className="text-sm text-stone-500">{s.activo ? 'Se ofrece' : 'Apagado'}</span>
                    <Interruptor encendido={s.activo} onCambiar={() => alternar(s)} etiqueta={`Ofrecer ${s.nombre}`} />
                    <button onClick={() => setEditando(s.id)} className={estiloBoton.chico}>Editar</button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </Tarjeta>
  )
}
