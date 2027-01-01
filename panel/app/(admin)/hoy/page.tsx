'use client'

import Link from 'next/link'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { supabase } from '../../../lib/supabase'
import { llamarApi, textoError } from '../../../lib/api'
import { useSesion } from '../../../lib/sesion'
import { useAlarma } from '../../../lib/alarma'
import { useTiempoReal } from '../../../lib/tiempoReal'
import { textoErrorBase, ultimosMensajes } from '../../../lib/datos'
import { CANALES } from '../../../lib/estados'
import { cuando, hoyLocal, inicioDelDia, sumarDias, telefonoBonito } from '../../../lib/fechas'
import {
  COLUMNAS_CONVERSACION, COLUMNAS_PENDIENTE,
  type Conversacion, type EstadoSistema, type Mensaje, type Pendiente, type Urgencia,
} from '../../../lib/tipos'
import { FilaConversacion } from '../../../components/FilaConversacion'
import { Alerta, Cargando, Dato, Encabezado, Etiqueta, Interruptor, Tarjeta, Vacio, estiloBoton, useAviso } from '../../../components/ui'

interface DatosHoy {
  conversaciones: Conversacion[]
  ultimos: Record<string, Mensaje>
  pendientes: Pendiente[]
  citasAgendadasHoy: number
  citasParaHoy: number
  urgenciasAtendidasHoy: number
  botActivo: boolean | null
}

/** Una urgencia nueva, en grande, con el botón "Ya la atendí". */
function TarjetaUrgencia({ u, zona, alAtender }: { u: Urgencia; zona: string; alAtender: (u: Urgencia) => void }) {
  const canal = CANALES[u.canal] ?? CANALES.prueba
  return (
    <li className="p-5 rounded-2xl bg-white border-2 border-red-400 shadow-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Etiqueta clase="bg-red-600 text-white border-red-600">🚨 URGENCIA</Etiqueta>
        <Etiqueta clase={canal.clase}><span aria-hidden="true">{canal.icono}</span>{canal.texto}</Etiqueta>
        <span className="ml-auto text-base font-semibold text-red-800">{cuando(u.created_at, zona)}</span>
      </div>
      <p className="mt-3 text-2xl font-bold text-stone-900">{u.descripcion}</p>
      <p className="mt-2 text-lg text-stone-700">
        {u.nombre_dueno || 'Sin nombre'}
        {u.telefono && (
          <> · <a href={`tel:${u.telefono}`} className="font-bold text-red-700 underline">{telefonoBonito(u.telefono)}</a></>
        )}
      </p>
      <div className="mt-4 flex flex-wrap gap-2">
        <button onClick={() => alAtender(u)} className="px-6 py-3 rounded-xl text-lg font-bold text-white bg-red-600 hover:bg-red-700">
          ✅ Ya la atendí
        </button>
        {u.conversacion_id && (
          <Link href={`/platicas?c=${u.conversacion_id}`} className={estiloBoton.secundario}>Ver la plática</Link>
        )}
      </div>
    </li>
  )
}

export default function PantallaHoy() {
  const { perfil } = useSesion()
  const zona = perfil.zona_horaria
  const alarma = useAlarma()
  const { avisar, aviso } = useAviso()
  const [datos, setDatos] = useState<DatosHoy | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [estado, setEstado] = useState<EstadoSistema | null>(null)
  const [errorEstado, setErrorEstado] = useState<string | null>(null)
  const [cambiandoBot, setCambiandoBot] = useState(false)

  const cargar = useCallback(async () => {
    const hoy = hoyLocal(zona)
    const desde = inicioDelDia(hoy, zona).toISOString()
    const hasta = inicioDelDia(sumarDias(hoy, 1), zona).toISOString()
    const id = perfil.negocio_id
    const [conv, pend, agendadas, paraHoy, atendidas, negocio] = await Promise.all([
      supabase.from('conversaciones').select(COLUMNAS_CONVERSACION).eq('negocio_id', id)
        .gte('ultimo_mensaje_en', desde).order('ultimo_mensaje_en', { ascending: false }).limit(100),
      supabase.from('pendientes').select(COLUMNAS_PENDIENTE).eq('negocio_id', id)
        .eq('estado', 'NUEVO').order('created_at', { ascending: true }),
      supabase.from('citas').select('id', { count: 'exact', head: true }).eq('negocio_id', id)
        .gte('created_at', desde).neq('origen', 'prueba').neq('estado', 'CANCELADA'),
      supabase.from('citas').select('id', { count: 'exact', head: true }).eq('negocio_id', id)
        .eq('estado', 'AGENDADA').gte('inicio', desde).lt('inicio', hasta),
      supabase.from('urgencias').select('id', { count: 'exact', head: true }).eq('negocio_id', id)
        .eq('estado', 'ATENDIDA').gte('atendida_en', desde),
      supabase.from('negocios').select('bot_activo').eq('id', id).maybeSingle(),
    ])
    const fallo = conv.error || pend.error
    if (fallo) {
      setError(textoErrorBase(fallo, 'cargar lo de hoy'))
      return
    }
    const conversaciones = (conv.data as Conversacion[]) ?? []
    const ultimos = await ultimosMensajes(conversaciones.map(c => c.id))
    setError(null)
    setDatos({
      conversaciones,
      ultimos,
      pendientes: (pend.data as Pendiente[]) ?? [],
      citasAgendadasHoy: agendadas.count ?? 0,
      citasParaHoy: paraHoy.count ?? 0,
      urgenciasAtendidasHoy: atendidas.count ?? 0,
      botActivo: (negocio.data as { bot_activo: boolean } | null)?.bot_activo ?? null,
    })
  }, [perfil.negocio_id, zona])

  useTiempoReal(
    [{ tabla: 'conversaciones' }, { tabla: 'mensajes' }, { tabla: 'citas' }, { tabla: 'pendientes' }, { tabla: 'urgencias' }],
    perfil.negocio_id,
    cargar,
  )

  // Estado del sistema (backend): WhatsApp, IA y costo de hoy. Se revisa cada minuto.
  useEffect(() => {
    let activo = true
    const revisar = () => llamarApi<EstadoSistema>('/api/v1/admin/estado')
      .then(d => { if (activo) { setEstado(d); setErrorEstado(null) } })
      .catch(e => { if (activo) { setEstado(null); setErrorEstado(textoError(e)) } })
    revisar()
    const intervalo = setInterval(revisar, 60_000)
    return () => { activo = false; clearInterval(intervalo) }
  }, [])

  const cuenta = useMemo(() => {
    const lista = datos?.conversaciones ?? []
    return {
      whatsapp: lista.filter(c => c.canal === 'whatsapp').length,
      llamadas: lista.filter(c => c.canal === 'llamada').length,
      pruebas: lista.filter(c => c.canal === 'prueba').length,
      conEquipo: lista.filter(c => c.canal === 'whatsapp' && c.estado === 'HUMANO').length,
    }
  }, [datos])

  async function atender(u: Urgencia) {
    const ok = await alarma.marcarAtendida(u.id)
    avisar(ok ? 'Urgencia marcada como atendida' : 'No se pudo marcar. Revisa el internet e intenta otra vez.', ok ? 'ok' : 'error')
    if (ok) cargar()
  }

  async function resolver(p: Pendiente) {
    const { error } = await supabase.from('pendientes')
      .update({ estado: 'RESUELTO', resuelto_en: new Date().toISOString() })
      .eq('id', p.id).eq('estado', 'NUEVO')
    if (error) {
      avisar(textoErrorBase(error, 'marcarlo como resuelto'), 'error')
      return
    }
    setDatos(d => (d ? { ...d, pendientes: d.pendientes.filter(x => x.id !== p.id) } : d))
    avisar('Pendiente resuelto')
  }

  async function cambiarBot() {
    if (!datos || datos.botActivo === null) return
    const nuevo = !datos.botActivo
    if (!nuevo && !window.confirm(`¿Apagar a ${perfil.nombre_asistente}?\n\nNo contestará WhatsApp ni llamadas hasta que la vuelvas a encender. Los mensajes se siguen guardando.`)) return
    setCambiandoBot(true)
    const { error } = await supabase.from('negocios').update({ bot_activo: nuevo }).eq('id', perfil.negocio_id)
    setCambiandoBot(false)
    if (error) {
      avisar(textoErrorBase(error, 'cambiar el interruptor'), 'error')
      return
    }
    setDatos(d => (d ? { ...d, botActivo: nuevo } : d))
    avisar(nuevo ? `${perfil.nombre_asistente} está encendida: contesta WhatsApp y llamadas` : `${perfil.nombre_asistente} está apagada: nadie contesta solo`)
  }

  if (!datos && !error) return <Cargando />

  const wa = estado?.whatsapp
  const textoWa = !estado ? 'Sin datos' : !wa?.configurado ? 'Sin configurar' : wa.conectado ? 'Conectado' : 'Desconectado'

  return (
    <>
      <Encabezado titulo="Hoy" descripcion="Todo lo que entró hoy. Se actualiza solo, sin recargar." />

      {/* Urgencias: lo primero, en grande y con sonido */}
      {alarma.urgencias.length > 0 && (
        <section className="mb-6 p-4 rounded-3xl bg-red-50 border-2 border-red-300" aria-labelledby="titulo-urgencias">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
            <h2 id="titulo-urgencias" className="text-2xl font-bold text-red-900">
              🚨 {alarma.urgencias.length === 1 ? 'Urgencia sin atender' : `${alarma.urgencias.length} urgencias sin atender`}
            </h2>
            {alarma.sonido !== 'activo' && (
              <button onClick={alarma.activarSonido} className="px-5 py-3 rounded-xl text-base font-bold text-white bg-red-600 hover:bg-red-700">
                🔊 Activar sonido
              </button>
            )}
          </div>
          <p className="mb-3 text-base text-red-900">
            Llama al dueño o ten listo al médico de guardia. El aviso suena hasta que alguien pulse &quot;Ya la atendí&quot;.
          </p>
          <ul className="space-y-3">
            {alarma.urgencias.map(u => <TarjetaUrgencia key={u.id} u={u} zona={zona} alAtender={atender} />)}
          </ul>
        </section>
      )}

      {alarma.sonido !== 'activo' && alarma.urgencias.length === 0 && (
        <Alerta tono="alerta" className="mb-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <p className="font-semibold">🔇 El sonido está apagado: si entra una urgencia, no va a sonar. El navegador pide un clic para dejarlo sonar.</p>
          <button onClick={alarma.activarSonido} className="self-start sm:self-auto shrink-0 px-5 py-2.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white font-bold">
            🔊 Activar sonido
          </button>
        </Alerta>
      )}

      {datos?.botActivo === false && (
        <Alerta tono="alerta" className="mb-4 font-semibold">
          ⏸️ {perfil.nombre_asistente} está apagada: no contesta WhatsApp ni llamadas. Enciéndela en &quot;Estado del sistema&quot;.
        </Alerta>
      )}
      {estado && wa?.configurado && !wa.conectado && (
        <Alerta tono="alerta" className="mb-4 font-semibold">
          💬 El WhatsApp no está conectado: los mensajes de los clientes no están llegando.
        </Alerta>
      )}
      {error && <Alerta className="mb-4">{error}</Alerta>}

      <section className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3 mb-6">
        <Dato etiqueta="Pláticas de WhatsApp" valor={cuenta.whatsapp} detalle={cuenta.conEquipo ? `${cuenta.conEquipo} las atiende el equipo` : 'Hoy'} />
        <Dato etiqueta="Llamadas" valor={cuenta.llamadas} detalle={cuenta.pruebas ? `Y ${cuenta.pruebas} ${cuenta.pruebas === 1 ? 'prueba' : 'pruebas'} del panel` : 'Hoy'} />
        <Dato etiqueta="Citas agendadas hoy" valor={datos?.citasAgendadasHoy ?? 0} detalle={`${datos?.citasParaHoy ?? 0} en la agenda de hoy`} tono={datos?.citasAgendadasHoy ? 'bien' : 'normal'} />
        <Dato etiqueta="Urgencias nuevas" valor={alarma.urgencias.length} detalle={(datos?.urgenciasAtendidasHoy ?? 0) === 1 ? '1 atendida hoy' : `${datos?.urgenciasAtendidasHoy ?? 0} atendidas hoy`} tono={alarma.urgencias.length ? 'mal' : 'normal'} />
        <Dato etiqueta="Pendientes" valor={datos?.pendientes.length ?? 0} detalle="Llamadas de regreso y dudas" tono={datos?.pendientes.length ? 'alerta' : 'normal'} />
      </section>

      {datos && datos.pendientes.length > 0 && (
        <section className="mb-6 p-4 rounded-2xl bg-amber-50 border border-amber-200" aria-labelledby="titulo-pendientes">
          <h2 id="titulo-pendientes" className="text-xl font-bold text-amber-900">📌 Pendientes ({datos.pendientes.length})</h2>
          <p className="text-base text-amber-900 mb-3">Personas que pidieron que les llamen, o dudas que la asistente no pudo resolver.</p>
          <ul className="space-y-2">
            {datos.pendientes.map(p => {
              const canal = CANALES[p.canal] ?? CANALES.prueba
              return (
                <li key={p.id} className="p-3 rounded-xl bg-white border border-amber-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="flex flex-wrap items-center gap-2">
                      <Etiqueta clase={canal.clase}><span aria-hidden="true">{canal.icono}</span>{canal.texto}</Etiqueta>
                      <span className="text-lg font-bold">{p.nombre || 'Sin nombre'}</span>
                      {p.telefono && <a href={`tel:${p.telefono}`} className="text-base font-semibold text-teal-700 underline">{telefonoBonito(p.telefono)}</a>}
                      <span className="text-sm text-stone-500">{cuando(p.created_at, zona)}</span>
                    </p>
                    <p className="mt-1 text-base text-stone-800">{p.motivo}</p>
                  </div>
                  <div className="flex flex-wrap gap-2 shrink-0">
                    {p.conversacion_id && <Link href={`/platicas?c=${p.conversacion_id}`} className={estiloBoton.chico}>Ver plática</Link>}
                    <button onClick={() => resolver(p)} className={estiloBoton.chicoPrincipal}>✅ Resuelto</button>
                  </div>
                </li>
              )
            })}
          </ul>
        </section>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <section className="lg:col-span-2" aria-labelledby="titulo-conversaciones">
          <h2 id="titulo-conversaciones" className="text-xl font-bold mb-3">Pláticas y llamadas de hoy</h2>
          {datos && datos.conversaciones.length === 0 ? (
            <Vacio icono="🐾" titulo="Todo tranquilo por ahora" texto="Los WhatsApp y las llamadas nuevas aparecen aquí solos." />
          ) : (
            <ul className="bg-white rounded-2xl border border-stone-200 divide-y divide-stone-100 overflow-hidden">
              {datos?.conversaciones.map(c => (
                <li key={c.id}>
                  <FilaConversacion c={c} ultimo={datos.ultimos[c.id]} zona={zona} asistente={perfil.nombre_asistente} />
                </li>
              ))}
            </ul>
          )}
        </section>

        <Tarjeta className="self-start">
          <h2 className="text-xl font-bold mb-3">Estado del sistema</h2>
          <div className="flex items-center justify-between gap-3 pb-4 border-b border-stone-200">
            <div>
              <p className="text-sm font-semibold text-stone-500">{perfil.nombre_asistente} (recepcionista)</p>
              <p className={`text-2xl font-bold ${datos?.botActivo ? 'text-green-700' : 'text-stone-500'}`}>
                {datos?.botActivo === null || !datos ? 'Sin datos' : datos.botActivo ? 'Encendida' : 'Apagada'}
              </p>
            </div>
            {datos && datos.botActivo !== null && (
              <Interruptor encendido={datos.botActivo} onCambiar={cambiarBot} deshabilitado={cambiandoBot} etiqueta="Encender o apagar a la recepcionista" />
            )}
          </div>
          {errorEstado ? (
            <p className="mt-4 text-base text-red-800">{errorEstado}</p>
          ) : !estado ? (
            <p className="mt-4 text-base text-stone-500">Revisando…</p>
          ) : (
            <dl className="mt-4 space-y-3 text-base">
              <div>
                <dt className="text-sm font-semibold text-stone-500">WhatsApp</dt>
                <dd className={`text-lg font-bold ${wa?.conectado ? 'text-green-700' : 'text-red-700'}`}>{textoWa}</dd>
                {(wa?.numero || wa?.nombre_verificado) && (
                  <dd className="text-stone-600">{[wa?.numero, wa?.nombre_verificado].filter(Boolean).join(' · ')}</dd>
                )}
              </div>
              <div>
                <dt className="text-sm font-semibold text-stone-500">Inteligencia artificial</dt>
                <dd className="text-lg font-bold capitalize">{estado.ia.proveedor || 'Sin datos'}</dd>
                {estado.ia.modelo && <dd className="text-stone-600">{estado.ia.modelo}</dd>}
              </div>
              <div>
                <dt className="text-sm font-semibold text-stone-500">Costo de hoy</dt>
                <dd className="text-lg font-bold">
                  ${Number(estado.uso_hoy.costo_usd ?? 0).toLocaleString('es-MX', { minimumFractionDigits: 2, maximumFractionDigits: 4 })} dólares
                </dd>
                <dd className="text-stone-600">{estado.uso_hoy.llamadas_ia ?? 0} respuestas de la IA</dd>
              </div>
            </dl>
          )}
        </Tarjeta>
      </div>

      {aviso}
    </>
  )
}
