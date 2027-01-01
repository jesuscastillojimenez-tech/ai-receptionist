'use client'

import { useState } from 'react'
import { supabase } from '../../lib/supabase'
import { textoErrorBase } from '../../lib/datos'
import type { PreguntaFrecuente } from '../../lib/tipos'
import { Campo, Etiqueta, Interruptor, Tarjeta, estiloBoton, estiloCampo } from '../ui'

type Avisar = (texto: string, tipo?: 'ok' | 'error') => void

function FormularioPregunta({ inicial, esNueva, alGuardar, alCancelar }: {
  inicial: { pregunta: string; respuesta: string }
  esNueva: boolean
  alGuardar: (p: { pregunta: string; respuesta: string }) => Promise<string | null>
  alCancelar: () => void
}) {
  const [f, setF] = useState(inicial)
  const [error, setError] = useState<string | null>(null)
  const [guardando, setGuardando] = useState(false)

  async function enviar(e: React.FormEvent) {
    e.preventDefault()
    const limpia = { pregunta: f.pregunta.trim(), respuesta: f.respuesta.trim() }
    if (!limpia.pregunta || !limpia.respuesta) return setError('Escribe la pregunta y la respuesta.')
    setError(null)
    setGuardando(true)
    const fallo = await alGuardar(limpia)
    setGuardando(false)
    if (fallo) setError(fallo)
  }

  return (
    <form onSubmit={enviar} className="p-4 rounded-2xl bg-stone-50 border border-stone-200 space-y-3">
      <Campo etiqueta="Pregunta">
        <input value={f.pregunta} required className={estiloCampo} placeholder="¿Tienen estacionamiento?"
          onChange={e => setF(prev => ({ ...prev, pregunta: e.target.value }))} />
      </Campo>
      <Campo etiqueta="Respuesta" ayuda="La recepcionista la usa tal cual o con sus palabras.">
        <textarea value={f.respuesta} rows={3} required className={estiloCampo}
          onChange={e => setF(prev => ({ ...prev, respuesta: e.target.value }))} />
      </Campo>
      {error && <p role="alert" className="text-base font-semibold text-red-700">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <button type="submit" disabled={guardando} className={estiloBoton.principal}>{guardando ? 'Guardando…' : esNueva ? 'Agregar pregunta' : 'Guardar'}</button>
        <button type="button" onClick={alCancelar} className={estiloBoton.secundario}>Cancelar</button>
      </div>
    </form>
  )
}

/** Preguntas frecuentes: agregar, editar, activar y borrar. */
export function Preguntas({ negocioId, inicial, avisar }: { negocioId: string; inicial: PreguntaFrecuente[]; avisar: Avisar }) {
  const [lista, setLista] = useState<PreguntaFrecuente[]>(inicial)
  const [editando, setEditando] = useState<string | null>(null) // id, o 'nueva'

  async function crear(p: { pregunta: string; respuesta: string }): Promise<string | null> {
    const fila = { negocio_id: negocioId, ...p, activa: true, orden: lista.reduce((m, x) => Math.max(m, x.orden), 0) + 1 }
    const { data, error } = await supabase.from('preguntas_frecuentes').insert(fila).select('id, pregunta, respuesta, activa, orden').single()
    if (error) return textoErrorBase(error, 'guardar la pregunta')
    setLista(prev => [...prev, data as PreguntaFrecuente])
    setEditando(null)
    avisar('Pregunta agregada')
    return null
  }

  async function actualizar(q: PreguntaFrecuente, p: { pregunta: string; respuesta: string }): Promise<string | null> {
    const { error } = await supabase.from('preguntas_frecuentes').update(p).eq('id', q.id)
    if (error) return textoErrorBase(error, 'guardar la pregunta')
    setLista(prev => prev.map(x => (x.id === q.id ? { ...x, ...p } : x)))
    setEditando(null)
    avisar('Pregunta guardada')
    return null
  }

  async function alternar(q: PreguntaFrecuente) {
    const activa = !q.activa
    const { error } = await supabase.from('preguntas_frecuentes').update({ activa }).eq('id', q.id)
    if (error) return avisar(textoErrorBase(error, 'cambiar la pregunta'), 'error')
    setLista(prev => prev.map(x => (x.id === q.id ? { ...x, activa } : x)))
    avisar(activa ? 'La recepcionista ya usa esta respuesta' : 'La recepcionista ya no usa esta respuesta')
  }

  async function borrar(q: PreguntaFrecuente) {
    if (!window.confirm(`¿Borrar esta pregunta?\n\n"${q.pregunta}"\n\nNo se puede deshacer. Si solo quieres que no se use, mejor apágala.`)) return
    const { error } = await supabase.from('preguntas_frecuentes').delete().eq('id', q.id)
    if (error) return avisar(textoErrorBase(error, 'borrar la pregunta'), 'error')
    setLista(prev => prev.filter(x => x.id !== q.id))
    avisar('Pregunta borrada')
  }

  const ordenada = [...lista].sort((a, b) => a.orden - b.orden)

  return (
    <Tarjeta>
      <div className="flex flex-wrap items-start justify-between gap-3 mb-3">
        <div>
          <h2 className="text-xl font-bold">Preguntas frecuentes</h2>
          <p className="text-base text-stone-600">Respuestas que la recepcionista da tal cual: estacionamiento, formas de pago, qué traer…</p>
        </div>
        {editando !== 'nueva' && <button onClick={() => setEditando('nueva')} className={estiloBoton.principal}>➕ Agregar pregunta</button>}
      </div>

      {editando === 'nueva' && (
        <div className="mb-3">
          <FormularioPregunta inicial={{ pregunta: '', respuesta: '' }} esNueva alGuardar={crear} alCancelar={() => setEditando(null)} />
        </div>
      )}

      {ordenada.length === 0 ? (
        <p className="text-base text-stone-500">Todavía no hay preguntas frecuentes.</p>
      ) : (
        <ul className="divide-y divide-stone-100">
          {ordenada.map(q => (
            <li key={q.id} className="py-3">
              {editando === q.id ? (
                <FormularioPregunta inicial={{ pregunta: q.pregunta, respuesta: q.respuesta }} esNueva={false}
                  alGuardar={p => actualizar(q, p)} alCancelar={() => setEditando(null)} />
              ) : (
                <div className={`flex flex-col sm:flex-row sm:items-start gap-3 ${q.activa ? '' : 'opacity-60'}`}>
                  <div className="min-w-0 flex-1">
                    <p className="text-lg font-bold">
                      {q.pregunta} {!q.activa && <Etiqueta clase="bg-stone-100 text-stone-600 border-stone-300">Apagada</Etiqueta>}
                    </p>
                    <p className="text-base text-stone-700 whitespace-pre-line">{q.respuesta}</p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <Interruptor encendido={q.activa} onCambiar={() => alternar(q)} etiqueta={`Usar la respuesta: ${q.pregunta}`} />
                    <button onClick={() => setEditando(q.id)} className={estiloBoton.chico}>Editar</button>
                    <button onClick={() => borrar(q)} className={estiloBoton.chicoPeligro}>Borrar</button>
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
