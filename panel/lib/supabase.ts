import { createClient } from '@supabase/supabase-js'

const url = process.env.NEXT_PUBLIC_SUPABASE_URL?.trim() || ''
const llavePublica = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY?.trim() || ''

/**
 * Si faltan las variables de `.env.local`, el panel compila igual (para `npm run build` sin llaves) y
 * la pantalla de entrada avisa que falta configurar la conexión. Los valores de relleno no son de nadie.
 */
export const supabaseConfigurado = /^https?:\/\//.test(url) && llavePublica.length > 0

export const supabase = createClient(
  supabaseConfigurado ? url : 'http://localhost:54321',
  supabaseConfigurado ? llavePublica : 'falta-configurar',
)
