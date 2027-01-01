'use client'

import { useState } from 'react'
import { supabase } from '../../lib/supabase'
import { textoErrorBase } from '../../lib/datos'
import { DIAS, type CambioNegocio, type Dia, type HorarioCitas, type Negocio, type RangoHoras } from '../../lib/tipos'
import { Campo, Tarjeta, estiloBoton, estiloCampo } from '../ui'

type Avisar = (texto: string, tipo?: 'ok' | 'error') => void

/** Guarda en `negocios` solo las columnas que el panel puede cambiar (CONTRATOS.md 3.4). */
export async function guardarNegocio(id: string, cambio: CambioNegocio): Promise<string | null> {
  const { error } = await supabase.from('negocios').update(cambio).eq('id', id)
  return error ? textoErrorBase(error, 'guardar los cambios') : null
}

const ZONAS: { valor: string; texto: string }[] = [
  { valor: 'America/Mexico_City', texto: 'Centro (Ciudad de México, Guadalajara, Monterrey)' },
  { valor: 'America/Cancun', texto: 'Sureste (Quintana Roo)' },
  { valor: 'America/Merida', texto: 'Yucatán y Campeche' },
  { valor: 'America/Chihuahua', texto: 'Chihuahua' },
  { valor: 'America/Ciudad_Juarez', texto: 'Ciudad Juárez' },
  { valor: 'America/Mazatlan', texto: 'Pacífico (Sinaloa, Nayarit, Baja California Sur)' },
  { valor: 'America/Hermosillo', texto: 'Sonora' },
  { valor: 'America/Tijuana', texto: 'Baja California (Tijuana)' },
  { valor: 'America/Matamoros', texto: 'Frontera noreste (Matamoros, Nuevo Laredo)' },
]

const NOMBRES_DIA: Record<Dia, string> = {
  lunes: 'Lunes', martes: 'Martes', miercoles: 'Miércoles', jueves: 'Jueves', viernes: 'Viernes', sabado: 'Sábado', domingo: 'Domingo',
}

const soloDigitos = (t: string) => t.replace(/\D/g, '')

/** Datos generales: nombre, asistente, dirección, teléfonos, zona y urgencias. */
export function DatosGenerales({ negocio, alGuardar, avisar }: {
  negocio: Negocio
  alGuardar: (cambio: CambioNegocio) => void
  avisar: Avisar
}) {
  const [f, setF] = useState({
    nombre: negocio.nombre,
    nombre_asistente: negocio.nombre_asistente,
    direccion: negocio.direccion,
    referencias: negocio.referencias,
    telefono: negocio.telefono,
    telefono_guardia: negocio.telefono_guardia,
    zona_horaria: negocio.zona_horaria,
    urgencias_24h: negocio.urgencias_24h,
  })
  const [guardando, setGuardando] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const zonas = ZONAS.some(z => z.valor === f.zona_horaria) ? ZONAS : [{ valor: f.zona_horaria, texto: f.zona_horaria }, ...ZONAS]
  const poner = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF(prev => ({ ...prev, [k]: v }))

  async function guardar(e: React.FormEvent) {
    e.preventDefault()
    const cambio: CambioNegocio = {
      nombre: f.nombre.trim(),
      nombre_asistente: f.nombre_asistente.trim(),
      direccion: f.direccion.trim(),
      referencias: f.referencias.trim(),
      telefono: soloDigitos(f.telefono),
      telefono_guardia: soloDigitos(f.telefono_guardia),
      zona_horaria: f.zona_horaria,
      urgencias_24h: f.urgencias_24h,
    }
    if (!cambio.nombre) return setError('Escribe el nombre de la veterinaria.')
    if (!cambio.nombre_asistente) return setError('Escribe cómo se llama la recepcionista.')
    for (const [campo, texto] of [['telefono', 'El teléfono'], ['telefono_guardia', 'El celular de guardia']] as const) {
      const t = cambio[campo] ?? ''
      if (t && t.length !== 10) return setError(`${texto} debe tener 10 dígitos (sin el +52).`)
    }
    setError(null)
    setGuardando(true)
    const fallo = await guardarNegocio(negocio.id, cambio)
    setGuardando(false)
    if (fallo) return setError(fallo)
    alGuardar(cambio)
    avisar('Datos del negocio guardados')
  }

  return (
    <Tarjeta>
      <form onSubmit={guardar} className="space-y-4">
        <h2 className="text-xl font-bold">Datos de la veterinaria</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Campo etiqueta="Nombre de la veterinaria">
            <input value={f.nombre} onChange={e => poner('nombre', e.target.value)} className={estiloCampo} required />
          </Campo>
          <Campo etiqueta="Nombre de la recepcionista virtual" ayuda="Así se presenta en WhatsApp y en las llamadas.">
            <input value={f.nombre_asistente} onChange={e => poner('nombre_asistente', e.target.value)} className={estiloCampo} required />
          </Campo>
          <Campo etiqueta="Dirección">
            <textarea value={f.direccion} onChange={e => poner('direccion', e.target.value)} rows={2} className={estiloCampo} />
          </Campo>
          <Campo etiqueta="Referencias para llegar" ayuda="Por ejemplo: frente al parque, portón verde.">
            <textarea value={f.referencias} onChange={e => poner('referencias', e.target.value)} rows={2} className={estiloCampo} />
          </Campo>
          <Campo etiqueta="Teléfono de la veterinaria" ayuda="10 dígitos.">
            <input value={f.telefono} onChange={e => poner('telefono', e.target.value)} inputMode="tel" className={estiloCampo} placeholder="5512345678" />
          </Campo>
          <Campo etiqueta="Celular del médico de guardia" ayuda="10 dígitos. Ahí se avisan las urgencias y a él se pasan las llamadas urgentes.">
            <input value={f.telefono_guardia} onChange={e => poner('telefono_guardia', e.target.value)} inputMode="tel" className={estiloCampo} placeholder="5512345678" />
          </Campo>
          <Campo etiqueta="Zona horaria" ayuda="Las horas de las citas y de los mensajes se muestran en esta zona.">
            <select value={f.zona_horaria} onChange={e => poner('zona_horaria', e.target.value)} className={estiloCampo}>
              {zonas.map(z => <option key={z.valor} value={z.valor}>{z.texto}</option>)}
            </select>
          </Campo>
          <label className="flex items-start gap-3 p-4 rounded-xl border border-stone-200 cursor-pointer self-end">
            <input type="checkbox" checked={f.urgencias_24h} onChange={e => poner('urgencias_24h', e.target.checked)} className="mt-1 h-5 w-5 accent-teal-600" />
            <span>
              <span className="block text-base font-semibold text-stone-800">Atendemos urgencias las 24 horas</span>
              <span className="block text-sm text-stone-500">Si no, la recepcionista lo dice a los clientes fuera de horario.</span>
            </span>
          </label>
        </div>
        {error && <p role="alert" className="text-base font-semibold text-red-700">{error}</p>}
        <button type="submit" disabled={guardando} className={estiloBoton.principal}>{guardando ? 'Guardando…' : 'Guardar datos'}</button>
      </form>
    </Tarjeta>
  )
}

interface FilaHorario {
  abierto: boolean
  inicio: string
  fin: string
  /** Descanso a mitad del día (por ejemplo, la hora de comer): no se dan citas entre `descansoInicio` y `descansoFin`. */
  conDescanso: boolean
  descansoInicio: string
  descansoFin: string
}

const esRango = (v: unknown): v is RangoHoras =>
  Array.isArray(v) && v.length === 2 && typeof v[0] === 'string' && typeof v[1] === 'string'

const FILA_CERRADA: FilaHorario = {
  abierto: false, inicio: '09:00', fin: '18:00', conDescanso: false, descansoInicio: '14:00', descansoFin: '16:00',
}

/** Lee un día de `horario_citas`: un rango `["09:00","20:00"]` o, con descanso, `[["09:00","14:00"],["16:00","20:00"]]`. */
function leerDia(v: unknown): FilaHorario {
  if (esRango(v)) return { ...FILA_CERRADA, abierto: true, inicio: v[0], fin: v[1] }
  if (Array.isArray(v)) {
    const rangos = v.filter(esRango).sort((a, b) => a[0].localeCompare(b[0]))
    if (rangos.length === 1) return { ...FILA_CERRADA, abierto: true, inicio: rangos[0][0], fin: rangos[0][1] }
    if (rangos.length >= 2) {
      const ultimo = rangos[rangos.length - 1]
      return {
        abierto: true, inicio: rangos[0][0], fin: ultimo[1],
        conDescanso: true, descansoInicio: rangos[0][1], descansoFin: rangos[1][0],
      }
    }
  }
  return { ...FILA_CERRADA }
}

function leerHorario(h: HorarioCitas | null | undefined): Record<Dia, FilaHorario> {
  const r = {} as Record<Dia, FilaHorario>
  for (const d of DIAS) r[d] = leerDia(h?.[d])
  return r
}

const HORA = /^\d{2}:\d{2}$/

/** Horario de citas por día → `horario_citas` con llaves sin acento y `null` los días cerrados. */
export function HorarioDeCitas({ negocio, alGuardar, avisar }: {
  negocio: Negocio
  alGuardar: (cambio: CambioNegocio) => void
  avisar: Avisar
}) {
  const [filas, setFilas] = useState(() => leerHorario(negocio.horario_citas))
  const [guardando, setGuardando] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const poner = (d: Dia, cambio: Partial<FilaHorario>) => setFilas(prev => ({ ...prev, [d]: { ...prev[d], ...cambio } }))

  function copiarLunes() {
    setFilas(prev => {
      const r = { ...prev }
      for (const d of DIAS) if (d !== 'lunes' && d !== 'domingo' && d !== 'sabado') r[d] = { ...prev.lunes }
      return r
    })
  }

  async function guardar() {
    const horario = {} as Record<Dia, RangoHoras | RangoHoras[] | null>
    for (const d of DIAS) {
      const f = filas[d]
      if (!f.abierto) { horario[d] = null; continue }
      if (!HORA.test(f.inicio) || !HORA.test(f.fin)) return setError(`${NOMBRES_DIA[d]}: escribe la hora de inicio y de fin.`)
      if (f.inicio >= f.fin) return setError(`${NOMBRES_DIA[d]}: la hora de inicio debe ser antes que la de fin.`)
      if (!f.conDescanso) { horario[d] = [f.inicio, f.fin]; continue }
      if (!HORA.test(f.descansoInicio) || !HORA.test(f.descansoFin)) return setError(`${NOMBRES_DIA[d]}: escribe a qué hora empieza y termina el descanso.`)
      if (!(f.inicio < f.descansoInicio && f.descansoInicio < f.descansoFin && f.descansoFin < f.fin)) {
        return setError(`${NOMBRES_DIA[d]}: el descanso debe quedar dentro del horario (después de abrir y antes de cerrar).`)
      }
      horario[d] = [[f.inicio, f.descansoInicio], [f.descansoFin, f.fin]]
    }
    setError(null)
    setGuardando(true)
    const fallo = await guardarNegocio(negocio.id, { horario_citas: horario })
    setGuardando(false)
    if (fallo) return setError(fallo)
    alGuardar({ horario_citas: horario })
    avisar('Horario de citas guardado')
  }

  return (
    <Tarjeta>
      <div className="flex flex-wrap items-start justify-between gap-3 mb-3">
        <div>
          <h2 className="text-xl font-bold">Horario de citas</h2>
          <p className="text-base text-stone-600">
            La recepcionista solo ofrece citas dentro de este horario, cada 30 minutos. Marca &quot;Descanso&quot; si cierran a comer.
          </p>
        </div>
        <button type="button" onClick={copiarLunes} className={estiloBoton.chico}>Copiar el lunes de martes a viernes</button>
      </div>
      <ul className="divide-y divide-stone-100">
        {DIAS.map(d => {
          const f = filas[d]
          return (
            <li key={d} className="py-3 flex flex-wrap items-center gap-3">
              <label className="flex items-center gap-3 w-44 cursor-pointer">
                <input type="checkbox" checked={f.abierto} onChange={e => poner(d, { abierto: e.target.checked })} className="h-5 w-5 accent-teal-600" />
                <span className="text-lg font-semibold">{NOMBRES_DIA[d]}</span>
              </label>
              {f.abierto ? (
                <div className="flex flex-wrap items-center gap-2">
                  <label className="sr-only" htmlFor={`ini-${d}`}>Inicio del {NOMBRES_DIA[d]}</label>
                  <input id={`ini-${d}`} type="time" step={1800} value={f.inicio} onChange={e => poner(d, { inicio: e.target.value })}
                    className="px-3 py-2 rounded-xl border border-stone-300 bg-white text-lg" />
                  <span className="text-base text-stone-500">a</span>
                  <label className="sr-only" htmlFor={`fin-${d}`}>Fin del {NOMBRES_DIA[d]}</label>
                  <input id={`fin-${d}`} type="time" step={1800} value={f.fin} onChange={e => poner(d, { fin: e.target.value })}
                    className="px-3 py-2 rounded-xl border border-stone-300 bg-white text-lg" />
                  <label className="ml-2 flex items-center gap-2 cursor-pointer text-base text-stone-700">
                    <input type="checkbox" checked={f.conDescanso} onChange={e => poner(d, { conDescanso: e.target.checked })}
                      className="h-5 w-5 accent-teal-600" />
                    Descanso
                  </label>
                  {f.conDescanso && (
                    <>
                      <label className="sr-only" htmlFor={`dini-${d}`}>Empieza el descanso del {NOMBRES_DIA[d]}</label>
                      <input id={`dini-${d}`} type="time" step={1800} value={f.descansoInicio}
                        onChange={e => poner(d, { descansoInicio: e.target.value })}
                        className="px-3 py-2 rounded-xl border border-stone-300 bg-white text-lg" />
                      <span className="text-base text-stone-500">a</span>
                      <label className="sr-only" htmlFor={`dfin-${d}`}>Termina el descanso del {NOMBRES_DIA[d]}</label>
                      <input id={`dfin-${d}`} type="time" step={1800} value={f.descansoFin}
                        onChange={e => poner(d, { descansoFin: e.target.value })}
                        className="px-3 py-2 rounded-xl border border-stone-300 bg-white text-lg" />
                    </>
                  )}
                </div>
              ) : (
                <span className="text-base text-stone-500">Sin citas este día</span>
              )}
            </li>
          )
        })}
      </ul>
      {error && <p role="alert" className="mt-2 text-base font-semibold text-red-700">{error}</p>}
      <button type="button" onClick={guardar} disabled={guardando} className={`mt-3 ${estiloBoton.principal}`}>
        {guardando ? 'Guardando…' : 'Guardar horario'}
      </button>
    </Tarjeta>
  )
}

/** Políticas del negocio: una lista de textos cortos que la recepcionista puede decir. */
export function Politicas({ negocio, alGuardar, avisar }: {
  negocio: Negocio
  alGuardar: (cambio: CambioNegocio) => void
  avisar: Avisar
}) {
  const [lista, setLista] = useState<string[]>(() =>
    Array.isArray(negocio.politicas) ? negocio.politicas.filter((p): p is string => typeof p === 'string') : [])
  const [guardando, setGuardando] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function guardar() {
    const limpias = lista.map(p => p.trim()).filter(Boolean)
    setError(null)
    setGuardando(true)
    const fallo = await guardarNegocio(negocio.id, { politicas: limpias })
    setGuardando(false)
    if (fallo) return setError(fallo)
    setLista(limpias)
    alGuardar({ politicas: limpias })
    avisar('Políticas guardadas')
  }

  return (
    <Tarjeta>
      <h2 className="text-xl font-bold">Políticas</h2>
      <p className="mb-3 text-base text-stone-600">
        Reglas que la recepcionista explica a los clientes. Por ejemplo: &quot;Si llega 15 minutos tarde, se reagenda&quot;.
      </p>
      {lista.length === 0 && <p className="mb-3 text-base text-stone-500">Todavía no hay políticas.</p>}
      <ol className="space-y-2">
        {lista.map((p, i) => (
          <li key={i} className="flex items-start gap-2">
            <span className="mt-3 w-6 text-right text-base font-bold text-stone-400">{i + 1}.</span>
            <label className="sr-only" htmlFor={`politica-${i}`}>Política {i + 1}</label>
            <textarea id={`politica-${i}`} value={p} rows={2} onChange={e => setLista(prev => prev.map((x, j) => (j === i ? e.target.value : x)))}
              className={estiloCampo} />
            <button type="button" onClick={() => setLista(prev => prev.filter((_, j) => j !== i))} className={`mt-1 ${estiloBoton.chicoPeligro}`}
              aria-label={`Quitar la política ${i + 1}`}>
              Quitar
            </button>
          </li>
        ))}
      </ol>
      {error && <p role="alert" className="mt-2 text-base font-semibold text-red-700">{error}</p>}
      <div className="mt-3 flex flex-wrap gap-2">
        <button type="button" onClick={() => setLista(prev => [...prev, ''])} className={estiloBoton.secundario}>➕ Agregar política</button>
        <button type="button" onClick={guardar} disabled={guardando} className={estiloBoton.principal}>{guardando ? 'Guardando…' : 'Guardar políticas'}</button>
      </div>
    </Tarjeta>
  )
}
