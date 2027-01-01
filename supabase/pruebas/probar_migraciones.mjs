// Pruebas de las migraciones de la recepcionista con PGlite (Postgres 17 en memoria, sin red).
// Uso: cd supabase/pruebas && npm install && npm test
import { PGlite } from '@electric-sql/pglite'
import { btree_gist } from '@electric-sql/pglite/contrib/btree_gist'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const raiz = process.argv[2] ?? join(import.meta.dirname, '..') // carpeta supabase/
const leer = f => readFileSync(join(raiz, f), 'utf8')
const db = new PGlite({ extensions: { btree_gist } })

let oks = 0
let fallos = 0
const ok = (cond, msg) => {
  console.log(`${cond ? 'OK   ' : 'FALLA'} ${msg}`)
  if (cond) oks++
  else fallos++
}
const seccion = t => console.log(`\n== ${t}`)
const q = async (sql, params = []) => (await db.query(sql, params)).rows
const uno = async (sql, params = []) => (await db.query(sql, params)).rows[0]
const filas = async (sql, params = []) => (await db.query(sql, params)).affectedRows
const esperaError = async (sql, params, patron, msg) => {
  try {
    await db.query(sql, params)
    ok(false, `${msg} (no falló)`)
  } catch (e) {
    ok(patron.test(e.message), `${msg} -> ${e.message}`)
  }
}
const pausa = ms => new Promise(r => setTimeout(r, ms))

// Ejecuta fn con un rol de Supabase. uid = auth.uid() (vacío = sin sesión).
async function como(rol, uid, fn) {
  await db.query(`select set_config('request.jwt.claim.sub', $1, false)`, [uid ?? ''])
  await db.exec(`set role ${rol}`)
  try {
    return await fn()
  } finally {
    await db.exec('reset role')
    await db.query(`select set_config('request.jwt.claim.sub', '', false)`)
  }
}

// ---------------------------------------------------------------------------
// Simulación mínima de Supabase
// ---------------------------------------------------------------------------
await db.exec(`
  create role anon nologin;
  create role authenticated nologin;
  create role service_role nologin bypassrls;
  create schema auth;
  create schema extensions;
  create function auth.uid() returns uuid language sql stable
    as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
  grant usage on schema auth, public, extensions to anon, authenticated, service_role;
  grant execute on function auth.uid() to anon, authenticated, service_role;
  -- Como Supabase: todo lo nuevo de public se le da a anon, authenticated y service_role
  alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
  alter default privileges in schema public grant all on sequences to anon, authenticated, service_role;
  alter default privileges in schema public grant all on functions to anon, authenticated, service_role;
  create publication supabase_realtime;
`)
// Peor caso: además, alguien abrió todo a mano
const abrirTodo = `
  grant all on all tables in schema public to anon, authenticated, service_role;
  grant all on all sequences in schema public to anon, authenticated, service_role;
  grant all on all functions in schema public to public, anon, authenticated, service_role;
`

const TABLAS = ['negocios', 'perfiles_usuarios', 'servicios', 'preguntas_frecuentes', 'whatsapp_cuentas',
  'whatsapp_mensajes_procesados', 'conversaciones', 'mensajes', 'citas', 'urgencias', 'pendientes', 'uso_ia']
const SOLO_BACKEND = ['whatsapp_cuentas', 'whatsapp_mensajes_procesados', 'uso_ia']
const CON_NEGOCIO = TABLAS.filter(t => t !== 'negocios')

// ---------------------------------------------------------------------------
seccion('Migraciones y semilla (dos vueltas)')
// ---------------------------------------------------------------------------
for (const vuelta of [1, 2]) {
  try {
    await db.exec(leer('migraciones/01_esquema.sql'))
    await db.exec(abrirTodo)
    for (const f of ['02_seguridad.sql', '03_funciones.sql', '04_tiempo_real.sql']) await db.exec(leer(`migraciones/${f}`))
    await db.exec(leer('semilla_demo.sql'))
    ok(true, `vuelta ${vuelta}: 01, 02, 03, 04 y semilla sin error`)
  } catch (e) {
    ok(false, `vuelta ${vuelta}: ${e.message}`)
    console.log('\nNo tiene caso seguir si las migraciones fallan.')
    process.exit(1)
  }
}

// ---------------------------------------------------------------------------
seccion('Esquema igual al contrato (3.1)')
// ---------------------------------------------------------------------------
const TZ = 'timestamp with time zone'
const ESQUEMA = {
  negocios: `id uuid, nombre text, nombre_asistente text, giro text, direccion text, referencias text, telefono text,
    telefono_guardia text, zona_horaria text, urgencias_24h boolean, horario_citas jsonb, politicas jsonb,
    bot_activo boolean, es_demo boolean, created_at TZ`,
  perfiles_usuarios: 'id uuid, user_id uuid, negocio_id uuid, nombre text, rol text, created_at TZ',
  servicios: `id uuid, negocio_id uuid, clave text, nombre text, precio numeric(10,2), minutos integer,
    descripcion text, activo boolean, orden integer, created_at TZ`,
  preguntas_frecuentes: 'id uuid, negocio_id uuid, pregunta text, respuesta text, activa boolean, orden integer, created_at TZ',
  whatsapp_cuentas: 'id uuid, negocio_id uuid, phone_number_id text, numero_visible text, access_token text?, activo boolean, created_at TZ',
  whatsapp_mensajes_procesados: 'wa_message_id text, negocio_id uuid, created_at TZ',
  conversaciones: `id uuid, negocio_id uuid, canal text, contacto text, nombre_contacto text, telefono text, estado text,
    tomada_por uuid?, ultimo_mensaje_en TZ, ultimo_mensaje_cliente_en TZ?, resumen text, created_at TZ, updated_at TZ`,
  mensajes: 'id uuid, negocio_id uuid, conversacion_id uuid, rol text, texto text, tipo text, wa_message_id text?, created_at TZ',
  citas: `id uuid, negocio_id uuid, folio text, servicio_id uuid, inicio TZ, fin TZ, nombre_dueno text, mascota text,
    especie text, telefono text, motivo text, estado text, origen text, conversacion_id uuid?,
    recordatorio_enviado_en TZ?, created_at TZ, updated_at TZ`,
  urgencias: `id uuid, negocio_id uuid, conversacion_id uuid?, canal text, nombre_dueno text, telefono text,
    descripcion text, estado text, atendida_por uuid?, atendida_en TZ?, created_at TZ`,
  pendientes: `id uuid, negocio_id uuid, conversacion_id uuid?, canal text, nombre text, telefono text, motivo text,
    estado text, resuelto_en TZ?, created_at TZ`,
  uso_ia: `id bigint, negocio_id uuid?, proveedor text, modelo text, para text, tokens_entrada integer,
    tokens_cache integer, tokens_salida integer, costo_usd numeric(12,6), created_at TZ`,
}

for (const [tabla, spec] of Object.entries(ESQUEMA)) {
  // separa por comas, menos las de numeric(10,2)
  const esperado = spec.split(/,(?![^(]*\))/).map(s => s.trim().replace(/\bTZ\b/, TZ)).sort()
  const real = (await q(
    `select a.attname || ' ' || format_type(a.atttypid, a.atttypmod) || case when a.attnotnull then '' else '?' end as c
       from pg_attribute a where a.attrelid = ('public.' || $1)::regclass and a.attnum > 0 and not a.attisdropped`,
    [tabla])).map(r => r.c).sort()
  const faltan = esperado.filter(c => !real.includes(c))
  const sobran = real.filter(c => !esperado.includes(c))
  ok(!faltan.length && !sobran.length,
    `${tabla}: columnas, tipos y nulos${faltan.length ? ` | faltan: ${faltan}` : ''}${sobran.length ? ` | sobran: ${sobran}` : ''}`)
}

const fks = await q(`
  select c.conrelid::regclass::text tabla, a.attname col, c.confrelid::regclass::text ref, c.confdeltype del
    from pg_constraint c join pg_attribute a on a.attrelid = c.conrelid and a.attnum = c.conkey[1]
   where c.contype = 'f' and c.connamespace = 'public'::regnamespace`)
const fk = (t, col) => fks.find(f => f.tabla === t && f.col === col)
ok(CON_NEGOCIO.every(t => fk(t, 'negocio_id')?.ref === 'negocios'), 'todas las tablas (salvo negocios) tienen negocio_id -> negocios(id)')
ok(fk('mensajes', 'conversacion_id')?.del === 'c', 'mensajes.conversacion_id on delete cascade')
ok(['citas', 'urgencias', 'pendientes'].every(t => fk(t, 'conversacion_id')?.del === 'n'), 'citas/urgencias/pendientes.conversacion_id on delete set null')
ok(fk('citas', 'servicio_id')?.ref === 'servicios', 'citas.servicio_id -> servicios(id)')

// Valores por defecto
const negMin = await uno(`insert into negocios (nombre) values ('Mínimo') returning *`)
ok(negMin.nombre_asistente === 'Lucía' && negMin.giro === 'veterinaria' && negMin.direccion === '' &&
  negMin.referencias === '' && negMin.telefono === '' && negMin.telefono_guardia === '' &&
  negMin.zona_horaria === 'America/Mexico_City' && negMin.urgencias_24h === true && negMin.bot_activo === true &&
  negMin.es_demo === true && JSON.stringify(negMin.horario_citas) === '{}' && JSON.stringify(negMin.politicas) === '[]' &&
  negMin.created_at instanceof Date, 'negocios: valores por defecto del contrato')
await db.query(`delete from negocios where id = $1`, [negMin.id])
await esperaError(`insert into negocios (nombre, politicas) values ('X', '{}')`, [], /negocios_politicas_es_lista/, 'politicas debe ser lista')
await esperaError(`insert into negocios (nombre, horario_citas) values ('X', '[]')`, [], /negocios_horario_es_objeto/, 'horario_citas debe ser objeto')

// ---------------------------------------------------------------------------
seccion('Semilla del negocio demo')
// ---------------------------------------------------------------------------
const A = '00000000-0000-4000-8000-000000000001'
const demo = JSON.parse(leer('pruebas/negocio_demo.json'))
const negA = await uno(`select * from negocios where id = $1`, [A])
ok(!!negA, 'existe el negocio demo con id fijo')
ok(negA.nombre === demo.nombre && negA.nombre_asistente === demo.nombre_asistente && negA.direccion === demo.direccion &&
  negA.referencias === demo.referencias && negA.zona_horaria === demo.zona_horaria && negA.urgencias_24h === demo.urgencias_24h &&
  negA.es_demo === true && negA.bot_activo === true && negA.giro === 'veterinaria', 'datos generales iguales a negocio_demo.json')
ok(JSON.stringify(negA.horario_citas) === JSON.stringify(demo.horario_citas) ||
  Object.keys(demo.horario_citas).every(d => JSON.stringify(negA.horario_citas[d]) === JSON.stringify(demo.horario_citas[d])),
  'horario_citas igual al JSON')
ok(JSON.stringify(Object.keys(negA.horario_citas).sort()) ===
  JSON.stringify(['domingo', 'jueves', 'lunes', 'martes', 'miercoles', 'sabado', 'viernes']), 'llaves del horario sin acento')
ok(JSON.stringify(negA.politicas) === JSON.stringify(demo.politicas), 'políticas iguales al JSON')
ok(/^\d{10}$/.test(negA.telefono) && /^\d{10}$/.test(negA.telefono_guardia), `teléfonos de ejemplo de 10 dígitos (${negA.telefono}, ${negA.telefono_guardia})`)
const servA = await q(`select clave, nombre, precio, minutos, activo from servicios where negocio_id = $1 order by orden`, [A])
ok(servA.length === demo.servicios.length && demo.servicios.every((s, i) =>
  servA[i].clave === s.clave && servA[i].nombre === s.nombre && Number(servA[i].precio) === s.precio &&
  servA[i].minutos === s.minutos && servA[i].activo), `servicios iguales al JSON (${servA.length}, sin duplicar tras 2 vueltas)`)
const pfA = await q(`select pregunta, respuesta from preguntas_frecuentes where negocio_id = $1 and activa`, [A])
ok(pfA.length === 8, `8 preguntas frecuentes activas, sin duplicar tras 2 vueltas (hay ${pfA.length})`)
ok((await uno(`select count(*)::int n from whatsapp_cuentas`)).n === 0 && (await uno(`select count(*)::int n from perfiles_usuarios`)).n === 0,
  'la semilla no crea whatsapp_cuentas ni usuarios')

// ---------------------------------------------------------------------------
// Datos de prueba: negocio B, usuarios y una fila de cada tabla en cada negocio
// ---------------------------------------------------------------------------
const B = (await uno(`insert into negocios (nombre, bot_activo) values ('Clínica B', true) returning id`)).id
await db.query(`insert into servicios (negocio_id, clave, nombre, precio, minutos) values
  ($1, 'consulta', 'Consulta B', 400, 30), ($1, 'solo_b', 'Solo en B', 100, 15)`, [B])
await db.query(`insert into servicios (negocio_id, clave, nombre, precio, minutos, activo) values
  ($1, 'inactivo', 'Servicio dado de baja', 100, 30, false)`, [A])
const uA = '11111111-1111-4111-8111-111111111111'
const uA2 = '11111111-1111-4111-8111-222222222222'
const uB = '22222222-2222-4222-8222-222222222222'
const uSinPerfil = '33333333-3333-4333-8333-333333333333'
await db.query(`insert into perfiles_usuarios (user_id, negocio_id, nombre, rol) values
  ($1, $3, 'Ana', 'ADMIN'), ($2, $3, 'Beto', 'RECEPCION'), ($4, $5, 'Carla', 'ADMIN')`, [uA, uA2, A, uB, B])
await esperaError(`insert into perfiles_usuarios (user_id, negocio_id, rol) values (gen_random_uuid(), $1, 'DUEÑO')`, [A], /check/, 'rol solo ADMIN o RECEPCION')

const datos = {}
for (const [N, n] of [[A, 'A'], [B, 'B']]) {
  const c = await uno(`insert into conversaciones (negocio_id, canal, contacto, nombre_contacto, telefono)
    values ($1, 'whatsapp', '5215512345678', 'Cliente ${n}', '5512345678') returning *`, [N])
  await db.query(`insert into mensajes (negocio_id, conversacion_id, rol, texto) values ($1, $2, 'cliente', 'Hola ${n}')`, [N, c.id])
  await db.query(`insert into urgencias (negocio_id, conversacion_id, canal, descripcion) values ($1, $2, 'whatsapp', 'No respira')`, [N, c.id])
  await db.query(`insert into pendientes (negocio_id, conversacion_id, canal, motivo) values ($1, $2, 'whatsapp', 'Llamar de regreso')`, [N, c.id])
  await db.query(`insert into preguntas_frecuentes (negocio_id, pregunta, respuesta) values ($1, '¿Pregunta ${n}?', 'Respuesta ${n}')`, [N])
  await db.query(`insert into whatsapp_cuentas (negocio_id, phone_number_id) values ($1, 'pnid-${n}')`, [N])
  await db.query(`insert into whatsapp_mensajes_procesados (wa_message_id, negocio_id) values ('wamid-${n}', $1)`, [N])
  await db.query(`insert into uso_ia (negocio_id, proveedor, modelo, para) values ($1, 'gemini', 'gemini-3.8-flash', 'whatsapp')`, [N])
  datos[n] = { conv: c }
}

// ---------------------------------------------------------------------------
seccion('agendar_cita (como service_role)')
// ---------------------------------------------------------------------------
const dia = h => `2026-12-03T${h}:00-06:00`
const agendar = (neg, clave, inicio, extra = {}) => db.query(
  `select * from agendar_cita($1, $2, $3::timestamptz, 'Ana López', '5512345678', 'Max', 'perro', $4, $5, $6)`,
  [neg, clave, inicio, 'motivo' in extra ? extra.motivo : 'vacuna anual', extra.origen ?? 'whatsapp', extra.conv ?? null])
  .then(r => r.rows[0])
const minutos = c => (c.fin.getTime() - c.inicio.getTime()) / 60000

await como('service_role', null, async () => {
  const c1 = await agendar(A, 'consulta', dia('10:00'), { conv: datos.A.conv.id })
  ok(c1.folio === 'C-0001', `A: primera cita con folio C-0001 (dio ${c1.folio})`)
  ok(minutos(c1) === 30 && c1.inicio.getTime() === new Date(dia('10:00')).getTime(), `A: consulta 10:00, fin = inicio + 30 min (${minutos(c1)})`)
  const idConsulta = (await uno(`select id from servicios where negocio_id = $1 and clave = 'consulta'`, [A])).id
  ok(c1.id && c1.negocio_id === A && c1.servicio_id === idConsulta && c1.estado === 'AGENDADA' && c1.origen === 'whatsapp' &&
    c1.conversacion_id === datos.A.conv.id && c1.nombre_dueno === 'Ana López' && c1.mascota === 'Max' && c1.especie === 'perro' &&
    c1.telefono === '5512345678' && c1.motivo === 'vacuna anual' && c1.recordatorio_enviado_en === null &&
    c1.created_at instanceof Date && c1.updated_at instanceof Date, 'devuelve la fila completa de la cita')
  datos.A.c1 = c1

  const c2 = await agendar(A, 'vacuna', dia('11:00'))
  ok(c2.folio === 'C-0002' && minutos(c2) === 20, `A: segunda cita C-0002, vacuna de 20 min (${c2.folio}, ${minutos(c2)})`)
  const b1 = await agendar(B, 'consulta', dia('10:00'), { conv: datos.B.conv.id })
  ok(b1.folio === 'C-0001', `B empieza en C-0001 aunque A ya tiene 2 (dio ${b1.folio}), y a la misma hora que A`)
  datos.B.c1 = b1

  const ocupado = /^HORARIO_OCUPADO/
  await esperaError(`select agendar_cita($1, 'consulta', $2, 'X', '5500000000', 'Y', 'gato', '', 'whatsapp', null)`, [A, dia('10:15')], ocupado, 'A: 10:15 se encima con 10:00-10:30')
  await esperaError(`select agendar_cita($1, 'vacuna', $2, 'X', '5500000000', 'Y', 'gato', '', 'whatsapp', null)`, [A, dia('09:50')], ocupado, 'A: 09:50-10:10 se encima por el inicio')
  await esperaError(`select agendar_cita($1, 'estetica', $2, 'X', '5500000000', 'Y', 'gato', '', 'whatsapp', null)`, [A, dia('10:50')], ocupado, 'A: 10:50-11:50 envuelve a 11:00-11:20')
  await esperaError(`select agendar_cita($1, 'consulta', $2, 'X', '5500000000', 'Y', 'gato', '', 'whatsapp', null)`, [A, dia('10:00')], ocupado, 'A: misma hora exacta')

  const c3 = await agendar(A, 'estetica', dia('09:00'))
  ok(c3.folio === 'C-0003' && minutos(c3) === 60, `A: 09:00-10:00 termina justo cuando empieza otra: se permite (${c3.folio})`)
  const c4 = await agendar(A, 'vacuna', dia('10:30'), { origen: 'llamada' })
  ok(c4.folio === 'C-0004' && c4.origen === 'llamada', `A: 10:30 empieza justo cuando termina otra: se permite (${c4.folio})`)

  await db.query(`update citas set estado = 'CANCELADA' where id = $1`, [c2.id])
  const c5 = await agendar(A, 'consulta', dia('11:00'), { origen: 'panel', motivo: null })
  ok(c5.folio === 'C-0005' && c5.motivo === '' && c5.origen === 'panel', `A: la cita CANCELADA de las 11:00 ya no bloquea (${c5.folio}); motivo null -> ''`)
  await db.query(`update citas set estado = 'ATENDIDA' where id = $1`, [c3.id])
  await db.query(`update citas set estado = 'NO_ASISTIO' where id = $1`, [c4.id])
  const c6 = await agendar(A, 'desparasitacion', dia('09:20'), { origen: 'prueba' })
  const c7 = await agendar(A, 'desparasitacion', dia('10:30'))
  ok(c6.folio === 'C-0006' && c7.folio === 'C-0007', `A: ATENDIDA y NO_ASISTIO tampoco bloquean (${c6.folio}, ${c7.folio})`)

  const noServ = /^SERVICIO_NO_EXISTE/
  await esperaError(`select agendar_cita($1, 'inactivo', $2, 'X', '5500000000', 'Y', 'gato', '', 'whatsapp', null)`, [A, dia('15:00')], noServ, 'servicio inactivo')
  await esperaError(`select agendar_cita($1, 'no_existe', $2, 'X', '5500000000', 'Y', 'gato', '', 'whatsapp', null)`, [A, dia('15:00')], noServ, 'servicio inexistente')
  await esperaError(`select agendar_cita($1, 'solo_b', $2, 'X', '5500000000', 'Y', 'gato', '', 'whatsapp', null)`, [A, dia('15:00')], noServ, 'servicio que solo existe en otro negocio')
  await esperaError(`select agendar_cita($1, null, $2, 'X', '5500000000', 'Y', 'gato', '', 'whatsapp', null)`, [A, dia('15:00')], noServ, 'clave null')
  const noNeg = /^NEGOCIO_NO_EXISTE/
  await esperaError(`select agendar_cita(gen_random_uuid(), 'consulta', $1, 'X', '5500000000', 'Y', 'gato', '', 'whatsapp', null)`, [dia('15:00')], noNeg, 'negocio inexistente')
  await esperaError(`select agendar_cita(null, 'consulta', $1, 'X', '5500000000', 'Y', 'gato', '', 'whatsapp', null)`, [dia('15:00')], noNeg, 'negocio null')
  await esperaError(`select agendar_cita($1, 'consulta', $2, 'X', '5500000000', 'Y', 'gato', '', 'whatsapp', $3)`, [A, dia('15:00'), datos.B.conv.id], /^CONVERSACION_NO_EXISTE/, 'conversación de otro negocio (extra)')
  await esperaError(`select agendar_cita($1, 'consulta', $2, 'X', '5500000000', 'Y', 'gato', '', 'fax', null)`, [A, dia('15:00')], /check/, 'origen fuera de la lista')

  const c8 = await agendar(A, 'consulta', dia('15:00'))
  ok(c8.folio === 'C-0008', `los intentos fallidos no gastan folio (dio ${c8.folio})`)
  const b2 = await agendar(B, 'consulta', dia('11:00'))
  ok(b2.folio === 'C-0002', `B sigue con su propio consecutivo (dio ${b2.folio})`)

  // El candado por negocio se toma y se mantiene hasta el final de la transacción
  await db.exec('begin')
  await agendar(A, 'consulta', dia('16:00'))
  const candados = (await uno(`select count(*)::int n from pg_locks where locktype = 'advisory' and granted`)).n
  await db.exec('rollback')
  const despues = (await uno(`select count(*)::int n from pg_locks where locktype = 'advisory'`)).n
  ok(candados >= 1 && despues === 0, `toma candado por negocio dentro de la transacción y lo suelta al terminar (${candados} -> ${despues})`)
  const c9 = await agendar(A, 'consulta', dia('16:00'))
  ok(c9.folio === 'C-0009', `una cita que se deshizo (rollback) no deja hueco en el folio (dio ${c9.folio})`)
})

// ---------------------------------------------------------------------------
seccion('La base no deja encimar citas aunque se inserte directo (service_role)')
// ---------------------------------------------------------------------------
const idServ = async (neg, clave) => (await uno(`select id from servicios where negocio_id = $1 and clave = $2`, [neg, clave])).id
await como('service_role', null, async () => {
  const consultaA = await idServ(A, 'consulta')
  const directa = (ini, fin, estado = 'AGENDADA', folio = null) => db.query(
    `insert into citas (negocio_id, folio, servicio_id, inicio, fin, nombre_dueno, mascota, especie, telefono, estado, origen)
     values ($1, $2, $3, $4, $5, 'D', 'M', 'gato', '5500000000', $6, 'panel') returning *`,
    [A, folio, consultaA, ini, fin, estado]).then(r => r.rows[0])
  await esperaError(`insert into citas (negocio_id, servicio_id, inicio, fin, nombre_dueno, mascota, especie, telefono, origen)
     values ($1, $2, $3, $4, 'D', 'M', 'gato', '5500000000', 'panel')`, [A, consultaA, dia('10:10'), dia('10:20')],
    /citas_sin_encimarse/, 'insert directo AGENDADA encimada -> restricción de exclusión')
  const cancelada = await directa(dia('10:10'), dia('10:20'), 'CANCELADA')
  ok(cancelada.folio === 'C-0010', `insert directo CANCELADA encimada sí entra, y sin folio recibe el siguiente (${cancelada.folio})`)
  await esperaError(`update citas set estado = 'AGENDADA' where id = $1`, [cancelada.id], /citas_sin_encimarse/, 'reactivar una cancelada que choca -> no se deja')
  const borde = await directa(dia('17:00'), dia('17:30'))
  const borde2 = await directa(dia('17:30'), dia('18:00'), 'AGENDADA', '')
  ok(borde.folio === 'C-0011' && borde2.folio === 'C-0012', `insert directo tocando el borde sí entra; folio vacío también se asigna (${borde.folio}, ${borde2.folio})`)
  await esperaError(`insert into citas (negocio_id, folio, servicio_id, inicio, fin, nombre_dueno, mascota, especie, telefono, origen)
     values ($1, 'C-0001', $2, $3, $4, 'D', 'M', 'gato', '5500000000', 'panel')`, [A, consultaA, dia('19:00'), dia('19:30')],
    /citas_folio_unico/, 'folio repetido en el mismo negocio -> unique')
  await esperaError(`insert into citas (negocio_id, servicio_id, inicio, fin, nombre_dueno, mascota, especie, telefono, origen)
     values ($1, $2, $3, $3, 'D', 'M', 'gato', '5500000000', 'panel')`, [A, consultaA, dia('19:00')],
    /citas_fin_despues_de_inicio/, 'fin debe ser después de inicio')
  await esperaError(`update citas set estado = 'PERDIDA' where id = $1`, [borde.id], /check/, 'estado fuera de la lista')

  // Folio con más de 4 dígitos
  await db.query(`insert into citas (negocio_id, folio, servicio_id, inicio, fin, nombre_dueno, mascota, especie, telefono, origen)
     values ($1, 'C-9999', $2, $3, $4, 'D', 'M', 'gato', '5500000000', 'panel')`, [B, await idServ(B, 'solo_b'), dia('08:00'), dia('08:15')])
  const b3 = await agendar(B, 'consulta', dia('12:00'))
  ok(b3.folio === 'C-10000', `después de C-9999 sigue C-10000 (dio ${b3.folio})`)
})

// ---------------------------------------------------------------------------
seccion('Triggers (3.2)')
// ---------------------------------------------------------------------------
{
  const conv = await uno(`insert into conversaciones (negocio_id, canal, contacto) values ($1, 'whatsapp', '5215599999999') returning *`, [A])
  ok(conv.estado === 'BOT' && conv.ultimo_mensaje_en instanceof Date && conv.ultimo_mensaje_cliente_en === null && conv.resumen === '' &&
    conv.nombre_contacto === '' && conv.telefono === '' && conv.tomada_por === null, 'conversación nueva con valores por defecto')
  const t1 = '2026-12-01T10:00:00.000Z'
  const t2 = '2026-12-01T10:05:00.000Z'
  const t3 = '2026-12-01T10:07:00.000Z'
  const leerConv = () => uno(`select ultimo_mensaje_en u, ultimo_mensaje_cliente_en uc from conversaciones where id = $1`, [conv.id])
  await db.query(`insert into mensajes (negocio_id, conversacion_id, rol, texto, created_at) values ($1, $2, 'cliente', 'hola', $3)`, [A, conv.id, t1])
  let r = await leerConv()
  ok(r.u.toISOString() === t1 && r.uc?.toISOString() === t1, 'mensaje de cliente actualiza ultimo_mensaje_en y ultimo_mensaje_cliente_en')
  await db.query(`insert into mensajes (negocio_id, conversacion_id, rol, texto, created_at) values ($1, $2, 'asistente', 'buen día', $3)`, [A, conv.id, t2])
  r = await leerConv()
  ok(r.u.toISOString() === t2 && r.uc.toISOString() === t1, 'mensaje de asistente solo actualiza ultimo_mensaje_en')
  await db.query(`insert into mensajes (negocio_id, conversacion_id, rol, texto, created_at) values ($1, $2, 'humano', 'le atiendo yo', $3)`, [A, conv.id, t3])
  r = await leerConv()
  ok(r.u.toISOString() === t3 && r.uc.toISOString() === t1, 'mensaje humano solo actualiza ultimo_mensaje_en')
  const m = await uno(`insert into mensajes (negocio_id, conversacion_id, rol, texto, tipo) values ($1, $2, 'cliente', '[audio]', 'audio') returning *`, [A, conv.id])
  r = await leerConv()
  ok(m.tipo === 'audio' && r.u.getTime() === m.created_at.getTime() && r.uc.getTime() === m.created_at.getTime(), 'con created_at por defecto usa la hora del mensaje')
  await esperaError(`insert into mensajes (negocio_id, conversacion_id, rol, texto) values ($1, $2, 'bot', 'x')`, [A, conv.id], /check/, 'rol de mensaje fuera de la lista')
  await esperaError(`insert into mensajes (negocio_id, conversacion_id, rol, texto, tipo) values ($1, $2, 'cliente', 'x', 'video')`, [A, conv.id], /check/, 'tipo de mensaje fuera de la lista')

  const antes = (await uno(`select updated_at from conversaciones where id = $1`, [conv.id])).updated_at
  await pausa(15)
  await db.query(`update conversaciones set estado = 'HUMANO' where id = $1`, [conv.id])
  const despues = (await uno(`select updated_at from conversaciones where id = $1`, [conv.id])).updated_at
  ok(despues > antes, 'updated_at cambia al actualizar una conversación')
  await db.query(`update conversaciones set updated_at = '2000-01-01' where id = $1`, [conv.id])
  ok((await uno(`select updated_at from conversaciones where id = $1`, [conv.id])).updated_at.getFullYear() > 2020, 'updated_at no se puede falsear (siempre now())')

  const cita = datos.A.c1
  const antesC = (await uno(`select updated_at from citas where id = $1`, [cita.id])).updated_at
  await pausa(15)
  await db.query(`update citas set motivo = 'revisión' where id = $1`, [cita.id])
  const despuesC = (await uno(`select updated_at from citas where id = $1`, [cita.id])).updated_at
  ok(despuesC > antesC, 'updated_at cambia al actualizar una cita')

  // Borrar una conversación: sus mensajes se van, las citas/urgencias/pendientes se quedan sin conversación
  const tmp = await uno(`insert into conversaciones (negocio_id, canal, contacto) values ($1, 'prueba', 'prueba-0000abcd') returning id`, [A])
  await db.query(`insert into mensajes (negocio_id, conversacion_id, rol, texto) values ($1, $2, 'cliente', 'x')`, [A, tmp.id])
  const u = await uno(`insert into urgencias (negocio_id, conversacion_id, canal, descripcion) values ($1, $2, 'prueba', 'x') returning id`, [A, tmp.id])
  await db.query(`delete from conversaciones where id = $1`, [tmp.id])
  ok((await uno(`select count(*)::int n from mensajes where conversacion_id = $1`, [tmp.id])).n === 0 &&
    (await uno(`select conversacion_id from urgencias where id = $1`, [u.id])).conversacion_id === null,
  'borrar conversación: mensajes en cascada, urgencia queda con conversacion_id null')
  await db.query(`delete from urgencias where id = $1`, [u.id])
}

// ---------------------------------------------------------------------------
seccion('Índice único de conversaciones de WhatsApp')
// ---------------------------------------------------------------------------
await esperaError(`insert into conversaciones (negocio_id, canal, contacto) values ($1, 'whatsapp', '5215512345678')`, [A],
  /conversaciones_whatsapp_unica/, 'dos conversaciones whatsapp con el mismo contacto en el mismo negocio')
try {
  await db.query(`insert into conversaciones (negocio_id, canal, contacto) values ($1, 'llamada', 'llamada-0000beef'), ($1, 'llamada', 'llamada-0000beef')`, [A])
  await db.query(`insert into conversaciones (negocio_id, canal, contacto) values ($1, 'prueba', '5215512345678')`, [A])
  ok(true, 'dos llamadas con el mismo contacto sí; y una prueba con el contacto de un WhatsApp también')
} catch (e) { ok(false, `llamadas repetidas: ${e.message}`) }
ok((await uno(`select count(*)::int n from conversaciones where contacto = '5215512345678' and canal = 'whatsapp'`)).n === 2,
  'el mismo número de WhatsApp sí puede estar en dos negocios distintos')
await esperaError(`insert into conversaciones (negocio_id, canal, contacto) values ($1, 'sms', 'x')`, [A], /check/, 'canal fuera de la lista')
await esperaError(`insert into conversaciones (negocio_id, canal, contacto, estado) values ($1, 'prueba', 'x', 'PAUSA')`, [A], /check/, 'estado de conversación fuera de la lista')

// ---------------------------------------------------------------------------
seccion('Tiempo real (3.5)')
// ---------------------------------------------------------------------------
const pub = (await q(`select tablename from pg_publication_tables where pubname = 'supabase_realtime' and schemaname = 'public' order by 1`)).map(r => r.tablename)
ok(JSON.stringify(pub) === JSON.stringify(['citas', 'conversaciones', 'mensajes', 'pendientes', 'urgencias']), `supabase_realtime tiene exactamente las 5 tablas: ${pub}`)

// ---------------------------------------------------------------------------
seccion('Permisos: configuración (3.3 y 3.4)')
// ---------------------------------------------------------------------------
const rls = await q(`select relname, relrowsecurity from pg_class where relnamespace = 'public'::regnamespace and relkind = 'r'`)
ok(TABLAS.every(t => rls.find(r => r.relname === t)?.relrowsecurity), 'RLS activado en las 12 tablas')

const PANEL = {
  negocios: { SELECT: '*', UPDATE: ['nombre', 'nombre_asistente', 'direccion', 'referencias', 'telefono', 'telefono_guardia',
    'zona_horaria', 'urgencias_24h', 'horario_citas', 'politicas', 'bot_activo'] },
  perfiles_usuarios: { SELECT: '*' },
  servicios: { SELECT: '*', INSERT: '*', UPDATE: '*' },
  preguntas_frecuentes: { SELECT: '*', INSERT: '*', UPDATE: '*', DELETE: true },
  conversaciones: { SELECT: '*' },
  mensajes: { SELECT: '*' },
  citas: { SELECT: '*', UPDATE: ['estado', 'motivo'] },
  urgencias: { SELECT: '*', UPDATE: ['estado', 'atendida_por', 'atendida_en'] },
  pendientes: { SELECT: '*', UPDATE: ['estado', 'resuelto_en'] },
  whatsapp_cuentas: {}, whatsapp_mensajes_procesados: {}, uso_ia: {},
}
const permisos = async (rol, tabla) => {
  const cols = await q(`select a.attname col,
      has_column_privilege($1::name, a.attrelid, a.attname, 'SELECT') "SELECT",
      has_column_privilege($1::name, a.attrelid, a.attname, 'INSERT') "INSERT",
      has_column_privilege($1::name, a.attrelid, a.attname, 'UPDATE') "UPDATE"
    from pg_attribute a where a.attrelid = ('public.' || $2)::regclass and a.attnum > 0 and not a.attisdropped`, [rol, tabla])
  const t = await uno(`select
      has_table_privilege($1::name, ('public.' || $2)::regclass, 'DELETE') "DELETE",
      has_table_privilege($1::name, ('public.' || $2)::regclass, 'TRUNCATE') "TRUNCATE",
      has_table_privilege($1::name, ('public.' || $2)::regclass, 'REFERENCES') "REFERENCES",
      has_table_privilege($1::name, ('public.' || $2)::regclass, 'TRIGGER') "TRIGGER"`, [rol, tabla])
  return { cols, t }
}
for (const tabla of TABLAS) {
  const { cols, t } = await permisos('authenticated', tabla)
  const spec = PANEL[tabla]
  const malos = []
  for (const c of cols) {
    for (const p of ['SELECT', 'INSERT', 'UPDATE']) {
      const esperado = spec[p] === '*' || (Array.isArray(spec[p]) && spec[p].includes(c.col))
      if (c[p] !== esperado) malos.push(`${p}(${c.col})=${c[p]}`)
    }
  }
  if (t.DELETE !== !!spec.DELETE) malos.push(`DELETE=${t.DELETE}`)
  for (const p of ['TRUNCATE', 'REFERENCES', 'TRIGGER']) if (t[p]) malos.push(`${p}=true`)
  ok(!malos.length, `authenticated en ${tabla}: ${malos.length ? malos.join(' ') : 'permisos exactos del contrato'}`)
}
const malosAnon = []
const malosSR = []
for (const tabla of TABLAS) {
  const a = await permisos('anon', tabla)
  for (const c of a.cols) for (const p of ['SELECT', 'INSERT', 'UPDATE']) if (c[p]) malosAnon.push(`${tabla}.${c.col}:${p}`)
  for (const [p, v] of Object.entries(a.t)) if (v) malosAnon.push(`${tabla}:${p}`)
  const s = await permisos('service_role', tabla)
  for (const c of s.cols) for (const p of ['SELECT', 'INSERT', 'UPDATE']) if (!c[p]) malosSR.push(`${tabla}.${c.col}:${p}`)
  if (!s.t.DELETE) malosSR.push(`${tabla}:DELETE`)
}
ok(!malosAnon.length, `anon sin ningún permiso en las 12 tablas ${malosAnon.join(' ')}`)
ok(!malosSR.length, `service_role puede todo en las 12 tablas ${malosSR.join(' ')}`)
const seq = (await uno(`select pg_get_serial_sequence('public.uso_ia', 'id') s`)).s
ok(!(await uno(`select has_sequence_privilege('anon', $1, 'USAGE') or has_sequence_privilege('authenticated', $1, 'USAGE') p`, [seq])).p,
  'la secuencia de uso_ia no es para anon ni authenticated')

const FIRMA = 'public.agendar_cita(uuid, text, timestamptz, text, text, text, text, text, text, uuid)'
const fp = await uno(`select
  has_function_privilege('anon', $1, 'EXECUTE') a, has_function_privilege('authenticated', $1, 'EXECUTE') au,
  has_function_privilege('service_role', $1, 'EXECUTE') sr,
  has_function_privilege('anon', 'public.auth_negocio_id()', 'EXECUTE') na,
  has_function_privilege('authenticated', 'public.auth_negocio_id()', 'EXECUTE') nau,
  has_function_privilege('service_role', 'public.auth_negocio_id()', 'EXECUTE') nsr`, [FIRMA])
ok(!fp.a && !fp.au && fp.sr, 'agendar_cita: solo service_role la puede ejecutar')
ok(!fp.na && fp.nau && fp.nsr, 'auth_negocio_id: authenticated y service_role sí, anon no')
const trig = await q(`select p.proname,
    has_function_privilege('anon', p.oid, 'EXECUTE') a, has_function_privilege('authenticated', p.oid, 'EXECUTE') au
  from pg_proc p where p.pronamespace = 'public'::regnamespace
   and p.proname in ('poner_updated_at', 'mensajes_actualizar_conversacion', 'citas_asignar_folio')`)
ok(trig.length === 3 && trig.every(f => !f.a && !f.au), 'funciones de trigger no ejecutables por anon ni authenticated')
const defs = await q(`select proname, prosecdef, proconfig from pg_proc where pronamespace = 'public'::regnamespace`)
const def = n => defs.find(d => d.proname === n)
ok(['auth_negocio_id', 'agendar_cita', 'mensajes_actualizar_conversacion', 'citas_asignar_folio'].every(n => def(n)?.prosecdef),
  'auth_negocio_id, agendar_cita y los triggers que tocan otras filas son security definer')
ok(defs.every(d => (d.proconfig ?? []).some(c => c.startsWith('search_path='))), `todas las funciones de public tienen search_path fijo (${defs.map(d => d.proname)})`)

// Lo que se cree después en public tampoco queda abierto para anon
await db.exec(`create table public.tabla_nueva_prueba (x int)`)
ok(!(await uno(`select has_table_privilege('anon', 'public.tabla_nueva_prueba', 'SELECT') p`)).p, 'una tabla nueva en public ya no se le abre a anon')
await db.exec(`drop table public.tabla_nueva_prueba`)

// ---------------------------------------------------------------------------
seccion('anon no ve ni toca nada')
// ---------------------------------------------------------------------------
await como('anon', uA, async () => {
  for (const t of TABLAS) await esperaError(`select * from ${t} limit 1`, [], /permission denied/, `anon: leer ${t}`)
  await esperaError(`insert into negocios (nombre) values ('X')`, [], /permission denied/, 'anon: crear negocio')
  await esperaError(`update citas set estado = 'CANCELADA'`, [], /permission denied/, 'anon: cambiar citas')
  await esperaError(`select agendar_cita($1, 'consulta', $2, 'X', '5500000000', 'Y', 'gato', '', 'whatsapp', null)`, [A, dia('18:00')], /permission denied/, 'anon: agendar_cita')
  await esperaError(`select auth_negocio_id()`, [], /permission denied/, 'anon: auth_negocio_id')
})

// ---------------------------------------------------------------------------
seccion('Aislamiento entre negocios (authenticated)')
// ---------------------------------------------------------------------------
const PANEL_LEE = TABLAS.filter(t => !SOLO_BACKEND.includes(t))
const cuenta = {}
for (const [N, n] of [[A, 'A'], [B, 'B']]) {
  cuenta[n] = {}
  for (const t of CON_NEGOCIO) cuenta[n][t] = (await uno(`select count(*)::int c from ${t} where negocio_id = $1`, [N])).c
}
for (const [uid, N, n, otro] of [[uA, A, 'A', B], [uB, B, 'B', A]]) {
  await como('authenticated', uid, async () => {
    ok((await uno(`select auth_negocio_id() id`)).id === N, `usuario de ${n}: auth_negocio_id() = su negocio`)
    const negs = await q(`select id from negocios`)
    ok(negs.length === 1 && negs[0].id === N, `usuario de ${n}: solo ve su negocio`)
    const malos = []
    for (const t of PANEL_LEE.filter(t => t !== 'negocios' && t !== 'perfiles_usuarios')) {
      const total = (await uno(`select count(*)::int c from ${t}`)).c
      const ajenas = (await uno(`select count(*)::int c from ${t} where negocio_id = $1`, [otro])).c
      if (total !== cuenta[n][t] || ajenas !== 0 || total === 0) malos.push(`${t}: ve ${total}, esperaba ${cuenta[n][t]}, ajenas ${ajenas}`)
    }
    ok(!malos.length, `usuario de ${n}: en ${PANEL_LEE.length - 2} tablas ve todas sus filas y ninguna del otro ${malos.join('; ')}`)
    for (const t of SOLO_BACKEND) await esperaError(`select * from ${t} limit 1`, [], /permission denied/, `usuario de ${n}: no lee ${t}`)
  })
}
await como('authenticated', uA, async () => {
  const p = await q(`select user_id, rol from perfiles_usuarios`)
  ok(p.length === 1 && p[0].user_id === uA, `perfiles_usuarios: solo su propia fila aunque su negocio tiene 2 usuarios (ve ${p.length})`)

  // Intentar cambiar filas del otro negocio: no afecta nada
  const cambios = [
    [`update negocios set bot_activo = false, nombre = 'Hackeado' where id = $1`, 'negocios'],
    [`update servicios set precio = 1 where negocio_id = $1`, 'servicios'],
    [`update preguntas_frecuentes set activa = false where negocio_id = $1`, 'preguntas_frecuentes'],
    [`update citas set estado = 'CANCELADA', motivo = 'x' where negocio_id = $1`, 'citas'],
    [`update urgencias set estado = 'ATENDIDA' where negocio_id = $1`, 'urgencias'],
    [`update pendientes set estado = 'RESUELTO' where negocio_id = $1`, 'pendientes'],
    [`delete from preguntas_frecuentes where negocio_id = $1`, 'preguntas_frecuentes (borrar)'],
  ]
  for (const [sql, t] of cambios) ok((await filas(sql, [B])) === 0, `usuario de A no cambia filas de B en ${t}`)
  await esperaError(`insert into servicios (negocio_id, clave, nombre, precio, minutos) values ($1, 'x', 'X', 1, 10)`, [B], /row-level security/, 'usuario de A no inserta servicios en B')
  await esperaError(`insert into preguntas_frecuentes (negocio_id, pregunta, respuesta) values ($1, 'x', 'y')`, [B], /row-level security/, 'usuario de A no inserta preguntas en B')
  await esperaError(`update servicios set negocio_id = $1 where negocio_id = $2 and clave = 'consulta'`, [B, A], /row-level security/, 'usuario de A no pasa su servicio a B')
  await esperaError(`update preguntas_frecuentes set negocio_id = $1 where negocio_id = $2`, [B, A], /row-level security/, 'usuario de A no pasa sus preguntas a B')
})
const bIntacto = await uno(`select
  (select bot_activo and nombre = 'Clínica B' from negocios where id = $1) n,
  (select bool_and(precio > 1) from servicios where negocio_id = $1) s,
  (select bool_and(activa) and count(*) = $2 from preguntas_frecuentes where negocio_id = $1) p,
  (select count(*) filter (where estado = 'CANCELADA') = 0 from citas where negocio_id = $1) c,
  (select bool_and(estado = 'NUEVA') from urgencias where negocio_id = $1) u,
  (select bool_and(estado = 'NUEVO') from pendientes where negocio_id = $1) pe`, [B, cuenta.B.preguntas_frecuentes])
ok(Object.values(bIntacto).every(v => v === true), `revisado como administrador: los datos de B siguen intactos ${JSON.stringify(bIntacto)}`)

for (const [uid, nombre] of [[uSinPerfil, 'usuario sin perfil'], [null, 'sesión sin usuario']]) {
  await como('authenticated', uid, async () => {
    const vistos = []
    for (const t of PANEL_LEE) { const c = (await uno(`select count(*)::int c from ${t}`)).c; if (c) vistos.push(`${t}=${c}`) }
    ok(!vistos.length, `${nombre}: no ve nada ${vistos.join(' ')}`)
  })
}

// ---------------------------------------------------------------------------
seccion('Permisos por columna del panel (3.4)')
// ---------------------------------------------------------------------------
await como('authenticated', uA, async () => {
  const idCita = datos.A.c1.id
  ok((await filas(`update citas set estado = 'NO_ASISTIO' where id = $1`, [idCita])) === 1, 'citas: puede cambiar estado')
  ok((await filas(`update citas set estado = 'AGENDADA', motivo = 'llega tarde' where id = $1`, [idCita])) === 1, 'citas: puede cambiar motivo (y regresar a AGENDADA si no choca)')
  for (const col of [`inicio = now()`, `fin = now()`, `folio = 'C-9999'`, `telefono = '1'`, `recordatorio_enviado_en = now()`, `negocio_id = negocio_id`])
    await esperaError(`update citas set ${col} where id = $1`, [idCita], /permission denied/, `citas: no puede cambiar ${col.split(' ')[0]}`)
  await esperaError(`insert into citas (negocio_id, servicio_id, inicio, fin, nombre_dueno, mascota, especie, telefono, origen)
    select negocio_id, servicio_id, inicio, fin, 'x', 'x', 'x', 'x', 'panel' from citas limit 1`, [], /permission denied/, 'citas: no puede insertar directo')
  await esperaError(`delete from citas where id = $1`, [idCita], /permission denied/, 'citas: no puede borrar')
  await esperaError(`select agendar_cita($1, 'consulta', $2, 'X', '5500000000', 'Y', 'gato', '', 'panel', null)`, [A, dia('18:00')], /permission denied/, 'no puede ejecutar agendar_cita')

  ok((await filas(`update negocios set bot_activo = false, nombre = 'Huellitas', horario_citas = '{"lunes": ["10:00","18:00"]}' where id = $1`, [A])) === 1, 'negocios: puede cambiar bot_activo, nombre y horario')
  for (const col of [`es_demo = false`, `id = gen_random_uuid()`, `giro = 'dentista'`, `created_at = now()`])
    await esperaError(`update negocios set ${col} where id = $1`, [A], /permission denied/, `negocios: no puede cambiar ${col.split(' ')[0]}`)
  await esperaError(`insert into negocios (nombre) values ('Otro')`, [], /permission denied/, 'negocios: no puede crear')
  await esperaError(`delete from negocios where id = $1`, [A], /permission denied/, 'negocios: no puede borrar')

  const s = await uno(`insert into servicios (negocio_id, clave, nombre, precio, minutos) values ($1, 'rayos_x', 'Rayos X', 700, 30) returning id`, [A])
  ok(!!s?.id, 'servicios: puede insertar en su negocio')
  ok((await filas(`update servicios set precio = 750, activo = false where id = $1`, [s.id])) === 1, 'servicios: puede cambiar y desactivar')
  await esperaError(`delete from servicios where id = $1`, [s.id], /permission denied/, 'servicios: no puede borrar')

  const pf = await uno(`insert into preguntas_frecuentes (negocio_id, pregunta, respuesta) values ($1, '¿Venden croquetas?', 'No') returning id`, [A])
  ok((await filas(`update preguntas_frecuentes set respuesta = 'Sí' where id = $1`, [pf.id])) === 1, 'preguntas_frecuentes: puede insertar y cambiar')
  ok((await filas(`delete from preguntas_frecuentes where id = $1`, [pf.id])) === 1, 'preguntas_frecuentes: sí puede borrar')

  const urg = (await uno(`select id from urgencias limit 1`)).id
  ok((await filas(`update urgencias set estado = 'ATENDIDA', atendida_por = $2, atendida_en = now() where id = $1`, [urg, uA])) === 1, 'urgencias: puede marcar ATENDIDA')
  await esperaError(`update urgencias set descripcion = 'x' where id = $1`, [urg], /permission denied/, 'urgencias: no puede cambiar descripcion')
  const pen = (await uno(`select id from pendientes limit 1`)).id
  ok((await filas(`update pendientes set estado = 'RESUELTO', resuelto_en = now() where id = $1`, [pen])) === 1, 'pendientes: puede marcar RESUELTO')
  await esperaError(`update pendientes set motivo = 'x' where id = $1`, [pen], /permission denied/, 'pendientes: no puede cambiar motivo')

  const conv = datos.A.conv.id
  await esperaError(`insert into conversaciones (negocio_id, canal, contacto) values ($1, 'prueba', 'prueba-1234abcd')`, [A], /permission denied/, 'conversaciones: no puede insertar')
  await esperaError(`update conversaciones set estado = 'HUMANO' where id = $1`, [conv], /permission denied/, 'conversaciones: no puede cambiar (va por el backend)')
  await esperaError(`delete from conversaciones where id = $1`, [conv], /permission denied/, 'conversaciones: no puede borrar')
  await esperaError(`insert into mensajes (negocio_id, conversacion_id, rol, texto) values ($1, $2, 'humano', 'hola')`, [A, conv], /permission denied/, 'mensajes: no puede insertar')
  await esperaError(`update mensajes set texto = 'x' where negocio_id = $1`, [A], /permission denied/, 'mensajes: no puede cambiar')
  await esperaError(`update perfiles_usuarios set rol = 'ADMIN', negocio_id = $1 where user_id = $2`, [B, uA], /permission denied/, 'perfiles_usuarios: no puede cambiarse de negocio ni de rol')
  await esperaError(`insert into perfiles_usuarios (user_id, negocio_id, rol) values (gen_random_uuid(), $1, 'ADMIN')`, [A], /permission denied/, 'perfiles_usuarios: no puede crear usuarios')
  await esperaError(`insert into urgencias (negocio_id, canal, descripcion) values ($1, 'prueba', 'x')`, [A], /permission denied/, 'urgencias: no puede insertar')
  await esperaError(`insert into pendientes (negocio_id, canal, motivo) values ($1, 'prueba', 'x')`, [A], /permission denied/, 'pendientes: no puede insertar')
  await esperaError(`truncate preguntas_frecuentes`, [], /permission denied/, 'no puede vaciar tablas con TRUNCATE (saltaría RLS)')
})
const negAhora = await uno(`select bot_activo, nombre, es_demo from negocios where id = $1`, [A])
ok(negAhora.bot_activo === false && negAhora.nombre === 'Huellitas' && negAhora.es_demo === true, 'los cambios permitidos sí se guardaron y es_demo no cambió')

// ---------------------------------------------------------------------------
seccion('service_role (el backend)')
// ---------------------------------------------------------------------------
await como('service_role', null, async () => {
  ok((await uno(`select count(*)::int n from negocios`)).n === 2, 've todos los negocios (salta RLS)')
  ok((await uno(`select count(*)::int n from whatsapp_cuentas`)).n === 2 && (await uno(`select count(*)::int n from uso_ia`)).n === 2,
    'lee las tablas solo-backend')
  const u = await uno(`insert into uso_ia (proveedor, modelo, tokens_entrada, costo_usd) values ('claude', 'claude-haiku-5-5', 100, 0.000125) returning *`)
  ok(u.id != null && u.negocio_id === null, `uso_ia: id bigint identity y negocio_id null permitido (id ${u.id})`)
  await esperaError(`insert into whatsapp_cuentas (negocio_id, phone_number_id) values ($1, 'pnid-A')`, [B], /unique|duplicate/, 'phone_number_id único')
  await esperaError(`insert into whatsapp_mensajes_procesados (wa_message_id, negocio_id) values ('wamid-A', $1)`, [A], /duplicate|unique/, 'un wa_message_id solo se procesa una vez')
})

// ---------------------------------------------------------------------------
// Semilla de nuevo al final: regresa el demo a sus datos y no duplica
// ---------------------------------------------------------------------------
seccion('Semilla otra vez con datos ya creados')
await db.exec(leer('semilla_demo.sql'))
const negOtra = await uno(`select bot_activo, nombre from negocios where id = $1`, [A])
const nServ = (await uno(`select count(*)::int n from servicios where negocio_id = $1`, [A])).n
const nPf = (await uno(`select count(*)::int n from preguntas_frecuentes where negocio_id = $1`, [A])).n
ok(negOtra.bot_activo === true && negOtra.nombre === demo.nombre, 'regresa el negocio demo a sus datos')
ok(nServ === demo.servicios.length + 2 && nPf === 8 + 1, `no duplica; respeta lo agregado (servicios ${nServ}, preguntas ${nPf})`)

console.log(`\n${oks} OK, ${fallos} FALLA`)
console.log(fallos === 0 ? 'TODO OK' : `${fallos} FALLAS`)
process.exit(fallos ? 1 : 0)
