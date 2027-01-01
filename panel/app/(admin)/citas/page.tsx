'use client'

import Link from 'next/link'
import { useCallback, useMemo, useRef, useState } from 'react'
import { supabase } from '../../../lib/supabase'
import { llamarApi, textoError } from '../../../lib/api'
import { useSesion } from '../../../lib/sesion'
import { useTiempoReal } from '../../../lib/tiempoReal'
import { textoErrorBase } from '../../../lib/datos'
import { ESTADOS_CITA, ORIGENES_CITA } from '../../../lib/estados'
import { diaBonito, diaLocal, fechaHora, hora, hoyLocal, inicioDelDia, pesos, sumarDias, telefonoBonito } from '../../../lib/fechas'
import { COLUMNAS_CITA, type Cita, type EstadoCita } from '../../../lib/tipos'
import { Alerta, Cargando, Encabezado, Etiqueta, Selector, Vacio, estiloBoton, useAviso } from '../../../components/ui'

type Rango = 'hoy' | 'manana' | 'semana'

const RANGOS: { valor: Rango; texto: string }[] = [
  { valor: 'hoy', texto: 'Hoy' },
  { valor: 'manana', texto: 'Mañana' },
  { valor: 'semana', texto: 'Próximos 7 días' },
]

function limites(rango: Rango, zona: string): { desde: string; hasta: string } {
  const hoy = hoyLocal(zona)
  const [a, b] = rango === 'hoy' ? [0, 1] : rango === 'manana' ? [1, 2] : [0, 7]
  return {
    desde: inicioDelDia(sumarDias(hoy, a), zona).toISOString(),
    hasta: inicioDelDia(sumarDias(hoy, b), zona).toISOString(),
  }
}

export default function PantallaCitas() {
  const { perfil } = useSesion()
  const zona = perfil.zona_horaria
  const { avisar, aviso } = useAviso()
  const [rango, setRango] = useState<Rango>('hoy')
  const [verCanceladas, setVerCanceladas] = useState(false)
  const [citas, setCitas] = useState<Cita[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [ocupada, setOcupada] = useState<string | null>(null)
  const vuelta = useRef(0)

  const cargar = useCallback(async () => {
    const mia = ++vuelta.current
    const { desde, hasta } = limites(rango, zona)
    const { data, error } = await supabase
      .from('citas')
      .select(COLUMNAS_CITA)
      .eq('negocio_id', perfil.negocio_id)
      .gte('inicio', desde)
      .lt('inicio', hasta)
      .order('inicio', { ascending: true })
    if (mia !== vuelta.current) return // ya se pidió otro rango
    if (error) {
      setError(textoErrorBase(error, 'cargar las citas'))
      return
    }
    setError(null)
    setCitas((data as unknown as Cita[]) ?? [])
  }, [perfil.negocio_id, rango, zona])

  useTiempoReal([{ tabla: 'citas' }], perfil.negocio_id, cargar)

  const { porDia, canceladas, activas } = useMemo(() => {
    const lista = citas ?? []
    const visibles = verCanceladas ? lista : lista.filter(c => c.estado !== 'CANCELADA')
    const grupos = new Map<string, Cita[]>()
    for (const c of visibles) {
      const dia = diaLocal(c.inicio, zona)
      grupos.set(dia, [...(grupos.get(dia) ?? []), c])
    }
    return {
      porDia: [...grupos.entries()],
      canceladas: lista.filter(c => c.estado === 'CANCELADA').length,
      activas: lista.filter(c => c.estado === 'AGENDADA').length,
    }
  }, [citas, verCanceladas, zona])

  async function cambiarEstado(c: Cita, estado: EstadoCita) {
    if (estado === 'CANCELADA' && !window.confirm(
      `¿Cancelar la cita ${c.folio} de ${c.mascota} (${c.nombre_dueno})?\n\n${fechaHora(c.inicio, zona)}\n\nEl horario queda libre. Avísale al dueño.`,
    )) return
    setOcupada(c.id)
    const { error } = await supabase.from('citas').update({ estado }).eq('id', c.id).eq('estado', 'AGENDADA')
    setOcupada(null)
    if (error) {
      avisar(textoErrorBase(error, 'cambiar la cita'), 'error')
      return
    }
    setCitas(prev => prev?.map(x => (x.id === c.id ? { ...x, estado } : x)) ?? prev)
    avisar(`Cita ${c.folio}: ${ESTADOS_CITA[estado].texto.toLowerCase()}`)
  }

  async function recordar(c: Cita) {
    setOcupada(c.id)
    try {
      await llamarApi<{ enviado: boolean }>(`/api/v1/admin/citas/${c.id}/recordar`, { metodo: 'POST' })
      avisar(`Recordatorio enviado a ${c.nombre_dueno || 'el dueño'}`)
      cargar()
    } catch (e) {
      avisar(textoError(e, 'No se pudo mandar el recordatorio'), 'error')
    } finally {
      setOcupada(null)
    }
  }

  return (
    <>
      <Encabezado titulo="Citas" descripcion="La agenda de la veterinaria. Las citas nuevas aparecen solas.">
        <Selector opciones={RANGOS} valor={rango} onCambiar={setRango} etiqueta="Qué días ver" />
      </Encabezado>

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-base text-stone-600">
          {citas ? `${activas} ${activas === 1 ? 'cita agendada' : 'citas agendadas'}` : ''}
        </p>
        <label className="flex items-center gap-2 text-base text-stone-700 cursor-pointer">
          <input type="checkbox" checked={verCanceladas} onChange={e => setVerCanceladas(e.target.checked)} className="h-5 w-5 accent-teal-600" />
          Ver canceladas{canceladas ? ` (${canceladas})` : ''}
        </label>
      </div>

      {error && <Alerta className="mb-4">{error}</Alerta>}

      {!citas && !error ? (
        <Cargando texto="Cargando citas…" />
      ) : porDia.length === 0 ? (
        <Vacio
          icono="📅"
          titulo={rango === 'hoy' ? 'No hay citas hoy' : rango === 'manana' ? 'No hay citas mañana' : 'No hay citas en los próximos 7 días'}
          texto="Cuando la recepcionista agende una cita por WhatsApp o por llamada, aparece aquí."
        />
      ) : (
        <div className="space-y-5">
          {porDia.map(([dia, lista]) => (
            <section key={dia} aria-label={diaBonito(dia, zona)}>
              <h2 className="mb-2 text-xl font-bold">
                {dia === hoyLocal(zona) ? 'Hoy, ' : dia === sumarDias(hoyLocal(zona), 1) ? 'Mañana, ' : ''}
                {diaBonito(dia, zona, dia !== hoyLocal(zona) && dia !== sumarDias(hoyLocal(zona), 1))}
              </h2>
              <ul className="bg-white rounded-2xl border border-stone-200 divide-y divide-stone-100 overflow-hidden">
                {lista.map(c => {
                  const estado = ESTADOS_CITA[c.estado] ?? ESTADOS_CITA.AGENDADA
                  const origen = ORIGENES_CITA[c.origen] ?? ORIGENES_CITA.panel
                  const agendada = c.estado === 'AGENDADA'
                  return (
                    <li key={c.id} className={`px-4 py-4 ${c.estado === 'CANCELADA' ? 'opacity-60' : ''}`}>
                      <div className="flex flex-col sm:flex-row gap-3 sm:gap-5">
                        <div className="shrink-0 sm:w-24">
                          <p className="text-2xl font-bold text-stone-900">{hora(c.inicio, zona)}</p>
                          <p className="text-sm text-stone-500">a {hora(c.fin, zona)}</p>
                          <p className="text-sm font-bold text-stone-500">{c.folio}</p>
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-lg font-bold">{c.servicios?.nombre ?? 'Servicio'}</span>
                            {c.servicios && <span className="text-base text-stone-500">{pesos(c.servicios.precio)}</span>}
                            <Etiqueta clase={estado.clase}>{estado.texto}</Etiqueta>
                            {c.origen === 'prueba' && <Etiqueta clase="bg-stone-100 text-stone-700 border-stone-300">🧪 De prueba</Etiqueta>}
                          </div>
                          <p className="mt-1 text-base text-stone-800">
                            🐾 <strong>{c.mascota || 'Sin nombre'}</strong>{c.especie ? ` (${c.especie})` : ''} · {c.nombre_dueno || 'Sin dueño'}
                            {c.telefono && (
                              <> · <a href={`tel:${c.telefono}`} className="font-semibold text-teal-700 underline">{telefonoBonito(c.telefono)}</a></>
                            )}
                          </p>
                          {c.motivo && <p className="mt-1 text-base text-stone-600">Motivo: {c.motivo}</p>}
                          <p className="mt-1 text-sm text-stone-500">
                            Agendó: {origen.icono} {origen.texto}
                            {c.recordatorio_enviado_en && ` · Recordatorio enviado ${fechaHora(c.recordatorio_enviado_en, zona)}`}
                            {c.conversacion_id && (
                              <> · <Link href={`/platicas?c=${c.conversacion_id}`} className="font-semibold text-teal-700 underline">Ver plática</Link></>
                            )}
                          </p>
                          {agendada && (
                            <div className="mt-3 flex flex-wrap gap-2">
                              <button disabled={ocupada === c.id} onClick={() => cambiarEstado(c, 'ATENDIDA')} className={estiloBoton.chicoPrincipal}>
                                ✅ Atendida
                              </button>
                              <button disabled={ocupada === c.id} onClick={() => cambiarEstado(c, 'NO_ASISTIO')} className={estiloBoton.chico}>
                                No asistió
                              </button>
                              <button disabled={ocupada === c.id} onClick={() => recordar(c)} className={estiloBoton.chico}>
                                📨 {c.recordatorio_enviado_en ? 'Mandar otro recordatorio' : 'Mandar recordatorio'}
                              </button>
                              <button disabled={ocupada === c.id} onClick={() => cambiarEstado(c, 'CANCELADA')} className={estiloBoton.chicoPeligro}>
                                Cancelar
                              </button>
                            </div>
                          )}
                        </div>
                      </div>
                    </li>
                  )
                })}
              </ul>
            </section>
          ))}
        </div>
      )}

      {aviso}
    </>
  )
}
