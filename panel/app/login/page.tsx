'use client'

import { Suspense, useState } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { supabase, supabaseConfigurado } from '../../lib/supabase'
import { estiloCampo } from '../../components/ui'

function FormularioLogin() {
  const router = useRouter()
  const parametros = useSearchParams()
  const [correo, setCorreo] = useState('')
  const [contrasena, setContrasena] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [cargando, setCargando] = useState(false)

  async function entrar(e: React.FormEvent) {
    e.preventDefault()
    setCargando(true)
    setError(null)
    try {
      const { error } = await supabase.auth.signInWithPassword({ email: correo.trim(), password: contrasena })
      if (error) {
        setError(error.status === 400 || /invalid/i.test(error.message)
          ? 'Correo o contraseña incorrectos'
          : 'No se pudo entrar. Revisa tu internet e intenta otra vez.')
        return
      }
    } catch {
      setError('No se pudo entrar. Revisa tu internet e intenta otra vez.')
      return
    } finally {
      setCargando(false)
    }
    const siguiente = parametros.get('siguiente')
    router.replace(siguiente && siguiente.startsWith('/') && !siguiente.startsWith('//') && siguiente !== '/login' ? siguiente : '/hoy')
  }

  return (
    <form onSubmit={entrar} className="w-full max-w-sm bg-white border border-stone-200 rounded-3xl p-8 space-y-5 shadow-sm">
      <div className="text-center">
        <div className="mx-auto h-12 w-12 rounded-2xl bg-teal-600 flex items-center justify-center text-2xl" aria-hidden="true">🐾</div>
        <h1 className="mt-3 text-3xl font-bold text-stone-900">Recepcionista</h1>
        <p className="text-base text-stone-600">Entra con la cuenta de tu veterinaria</p>
      </div>
      {!supabaseConfigurado && (
        <p role="alert" className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-base text-amber-900">
          Falta conectar el panel con la base de datos (archivo <strong>.env.local</strong>). Mientras tanto no se puede entrar.
        </p>
      )}
      <label className="block space-y-1.5">
        <span className="text-base font-semibold text-stone-700">Correo</span>
        <input
          type="email" required autoComplete="email" value={correo} onChange={e => setCorreo(e.target.value)}
          className={estiloCampo}
        />
      </label>
      <label className="block space-y-1.5">
        <span className="text-base font-semibold text-stone-700">Contraseña</span>
        <input
          type="password" required autoComplete="current-password" value={contrasena} onChange={e => setContrasena(e.target.value)}
          className={estiloCampo}
        />
      </label>
      {error && <p role="alert" className="text-base text-red-700 font-semibold">{error}</p>}
      <button
        type="submit" disabled={cargando || !supabaseConfigurado}
        className="w-full py-3.5 rounded-xl bg-teal-600 hover:bg-teal-700 disabled:opacity-50 text-white text-lg font-bold transition"
      >
        {cargando ? 'Entrando...' : 'Entrar'}
      </button>
    </form>
  )
}

export default function PaginaLogin() {
  return (
    <main className="min-h-screen flex items-center justify-center bg-stone-100 p-4">
      <Suspense>
        <FormularioLogin />
      </Suspense>
    </main>
  )
}
