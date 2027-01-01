'use client'

import { Suspense, useCallback, useMemo, useRef, useState } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { supabase } from '../../../lib/supabase'
import { useSesion } from '../../../lib/sesion'
import { useTiempoReal } from '../../../lib/tiempoReal'
import { textoErrorBase, ultimosMensajes } from '../../../lib/datos'
import { COLUMNAS_CONVERSACION, type Canal, type Conversacion, type EstadoConversacion, type Mensaje } from '../../../lib/tipos'
import { FilaConversacion } from '../../../components/FilaConversacion'
import { DetallePlatica } from '../../../components/DetallePlatica'
import { Alerta, Cargando, Encabezado, Selector, Vacio } from '../../../components/ui'

type FiltroCanal = 'todos' | Canal
type FiltroEstado = 'todos' | EstadoConversacion

const CANALES_FILTRO: { valor: FiltroCanal; texto: string }[] = [
  { valor: 'todos', texto: 'Todas' },
  { valor: 'whatsapp', texto: '💬 WhatsApp' },
  { valor: 'llamada', texto: '📞 Llamadas' },
  { valor: 'prueba', texto: '🧪 Pruebas' },
]

const ESTADOS_FILTRO: { valor: FiltroEstado; texto: string }[] = [
  { valor: 'todos', texto: 'Todos los estados' },
  { valor: 'BOT', texto: 'Contesta la asistente' },
  { valor: 'HUMANO', texto: 'La atiende el equipo' },
  { valor: 'URGENCIA', texto: 'Urgencia' },
  { valor: 'CERRADA', texto: 'Terminada' },
]

function Platicas() {
  const { perfil } = useSesion()
  const zona = perfil.zona_horaria
  const router = useRouter()
  const seleccion = useSearchParams().get('c')
  const [canal, setCanal] = useState<FiltroCanal>('todos')
  const [estado, setEstado] = useState<FiltroEstado>('todos')
  const [busqueda, setBusqueda] = useState('')
  const [lista, setLista] = useState<Conversacion[] | null>(null)
  const [ultimos, setUltimos] = useState<Record<string, Mensaje>>({})
  const [error, setError] = useState<string | null>(null)
  const vuelta = useRef(0)

  const cargar = useCallback(async () => {
    const mia = ++vuelta.current
    let consulta = supabase.from('conversaciones').select(COLUMNAS_CONVERSACION).eq('negocio_id', perfil.negocio_id)
    if (canal !== 'todos') consulta = consulta.eq('canal', canal)
    if (estado !== 'todos') consulta = consulta.eq('estado', estado)
    const { data, error } = await consulta.order('ultimo_mensaje_en', { ascending: false }).limit(100)
    if (mia !== vuelta.current) return
    if (error) {
      setError(textoErrorBase(error, 'cargar las pláticas'))
      return
    }
    const conversaciones = (data as Conversacion[]) ?? []
    const previas = await ultimosMensajes(conversaciones.map(c => c.id))
    if (mia !== vuelta.current) return
    setError(null)
    setLista(conversaciones)
    setUltimos(previas)
  }, [perfil.negocio_id, canal, estado])

  useTiempoReal([{ tabla: 'conversaciones' }, { tabla: 'mensajes' }], perfil.negocio_id, cargar)

  const visibles = useMemo(() => {
    const q = busqueda.trim().toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '')
    const soloNumeros = q.replace(/\D/g, '')
    if (!q) return lista ?? []
    return (lista ?? []).filter(c => {
      const nombre = c.nombre_contacto.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '')
      return nombre.includes(q) || (soloNumeros.length >= 3 && `${c.telefono} ${c.contacto}`.includes(soloNumeros))
    })
  }, [lista, busqueda])

  const volver = () => router.push('/platicas')

  return (
    <>
      <Encabezado titulo="Pláticas" descripcion="Todas las conversaciones de WhatsApp, llamadas y pruebas. Se actualizan solas." />

      <div className={`mb-4 flex-col lg:flex-row lg:items-center gap-3 ${seleccion ? 'hidden lg:flex' : 'flex'}`}>
        <Selector opciones={CANALES_FILTRO} valor={canal} onCambiar={setCanal} etiqueta="Canal" />
        <label className="sr-only" htmlFor="filtro-estado">Estado</label>
        <select
          id="filtro-estado"
          value={estado}
          onChange={e => setEstado(e.target.value as FiltroEstado)}
          className="px-4 py-3 rounded-xl bg-white border border-stone-300 text-base text-stone-900"
        >
          {ESTADOS_FILTRO.map(o => <option key={o.valor} value={o.valor}>{o.texto}</option>)}
        </select>
        <label className="sr-only" htmlFor="buscar">Buscar por nombre o teléfono</label>
        <input
          id="buscar"
          type="search"
          value={busqueda}
          onChange={e => setBusqueda(e.target.value)}
          placeholder="Buscar nombre o teléfono"
          className="w-full lg:max-w-xs px-4 py-3 rounded-xl bg-white border border-stone-300 text-base text-stone-900 focus:outline-none focus:border-teal-500 focus:ring-2 focus:ring-teal-200"
        />
      </div>

      {error && <Alerta className="mb-4">{error}</Alerta>}

      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-4 items-start">
        <section className={seleccion ? 'hidden lg:block' : ''} aria-label="Lista de pláticas">
          {!lista && !error ? (
            <Cargando texto="Cargando pláticas…" />
          ) : visibles.length === 0 ? (
            <Vacio icono="💬" titulo="No hay pláticas" texto={busqueda || canal !== 'todos' || estado !== 'todos' ? 'Prueba con otro filtro.' : 'Cuando alguien escriba o llame, aparece aquí.'} />
          ) : (
            <ul className="bg-white rounded-2xl border border-stone-200 divide-y divide-stone-100 overflow-hidden lg:max-h-[75vh] lg:overflow-y-auto">
              {visibles.map(c => (
                <li key={c.id}>
                  <FilaConversacion c={c} ultimo={ultimos[c.id]} zona={zona} asistente={perfil.nombre_asistente} seleccionada={c.id === seleccion} />
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className={`bg-white rounded-2xl border border-stone-200 overflow-hidden ${seleccion ? '' : 'hidden lg:block'}`} aria-label="Plática elegida">
          {seleccion ? (
            <DetallePlatica key={seleccion} id={seleccion} alVolver={volver} />
          ) : (
            <div className="py-24 px-6 text-center">
              <p className="text-5xl" aria-hidden="true">👈</p>
              <p className="mt-3 text-xl font-bold text-stone-700">Elige una plática</p>
              <p className="mt-1 text-base text-stone-500">Aquí ves los mensajes y puedes tomar el chat.</p>
            </div>
          )}
        </section>
      </div>
    </>
  )
}

export default function PantallaPlaticas() {
  return (
    <Suspense fallback={<Cargando />}>
      <Platicas />
    </Suspense>
  )
}
