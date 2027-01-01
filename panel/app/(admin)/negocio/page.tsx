'use client'

import { useCallback, useState } from 'react'
import { supabase } from '../../../lib/supabase'
import { useSesion } from '../../../lib/sesion'
import { useAlCargar } from '../../../lib/tiempoReal'
import { textoErrorBase } from '../../../lib/datos'
import type { CambioNegocio, Negocio, PreguntaFrecuente, Servicio } from '../../../lib/tipos'
import { DatosGenerales, HorarioDeCitas, Politicas } from '../../../components/negocio/DatosNegocio'
import { Servicios } from '../../../components/negocio/Servicios'
import { Preguntas } from '../../../components/negocio/Preguntas'
import { Alerta, Cargando, Encabezado, estiloBoton, useAviso } from '../../../components/ui'

interface Datos { negocio: Negocio; servicios: Servicio[]; preguntas: PreguntaFrecuente[] }

const COLUMNAS_NEGOCIO =
  'id, nombre, nombre_asistente, giro, direccion, referencias, telefono, telefono_guardia, zona_horaria, urgencias_24h, horario_citas, politicas, bot_activo, es_demo'

export default function PantallaNegocio() {
  const { perfil, recargarPerfil } = useSesion()
  const { avisar, aviso } = useAviso()
  const [datos, setDatos] = useState<Datos | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [vuelta, setVuelta] = useState(0)

  // Solo se carga al entrar (o con "Volver a cargar"): así no se borra lo que estás escribiendo
  const cargar = useCallback(async () => {
    const id = perfil.negocio_id
    const [n, s, p] = await Promise.all([
      supabase.from('negocios').select(COLUMNAS_NEGOCIO).eq('id', id).maybeSingle(),
      supabase.from('servicios').select('id, clave, nombre, precio, minutos, descripcion, activo, orden').eq('negocio_id', id).order('orden'),
      supabase.from('preguntas_frecuentes').select('id, pregunta, respuesta, activa, orden').eq('negocio_id', id).order('orden'),
    ])
    const fallo = n.error || s.error || p.error
    if (fallo || !n.data) {
      setError(fallo ? textoErrorBase(fallo, 'cargar la información del negocio') : 'No se encontró la información de tu veterinaria.')
      return
    }
    setError(null)
    setDatos({ negocio: n.data as Negocio, servicios: (s.data as Servicio[]) ?? [], preguntas: (p.data as PreguntaFrecuente[]) ?? [] })
    setVuelta(v => v + 1)
  }, [perfil.negocio_id])

  useAlCargar(cargar)

  const alGuardar = useCallback((cambio: CambioNegocio) => {
    setDatos(d => (d ? { ...d, negocio: { ...d.negocio, ...cambio } } : d))
    if (cambio.nombre !== undefined || cambio.zona_horaria !== undefined || cambio.nombre_asistente !== undefined) recargarPerfil()
  }, [recargarPerfil])

  return (
    <>
      <Encabezado
        titulo="Información del negocio"
        descripcion="Lo que la recepcionista sabe y dice: datos, horario, precios y respuestas. Los cambios se usan desde el siguiente mensaje."
      >
        {datos && (
          <button onClick={() => { if (window.confirm('¿Volver a cargar? Se pierde lo que no hayas guardado.')) cargar() }} className={`${estiloBoton.secundario} whitespace-nowrap`}>
            🔄 Volver a cargar
          </button>
        )}
      </Encabezado>

      {error && <Alerta className="mb-4">{error}</Alerta>}
      {!datos && !error && <Cargando texto="Cargando la información…" />}

      {datos && (
        <div key={vuelta} className="space-y-4">
          {datos.negocio.es_demo && (
            <Alerta tono="info">
              🧪 Modo demostración: las confirmaciones de cita llevan la nota &quot;(Mensaje de demostración)&quot;.
            </Alerta>
          )}
          <DatosGenerales negocio={datos.negocio} alGuardar={alGuardar} avisar={avisar} />
          <HorarioDeCitas negocio={datos.negocio} alGuardar={alGuardar} avisar={avisar} />
          <Servicios negocioId={perfil.negocio_id} inicial={datos.servicios} avisar={avisar} />
          <Preguntas negocioId={perfil.negocio_id} inicial={datos.preguntas} avisar={avisar} />
          <Politicas negocio={datos.negocio} alGuardar={alGuardar} avisar={avisar} />
        </div>
      )}

      {aviso}
    </>
  )
}
