# NOTAS de la base de datos (subagente A)

Sigue la sección 3 de `CONTRATOS.md`. Todo se probó con PGlite (Postgres 17.5 en memoria): sin llaves y sin
conectarse a Supabase.

## Qué hay en esta carpeta

| Archivo | Qué lleva |
| --- | --- |
| `migraciones/01_esquema.sql` | Extensión `btree_gist`, las 12 tablas, índices, restricción "las citas no se enciman" y triggers |
| `migraciones/02_seguridad.sql` | `auth_negocio_id()`, RLS, permisos por tabla y por columna, nada para `anon` |
| `migraciones/03_funciones.sql` | `agendar_cita(...)`, solo para `service_role` |
| `migraciones/04_tiempo_real.sql` | Agrega `mensajes`, `conversaciones`, `citas`, `urgencias` y `pendientes` a `supabase_realtime` |
| `semilla_demo.sql` | Hospital Veterinario Huellitas (id `00000000-0000-4000-8000-000000000001`), 6 servicios, horario, 4 políticas y 8 preguntas frecuentes |
| `pruebas/probar_migraciones.mjs` | Las pruebas (PGlite) |

## Cómo correr las pruebas

Hace falta Node 20.11 o más nuevo (se probó con Node 26.13.1 y npm 11.20.0). Solo `npm install` usa internet.

```
cd supabase/pruebas
npm install
npm test
```

Al final imprime `N OK, M FALLA` y `TODO OK` si todo pasó (sale con código 1 si algo falla).
`btree_gist` ya viene dentro de `@electric-sql/pglite` 0.3.14, así que `package.json` no cambió.

Cómo simula Supabase la prueba:
- crea los roles `anon`, `authenticated` y `service_role` (este último salta RLS);
- crea el esquema `auth` con `auth.uid()`, que lee `request.jwt.claim.sub`, y el esquema `extensions`;
- deja los permisos por defecto como Supabase: cada tabla, secuencia y función nueva de `public` se le da completa
  a `anon`, `authenticated` y `service_role`;
- además, antes de 02 en cada vuelta hace `grant all` a mano sobre todo (peor caso), para comprobar que 02 y 03
  lo quitan bien;
- crea la publicación `supabase_realtime`.

## Cómo pegar las migraciones en Supabase (para la Fase 2)

1. Entra a supabase.com, abre tu proyecto y en el menú de la izquierda da clic en **SQL Editor**.
2. Da clic en **New query** (consulta nueva).
3. Abre `supabase\migraciones\01_esquema.sql` con el Bloc de notas, selecciona todo (Ctrl+A), cópialo (Ctrl+C) y
   pégalo en el editor (Ctrl+V).
4. Da clic en **Run** (o Ctrl+Enter). Abajo debe decir algo como *Success. No rows returned*.
5. Borra el texto del editor y repite los pasos 3 y 4 con `02_seguridad.sql`, luego `03_funciones.sql` y luego
   `04_tiempo_real.sql`. **El orden importa.**
   - Con `02_seguridad.sql` Supabase puede avisar que la consulta tiene "operaciones destructivas". Es porque
     borra y vuelve a crear las **reglas de acceso** (políticas); no borra datos. Confirma con *Run this query*.
6. Al final pega y corre `supabase\semilla_demo.sql`.
7. Para comprobar: en el menú de la izquierda entra a **Table Editor**, abre la tabla `negocios` y debe aparecer
   "Hospital Veterinario Huellitas". En `servicios` deben salir 6 y en `preguntas_frecuentes`, 8.
8. Si algo sale en rojo, copia el mensaje completo y pásaselo a Claude. Correr de nuevo cualquiera de los archivos
   no rompe nada.

**Ojo con la semilla:** correrla otra vez regresa el negocio demo, sus 6 servicios y sus 8 preguntas a como están en el
archivo (si ya los cambiaste en el panel, se pierden esos cambios). Lo que agregaste en el panel (servicios o preguntas
nuevas) se queda.

**Crear el usuario del panel (Fase 2):** en **Authentication → Users → Add user** crea el usuario, copia su **UID** y
corre en el SQL Editor:

```sql
insert into public.perfiles_usuarios (user_id, negocio_id, nombre, rol)
values ('PEGA-AQUI-EL-UID', '00000000-0000-4000-8000-000000000001', 'Jesús', 'ADMIN');
```

## Qué probé (resultado real)

`npm test` en `supabase/pruebas`, 29/11/2026: **191 OK, 0 FALLA** (`TODO OK`).

| Parte | Qué se revisa |
| --- | --- |
| Migraciones | 01, 02, 03, 04 y semilla dos veces seguidas sin error (con `grant all` a mano antes de 02 en cada vuelta) |
| Esquema | Las 12 tablas tienen exactamente las columnas, tipos y nulos del contrato; llaves foráneas (`negocio_id`, cascada de mensajes, `set null` de conversación); valores por defecto de `negocios` y `conversaciones`; checks de listas |
| Semilla | Datos iguales a `pruebas/negocio_demo.json` (nombre, asistente, dirección, referencias, horario con llaves sin acento, servicios con clave/precio/minutos, políticas); teléfonos de 10 dígitos; 8 preguntas; no se duplica al correrla 3 veces; no crea `whatsapp_cuentas` ni usuarios |
| `agendar_cita` | Folios consecutivos por negocio (A y B empiezan en C-0001); devuelve la fila completa; `fin` correcto (30, 20 y 60 min); `HORARIO_OCUPADO` al encimarse (por el inicio, por el fin, misma hora y envolviendo); borde permitido en ambos sentidos; CANCELADA, ATENDIDA y NO_ASISTIO no bloquean; servicio inactivo, inexistente, de otro negocio o null → `SERVICIO_NO_EXISTE`; negocio inexistente o null → `NEGOCIO_NO_EXISTE`; intentos fallidos y rollback no gastan folio; toma el candado por negocio y lo suelta al terminar la transacción |
| Regla de la base | Insert directo como `service_role` encimado → error `citas_sin_encimarse`; CANCELADA encimada sí entra; reactivar una cancelada que choca no se deja; folio vacío o null lo pone el trigger; folio repetido → error; después de C-9999 sigue C-10000 |
| Triggers | Mensaje de `cliente` actualiza `ultimo_mensaje_en` y `ultimo_mensaje_cliente_en`; `asistente` y `humano` solo `ultimo_mensaje_en`; `updated_at` cambia en conversaciones y citas (y no se puede falsear) |
| Índice único | Dos WhatsApp con el mismo contacto en el mismo negocio fallan; en negocios distintos sí; dos `llamada` iguales sí |
| Tiempo real | `supabase_realtime` tiene exactamente las 5 tablas |
| Permisos | RLS activado en las 12; matriz completa por columna (SELECT/INSERT/UPDATE) y por tabla (DELETE/TRUNCATE/REFERENCES/TRIGGER) de `authenticated` igual a la tabla 3.4; `anon` sin ningún permiso; `service_role` todo; `agendar_cita` solo `service_role`; funciones `security definer` con `search_path` fijo; una tabla nueva en `public` ya no se le abre a `anon` |
| Con roles | `anon` no lee ninguna de las 12 tablas ni ejecuta funciones. Usuario de A y de B: cada uno ve todas sus filas y ninguna del otro en 7 tablas; no lee las 3 tablas solo-backend; no cambia ni borra filas del otro (se revisó después como administrador); no inserta ni mueve filas al otro negocio. Usuario sin perfil o sin sesión no ve nada |
| Columnas del panel | Sí: `citas.estado/motivo`, `negocios.bot_activo/nombre/horario_citas`, insertar y cambiar `servicios`, borrar `preguntas_frecuentes`, marcar urgencias y pendientes. No: `citas.inicio/fin/folio/telefono/...`, `negocios.es_demo/id/giro`, borrar `servicios`/`citas`/`negocios`, insertar en `conversaciones`/`mensajes`/`citas`/`urgencias`/`pendientes`/`perfiles_usuarios`, cambiar su propio rol o negocio, `TRUNCATE`, ejecutar `agendar_cita` |

## Detalles que B y C deben saber

- **Errores de `agendar_cita`:** el mensaje es exactamente `NEGOCIO_NO_EXISTE`, `SERVICIO_NO_EXISTE` o
  `HORARIO_OCUPADO` (el detalle va aparte, en `details`, p. ej. "Choca con la cita C-0003"). Por la API de Supabase
  llegan como HTTP 400 con `code: "P0001"` y `message: "HORARIO_OCUPADO"`. Basta con revisar que el mensaje empiece
  con el código.
- **`agendar_cita` devuelve la fila completa** de `citas` (por la API, un objeto JSON). `p_motivo` null se guarda
  como `''`.
- **Panel reactivando una cita:** si cambia una cita CANCELADA a AGENDADA y ese horario ya lo tomó otra, la base lo
  rechaza (restricción `citas_sin_encimarse`, código `23P01`, HTTP 409). Mostrar "Ese horario ya está ocupado".
- **Permisos por columna:** el panel solo debe mandar en `.update({...})` las columnas permitidas; si manda otra
  (aunque no cambie), falla todo el update con "permission denied". En `negocios` y `citas` no usar `.upsert()`.
  En `servicios` y `preguntas_frecuentes` sí se puede.
- **Insertar servicios o preguntas desde el panel:** hay que mandar `negocio_id` (el del perfil); no tiene valor por
  defecto.
- **Folio:** si alguien inserta una cita sin folio (o con `''`), un trigger le pone el siguiente. Aun así, B debe usar
  `agendar_cita`.

## Pendiente

- **Dos citas al mismo tiempo de verdad:** PGlite tiene una sola conexión, así que no se pudo probar con dos sesiones
  en paralelo. Lo cubren tres cosas: el candado por negocio (`pg_advisory_xact_lock`, que la prueba confirma que se
  toma y se suelta), la restricción de exclusión `citas_sin_encimarse` y el `unique (negocio_id, folio)`. En la Fase 2
  se puede confirmar en Supabase lanzando dos llamadas a la vez.
- Correr las migraciones en Supabase real y revisar el **Security Advisor** (Fase 2).
- Limpieza de `whatsapp_mensajes_procesados` viejos (hay índice por `created_at`; lo puede hacer B cada día).

## Cambios que propongo al contrato

Ya están hechos (no rompen nada de lo que dice el contrato, pero conviene escribirlos en él):

1. **`perfiles_usuarios.id uuid pk`.** El contrato no le pone llave primaria; se agregó `id` como en CocinaEnOrden.
   `user_id` sigue siendo `not null unique`.
2. **Error extra `CONVERSACION_NO_EXISTE`** en `agendar_cita`, si `p_conversacion_id` no existe o es de otro negocio.
   Evita citas ligadas a pláticas ajenas. En el uso normal de B nunca sale.
3. **Folio por trigger** (`citas_asignar_folio`) cuando la cita llega sin folio, con el mismo candado por negocio.
4. **Checks extra:** `urgencias.canal` y `pendientes.canal` en (`whatsapp`, `llamada`, `prueba`); `citas.fin > inicio`;
   `negocios.horario_citas` debe ser objeto y `negocios.politicas` lista. A `uso_ia.proveedor` **no** se le puso
   check, para que un registro de costo nunca haga fallar una respuesta.
5. **RLS activado desde 01** (además de 02), para que las tablas nazcan cerradas.
6. **`anon` tampoco recibe permisos en tablas, secuencias ni funciones nuevas** de `public`
   (`alter default privileges`).

Propuestas que **no** implementé:

7. `negocio_id default auth_negocio_id()` en `servicios` y `preguntas_frecuentes`, para que el panel no tenga que
   mandarlo.
8. Llaves foráneas compuestas `(conversacion_id, negocio_id)` en `mensajes`, `citas`, `urgencias` y `pendientes`, para
   que la base impida que una fila apunte a la conversación de otro negocio (hoy solo lo revisa `agendar_cita`).
9. Check de 10 dígitos en los teléfonos (`citas.telefono`, etc.). Hoy lo debe normalizar B.
10. Escribir en el contrato el nombre `citas_sin_encimarse` y su error (`23P01`) para que C lo maneje.
