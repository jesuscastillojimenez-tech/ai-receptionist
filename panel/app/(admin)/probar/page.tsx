'use client'

import Link from 'next/link'
import { useEffect, useRef, useState } from 'react'
import { llamarApi, textoError } from '../../../lib/api'
import { useSesion } from '../../../lib/sesion'
import { Alerta, Encabezado, estiloBoton, estiloCampo } from '../../../components/ui'

interface RespuestaProbar { conversacion_id: string; respuesta: string; accion: 'SEGUIR' | 'TRANSFERIR' | 'COLGAR' | string }

interface Linea { rol: 'cliente' | 'asistente' | 'aviso'; texto: string }

interface Guardado { conversacionId: string | null; lineas: Linea[] }

const CLAVE = 'recepcion:probar'

const EJEMPLOS = [
  '¿Cuánto cuesta la consulta?',
  'Quiero una cita para vacunar a mi perro mañana',
  '¿Abren el domingo?',
  'Mi perro se comió un chocolate',
]

function leerGuardado(): Guardado {
  try {
    const crudo = sessionStorage.getItem(CLAVE)
    if (crudo) {
      const g = JSON.parse(crudo) as Guardado
      if (Array.isArray(g.lineas)) return { conversacionId: g.conversacionId ?? null, lineas: g.lineas }
    }
  } catch {}
  return { conversacionId: null, lineas: [] }
}

export default function PantallaProbar() {
  const { perfil } = useSesion()
  const asistente = perfil.nombre_asistente
  const [inicial] = useState(leerGuardado)
  const [conversacionId, setConversacionId] = useState<string | null>(inicial.conversacionId)
  const [lineas, setLineas] = useState<Linea[]>(inicial.lineas)
  const [texto, setTexto] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const caja = useRef<HTMLUListElement | null>(null)

  // La prueba se recuerda mientras la pestaña esté abierta (por si vas a otra pantalla y regresas)
  useEffect(() => {
    try { sessionStorage.setItem(CLAVE, JSON.stringify({ conversacionId, lineas })) } catch {}
  }, [conversacionId, lineas])

  useEffect(() => {
    if (caja.current) caja.current.scrollTop = caja.current.scrollHeight
  }, [lineas.length, enviando])

  async function enviar(mensaje: string) {
    const limpio = mensaje.trim()
    if (!limpio || enviando) return
    setEnviando(true)
    setError(null)
    setTexto('')
    setLineas(prev => [...prev, { rol: 'cliente', texto: limpio }])
    try {
      const r = await llamarApi<RespuestaProbar>('/api/v1/admin/probar', {
        metodo: 'POST',
        cuerpo: { texto: limpio, conversacion_id: conversacionId },
      })
      setConversacionId(r.conversacion_id || conversacionId)
      const nuevas: Linea[] = []
      if (r.respuesta?.trim()) nuevas.push({ rol: 'asistente', texto: r.respuesta })
      else nuevas.push({
        rol: 'aviso',
        texto: `${asistente} no contestó: esta plática quedó como urgencia o la tomó el equipo. Devuélvela al bot en Pláticas o pulsa "Empezar de nuevo".`,
      })
      if (r.accion === 'TRANSFERIR') nuevas.push({
        rol: 'aviso',
        texto: '🚨 Detectó una urgencia. En WhatsApp avisaría al médico de guardia y se callaría en ese chat; en una llamada, la pasaría al médico. También sale el aviso rojo en Hoy.',
      })
      if (r.accion === 'COLGAR') nuevas.push({ rol: 'aviso', texto: `${asistente} se despidió. Pulsa "Empezar de nuevo" para otra prueba.` })
      setLineas(prev => [...prev, ...nuevas])
    } catch (e) {
      setLineas(prev => prev.slice(0, -1))
      setTexto(limpio)
      setError(textoError(e, 'No se pudo hablar con la recepcionista'))
    } finally {
      setEnviando(false)
    }
  }

  async function empezarDeNuevo() {
    if (lineas.length > 0 && !window.confirm(
      '¿Empezar una plática nueva? Esta se queda guardada en Pláticas como prueba y se cancelan las citas que agendaste en ella.',
    )) return
    setError(null)
    if (conversacionId) {
      // Cierra la prueba y cancela sus citas para que no ocupen horarios reales (CONTRATOS.md 8.2)
      setEnviando(true)
      try {
        await llamarApi<{ ok: boolean; citas_canceladas: number }>(`/api/v1/admin/probar/${conversacionId}/terminar`, { metodo: 'POST' })
      } catch (e) {
        setEnviando(false)
        return setError(textoError(e, 'No se pudo cerrar la prueba'))
      }
      setEnviando(false)
    }
    setConversacionId(null)
    setLineas([])
    setTexto('')
  }

  return (
    <>
      <Encabezado titulo="Probar" descripcion={`Platica con ${asistente} como si fueras un cliente de WhatsApp. No se manda nada a ningún celular.`}>
        <button onClick={empezarDeNuevo} disabled={enviando} className={estiloBoton.secundario}>🔄 Empezar de nuevo</button>
      </Encabezado>

      <Alerta tono="alerta" className="mb-4">
        <strong>Ojo:</strong> si en la prueba agendas una cita, se guarda de verdad en la agenda con origen &quot;Prueba&quot; y ocupa ese horario
        hasta que toques &quot;Empezar de nuevo&quot;, que la cancela. También puedes cancelarla en <Link href="/citas" className="font-bold underline">Citas</Link>.
      </Alerta>

      <section className="bg-white rounded-2xl border border-stone-200 overflow-hidden" aria-label="Chat de prueba">
        <ul ref={caja} className="px-4 py-4 space-y-3 h-[55vh] min-h-72 overflow-y-auto" aria-live="polite">
          {lineas.length === 0 && (
            <li className="py-8 text-center">
              <p className="text-5xl" aria-hidden="true">🐶</p>
              <p className="mt-3 text-xl font-bold text-stone-700">Escribe como si fueras un cliente</p>
              <p className="mt-1 mb-4 text-base text-stone-500">O toca un ejemplo:</p>
              <div className="flex flex-wrap justify-center gap-2">
                {EJEMPLOS.map(e => (
                  <button key={e} onClick={() => enviar(e)} disabled={enviando} className={estiloBoton.chico}>{e}</button>
                ))}
              </div>
            </li>
          )}
          {lineas.map((l, i) => l.rol === 'aviso' ? (
            <li key={i} className="flex justify-center">
              <p className="max-w-[90%] px-3 py-2 rounded-xl bg-amber-50 border border-amber-200 text-base text-amber-900 text-center">{l.texto}</p>
            </li>
          ) : (
            <li key={i} className={`flex ${l.rol === 'cliente' ? 'justify-end' : 'justify-start'}`}>
              <div className={`max-w-[85%] px-4 py-2.5 rounded-2xl border ${l.rol === 'cliente' ? 'bg-green-50 border-green-200' : 'bg-teal-50 border-teal-200'}`}>
                <p className="text-sm font-bold text-stone-500">{l.rol === 'cliente' ? 'Tú (cliente)' : asistente}</p>
                <p className="text-base text-stone-900 whitespace-pre-wrap break-words">{l.texto}</p>
              </div>
            </li>
          ))}
          {enviando && (
            <li className="flex justify-start">
              <p className="px-4 py-2.5 rounded-2xl bg-teal-50 border border-teal-200 text-base text-stone-500 animate-pulse">{asistente} está escribiendo…</p>
            </li>
          )}
        </ul>

        <form onSubmit={e => { e.preventDefault(); enviar(texto) }} className="px-4 py-3 border-t border-stone-200 space-y-2">
          {error && <p role="alert" className="p-3 rounded-xl bg-red-50 border border-red-200 text-base font-semibold text-red-800">{error}</p>}
          <div className="flex gap-2 items-end">
            <label className="sr-only" htmlFor="texto-prueba">Tu mensaje</label>
            <textarea
              id="texto-prueba"
              value={texto}
              onChange={e => setTexto(e.target.value)}
              onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); enviar(texto) } }}
              rows={2}
              placeholder="Escribe tu mensaje…"
              className={`${estiloCampo} resize-none`}
            />
            <button type="submit" disabled={enviando || !texto.trim()} className={estiloBoton.principal}>Mandar</button>
          </div>
          {conversacionId && (
            <p className="text-sm text-stone-500">
              Esta prueba también se ve en <Link href={`/platicas?c=${conversacionId}`} className="font-semibold text-teal-700 underline">Pláticas</Link>.
            </p>
          )}
        </form>
      </section>
    </>
  )
}
