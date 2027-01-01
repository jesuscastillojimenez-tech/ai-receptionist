'use client'

import Link from 'next/link'
import { useCallback, useEffect, useRef, useState } from 'react'
import { supabase } from '../lib/supabase'
import { llamarApi, textoError } from '../lib/api'
import { useSesion } from '../lib/sesion'
import { useTiempoReal } from '../lib/tiempoReal'
import { textoErrorBase } from '../lib/datos'
import { CANALES, ESTADOS_CONVERSACION, nombreDe, telefonoDe } from '../lib/estados'
import { cuando, telefonoBonito } from '../lib/fechas'
import { COLUMNAS_CONVERSACION, COLUMNAS_MENSAJE, type Conversacion, type EstadoConversacion, type Mensaje } from '../lib/tipos'
import { Alerta, Cargando, Etiqueta, estiloBoton, estiloCampo } from './ui'

const VEINTICUATRO_HORAS = 24 * 60 * 60 * 1000

/** Burbuja de un mensaje según quién lo escribió. */
function Burbuja({ m, zona, asistente, nombreCliente }: { m: Mensaje; zona: string; asistente: string; nombreCliente: string }) {
  if (m.rol === 'sistema') {
    return (
      <li className="flex justify-center">
        <p className="max-w-[90%] px-3 py-1.5 rounded-xl bg-stone-100 border border-stone-200 text-sm text-stone-600 text-center">
          ℹ️ {m.texto} <span className="text-stone-400">· {cuando(m.created_at, zona)}</span>
        </p>
      </li>
    )
  }
  const opciones = {
    cliente: { lado: 'justify-start', caja: 'bg-white border-stone-200', quien: nombreCliente },
    asistente: { lado: 'justify-end', caja: 'bg-teal-50 border-teal-200', quien: `${asistente} (asistente)` },
    humano: { lado: 'justify-end', caja: 'bg-amber-50 border-amber-200', quien: 'Equipo' },
  }
  const estilos = opciones[m.rol] ?? opciones.cliente
  const prefijo = m.tipo === 'audio' ? '🎤 ' : m.tipo === 'imagen' ? '📷 ' : ''
  const texto = m.texto || (m.tipo === 'audio' ? 'Audio' : m.tipo === 'imagen' ? 'Foto' : '')
  return (
    <li className={`flex ${estilos.lado}`}>
      <div className={`max-w-[85%] px-4 py-2.5 rounded-2xl border ${estilos.caja}`}>
        <p className="text-sm font-bold text-stone-500">{estilos.quien}</p>
        <p className="text-base text-stone-900 whitespace-pre-wrap break-words">{prefijo}{texto}</p>
        <p className="mt-0.5 text-xs text-stone-400 text-right">{cuando(m.created_at, zona)}</p>
      </div>
    </li>
  )
}

/** Detalle de una plática: mensajes en tiempo real, tomar/devolver el chat y escribir (solo WhatsApp). */
export function DetallePlatica({ id, alVolver }: { id: string; alVolver?: () => void }) {
  const { perfil, sesion } = useSesion()
  const zona = perfil.zona_horaria
  const [conv, setConv] = useState<Conversacion | null>(null)
  // Cuándo se leyó la plática: sirve para calcular la ventana de 24 h de WhatsApp sin leer el reloj al dibujar
  const [leidaEn, setLeidaEn] = useState(0)
  const [mensajes, setMensajes] = useState<Mensaje[]>([])
  const [estadoCarga, setEstadoCarga] = useState<'cargando' | 'listo' | 'no_existe' | 'error'>('cargando')
  const [errorCarga, setErrorCarga] = useState('')
  const [texto, setTexto] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [errorEnvio, setErrorEnvio] = useState<string | null>(null)
  const [errorAccion, setErrorAccion] = useState<string | null>(null)
  const [ocupado, setOcupado] = useState(false)
  const caja = useRef<HTMLUListElement | null>(null)
  const vuelta = useRef(0)

  const cargar = useCallback(async () => {
    const mia = ++vuelta.current
    const [c, m] = await Promise.all([
      supabase.from('conversaciones').select(COLUMNAS_CONVERSACION).eq('id', id).maybeSingle(),
      supabase.from('mensajes').select(COLUMNAS_MENSAJE).eq('conversacion_id', id).order('created_at', { ascending: false }).limit(300),
    ])
    if (mia !== vuelta.current) return
    if (c.error || m.error) {
      setErrorCarga(textoErrorBase(c.error || m.error, 'cargar la plática'))
      setEstadoCarga(prev => (prev === 'listo' ? 'listo' : 'error'))
      return
    }
    if (!c.data) {
      setEstadoCarga('no_existe')
      return
    }
    setErrorCarga('')
    setLeidaEn(Date.now())
    setConv(c.data as Conversacion)
    setMensajes(((m.data as Mensaje[]) ?? []).slice().reverse())
    setEstadoCarga('listo')
  }, [id])

  useTiempoReal(
    [{ tabla: 'mensajes', filtro: `conversacion_id=eq.${id}` }, { tabla: 'conversaciones', filtro: `id=eq.${id}` }],
    perfil.negocio_id,
    cargar,
  )

  // Siempre se ve el mensaje más nuevo
  const cuantos = mensajes.length
  useEffect(() => {
    if (caja.current) caja.current.scrollTop = caja.current.scrollHeight
  }, [cuantos, id])

  async function accion(tipo: 'tomar' | 'soltar') {
    if (!conv) return
    if (tipo === 'soltar' && conv.estado === 'URGENCIA'
      && !window.confirm('¿Ya se atendió la urgencia?\n\nLa asistente volverá a contestar en este chat.')) return
    setOcupado(true)
    setErrorAccion(null)
    try {
      const r = await llamarApi<{ estado: EstadoConversacion }>(`/api/v1/admin/conversaciones/${conv.id}/${tipo}`, { metodo: 'POST' })
      setConv(prev => (prev ? { ...prev, estado: r.estado ?? (tipo === 'tomar' ? 'HUMANO' : 'BOT') } : prev))
      cargar()
    } catch (e) {
      setErrorAccion(textoError(e))
    } finally {
      setOcupado(false)
    }
  }

  async function enviar(e?: React.FormEvent) {
    e?.preventDefault()
    const limpio = texto.trim()
    if (!conv || !limpio || enviando) return
    setEnviando(true)
    setErrorEnvio(null)
    try {
      await llamarApi<{ enviado: boolean; mensaje_id: string }>(`/api/v1/admin/conversaciones/${conv.id}/mensajes`, {
        metodo: 'POST',
        cuerpo: { texto: limpio },
      })
      setTexto('')
      cargar()
    } catch (err) {
      // El 409 de las 24 horas se muestra tal cual lo manda el servidor
      setErrorEnvio(textoError(err, 'No se pudo mandar el mensaje'))
    } finally {
      setEnviando(false)
    }
  }

  if (estadoCarga === 'cargando') return <Cargando texto="Cargando la plática…" />
  if (estadoCarga === 'no_existe' || !conv) {
    return (
      <div className="p-6 text-center">
        <p className="text-xl font-bold text-stone-700">{estadoCarga === 'error' ? errorCarga : 'No se encontró esta plática'}</p>
        {alVolver && <button onClick={alVolver} className={`mt-4 ${estiloBoton.secundario}`}>← Volver a la lista</button>}
      </div>
    )
  }

  const canal = CANALES[conv.canal] ?? CANALES.prueba
  const estado = ESTADOS_CONVERSACION[conv.estado] ?? ESTADOS_CONVERSACION.BOT
  const tel = telefonoDe(conv)
  const nombre = nombreDe(conv)
  const esWhatsApp = conv.canal === 'whatsapp'
  const puedeTomar = esWhatsApp && (conv.estado === 'BOT' || conv.estado === 'URGENCIA')
  const puedeSoltar = conv.canal !== 'llamada' && (conv.estado === 'HUMANO' || conv.estado === 'URGENCIA')
  const ventanaCerrada = esWhatsApp && (!conv.ultimo_mensaje_cliente_en
    || leidaEn - new Date(conv.ultimo_mensaje_cliente_en).getTime() > VEINTICUATRO_HORAS)
  const tomadaPor = conv.estado === 'HUMANO' && conv.tomada_por
    ? (conv.tomada_por === sesion.user.id ? 'La tomaste tú.' : 'La tomó otra persona del equipo.')
    : ''

  return (
    <div className="flex flex-col">
      <header className="px-4 py-3 border-b border-stone-200">
        {alVolver && (
          <button onClick={alVolver} className="mb-2 text-base font-semibold text-teal-700 lg:hidden">← Volver a la lista</button>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <Etiqueta clase={canal.clase}><span aria-hidden="true">{canal.icono}</span>{canal.texto}</Etiqueta>
          <h2 className="text-xl font-bold truncate">{nombre}</h2>
          {tel && nombre !== telefonoBonito(tel) && (
            <a href={`tel:${tel}`} className="text-base font-semibold text-teal-700 underline">{telefonoBonito(tel)}</a>
          )}
          <span className="ml-auto"><Etiqueta clase={estado.clase}>{estado.texto}</Etiqueta></span>
        </div>
        <p className="mt-1 text-sm text-stone-500">{estado.explicacion} {tomadaPor}</p>
        {(puedeTomar || puedeSoltar) && (
          <div className="mt-3 flex flex-wrap gap-2">
            {puedeTomar && (
              <button onClick={() => accion('tomar')} disabled={ocupado} className={estiloBoton.chicoPrincipal}>🙋 Tomar el chat</button>
            )}
            {puedeSoltar && (
              <button onClick={() => accion('soltar')} disabled={ocupado} className={estiloBoton.chico}>🤖 Devolver al bot</button>
            )}
          </div>
        )}
        {errorAccion && <p role="alert" className="mt-2 text-base font-semibold text-red-700">{errorAccion}</p>}
      </header>

      {errorCarga && <Alerta tono="alerta" className="m-4">{errorCarga}</Alerta>}

      {conv.resumen && (
        <div className="mx-4 mt-4 p-3 rounded-xl bg-sky-50 border border-sky-200">
          <p className="text-sm font-bold text-sky-800">{conv.canal === 'llamada' ? 'Resumen de la llamada' : 'Resumen'}</p>
          <p className="text-base text-stone-800">{conv.resumen}</p>
        </div>
      )}

      <ul ref={caja} className="px-4 py-4 space-y-3 h-[55vh] min-h-72 overflow-y-auto" aria-live="polite" aria-label="Mensajes">
        {mensajes.length === 0 ? (
          <li className="py-10 text-center text-base text-stone-500">Todavía no hay mensajes.</li>
        ) : (
          mensajes.map(m => <Burbuja key={m.id} m={m} zona={zona} asistente={perfil.nombre_asistente} nombreCliente={nombre} />)
        )}
      </ul>

      {esWhatsApp ? (
        <form onSubmit={enviar} className="px-4 py-3 border-t border-stone-200 space-y-2">
          {conv.estado === 'BOT' && (
            <p className="text-sm text-stone-500">
              Si escribes aquí, {perfil.nombre_asistente} deja de contestar este chat hasta que pulses &quot;Devolver al bot&quot;.
            </p>
          )}
          {ventanaCerrada && !errorEnvio && (
            <p className="text-sm text-amber-800">
              Ojo: su último mensaje fue hace más de 24 horas. Es probable que WhatsApp no deje mandarle nada hasta que él vuelva a escribir.
            </p>
          )}
          <div className="flex gap-2 items-end">
            <label className="sr-only" htmlFor={`texto-${conv.id}`}>Escribe tu mensaje</label>
            <textarea
              id={`texto-${conv.id}`}
              value={texto}
              onChange={e => { setTexto(e.target.value); if (errorEnvio) setErrorEnvio(null) }}
              onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); enviar() } }}
              rows={2}
              placeholder="Escribe tu mensaje para el cliente…"
              className={`${estiloCampo} resize-none`}
              disabled={enviando}
            />
            <button type="submit" disabled={enviando || !texto.trim()} className={estiloBoton.principal}>
              {enviando ? 'Mandando…' : 'Mandar'}
            </button>
          </div>
          {errorEnvio && <p role="alert" className="p-3 rounded-xl bg-red-50 border border-red-200 text-base font-semibold text-red-800">{errorEnvio}</p>}
        </form>
      ) : (
        <p className="px-4 py-3 border-t border-stone-200 text-base text-stone-500">
          {conv.canal === 'llamada'
            ? 'Es una llamada: aquí solo se ve lo que se dijo.'
            : <>Es una prueba del panel. Para seguirla, usa <Link href="/probar" className="font-semibold text-teal-700 underline">Probar</Link>.</>}
        </p>
      )}
    </div>
  )
}
