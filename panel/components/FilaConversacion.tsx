'use client'

import Link from 'next/link'
import { CANALES, ESTADOS_CONVERSACION, nombreDe, telefonoDe, vistaPrevia } from '../lib/estados'
import { cuando, telefonoBonito } from '../lib/fechas'
import type { Conversacion, Mensaje } from '../lib/tipos'
import { Etiqueta } from './ui'

/** Un renglón de conversación: canal, nombre, teléfono, último mensaje y estado. Lleva al detalle. */
export function FilaConversacion({ c, ultimo, zona, asistente, seleccionada = false }: {
  c: Conversacion
  ultimo?: Mensaje
  zona: string
  asistente: string
  seleccionada?: boolean
}) {
  const canal = CANALES[c.canal] ?? CANALES.prueba
  const estado = ESTADOS_CONVERSACION[c.estado] ?? ESTADOS_CONVERSACION.BOT
  const nombre = nombreDe(c)
  const tel = telefonoDe(c)
  const quien = ultimo
    ? { cliente: '', asistente: `${asistente}: `, humano: 'Equipo: ', sistema: 'Aviso: ' }[ultimo.rol] ?? ''
    : ''
  const previa = ultimo ? vistaPrevia(ultimo.texto, ultimo.tipo) : c.resumen

  return (
    <Link
      href={`/platicas?c=${c.id}`}
      aria-current={seleccionada ? 'true' : undefined}
      className={`block px-4 py-3 transition-colors ${
        seleccionada ? 'bg-teal-50' : c.estado === 'URGENCIA' ? 'bg-red-50 hover:bg-red-100' : 'hover:bg-stone-50'
      }`}
    >
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <Etiqueta clase={canal.clase}><span aria-hidden="true">{canal.icono}</span>{canal.texto}</Etiqueta>
        <span className="text-lg font-bold text-stone-900 truncate max-w-[60%]">{nombre}</span>
        {tel && nombre !== telefonoBonito(tel) && <span className="text-base text-stone-500">{telefonoBonito(tel)}</span>}
        <span className="ml-auto text-sm text-stone-500 whitespace-nowrap">{cuando(c.ultimo_mensaje_en, zona)}</span>
      </div>
      <div className="mt-1 flex items-start justify-between gap-3">
        <p className="text-base text-stone-700 line-clamp-2 min-w-0">
          {previa ? <><span className="font-semibold text-stone-500">{quien}</span>{previa}</> : <span className="italic text-stone-400">Sin mensajes</span>}
        </p>
        <Etiqueta clase={estado.clase}>{estado.texto}</Etiqueta>
      </div>
    </Link>
  )
}
