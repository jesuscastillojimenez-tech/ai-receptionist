# CONTRATOS: lo que las 4 partes acuerdan

Este archivo es la ley de la Fase 1. Los subagentes A (`supabase/`), B (`backend/`), C (`panel/`) y D (`voz/`) trabajan
al mismo tiempo sin hablarse: **solo se entienden porque todos siguen esto al pie de la letra**. Nadie lo cambia. Si
algo no cuadra, se sigue tal cual y se propone el cambio en `<carpeta>/NOTAS.md`.

## 1. Piezas, puertos y quién habla con quién

| Pieza | Carpeta | Corre en | Habla con |
| --- | --- | --- | --- |
| Base de datos | `supabase/` | Supabase (nube, plan gratis) | — |
| Backend | `backend/` | `http://localhost:8000` (FastAPI, **un solo proceso**) | Supabase (llave secreta), Meta, Gemini/Claude |
| Panel | `panel/` | `http://localhost:3000` (Next.js) | Supabase (llave pública + login) para **leer y editar**; backend para **acciones** |
| Voz | `voz/` | `http://localhost:8001` (FastAPI) | Backend, solo por la API interna (sección 5.2) |

```
Celular ──WhatsApp──► Meta ──webhook (ngrok)──► backend ──► Supabase ◄── panel (login)
Navegador ──/llamada──► voz (Whisper/Kokoro) ──API interna──► backend        panel ──acciones──► backend
```

La voz **no** toca Supabase ni la IA directamente: todo lo que piensa la recepcionista lo hace el backend.

## 2. Formatos comunes

| Dato | Formato | Ejemplo |
| --- | --- | --- |
| IDs | UUID en texto | `"7c9e6679-7425-40de-944b-e07fc1f90ae7"` |
| Fecha y hora en la API | ISO 8601 **con zona** | `"2026-12-03T16:30:00-06:00"` |
| Fecha y hora en la base | `timestamptz` | — |
| Hora local (horarios) | `"HH:MM"` 24 h | `"09:00"` |
| Días de la semana (llaves) | sin acentos, minúsculas | `lunes martes miercoles jueves viernes sabado domingo` |
| Zona horaria | `negocios.zona_horaria` | `"America/Mexico_City"` |
| Teléfono de personas (citas, urgencias, pendientes, negocio) | 10 dígitos de México, solo números | `"5512345678"` |
| Contacto de WhatsApp (`conversaciones.contacto`) | el `wa_id` tal cual lo manda Meta | `"5215512345678"` |
| Dinero | pesos MXN, `numeric(10,2)` en la base, número en JSON | `450` |
| Folio de cita | `C-` + 4 dígitos, consecutivo **por negocio** | `"C-0007"` |
| Errores de la API | código HTTP + `{"detail": "texto en español para mostrar"}` | `{"detail": "Ese horario ya se ocupó"}` |

Las horas se muestran siempre en la zona del negocio.

**Negocio demo (semilla):** id fijo `00000000-0000-4000-8000-000000000001`, "Hospital Veterinario Huellitas", con los
datos de `supabase/pruebas/negocio_demo.json`.

## 3. Base de datos (dueño: A)

Todas las tablas viven en `public` y llevan `negocio_id uuid not null references negocios(id)`, salvo `negocios`.
`created_at timestamptz not null default now()` en todas. Los textos "no nulos" llevan `default ''` cuando se indica.

### 3.1 Tablas

**`negocios`**: cada cliente (veterinaria).

| Columna | Tipo | Notas |
| --- | --- | --- |
| `id` | uuid pk | `default gen_random_uuid()` |
| `nombre` | text not null | "Hospital Veterinario Huellitas" |
| `nombre_asistente` | text not null default 'Lucía' | Cómo se presenta la recepcionista |
| `giro` | text not null default 'veterinaria' | |
| `direccion`, `referencias` | text not null default '' | |
| `telefono` | text not null default '' | Teléfono público, 10 dígitos |
| `telefono_guardia` | text not null default '' | Celular del médico de guardia (urgencias), 10 dígitos |
| `zona_horaria` | text not null default 'America/Mexico_City' | |
| `urgencias_24h` | boolean not null default true | Si atienden urgencias a cualquier hora |
| `horario_citas` | jsonb not null default '{}' | `{"lunes": ["09:00","20:00"], ..., "domingo": null}`; `null` o ausente = no hay citas ese día |
| `politicas` | jsonb not null default '[]' | Lista de textos |
| `bot_activo` | boolean not null default true | Interruptor general de la recepcionista |
| `es_demo` | boolean not null default true | Agrega "(Mensaje de demostración)" a confirmaciones |

**`perfiles_usuarios`**: usuario del panel → negocio.
`user_id uuid not null unique` (id de Supabase Auth), `negocio_id`, `nombre text not null default ''`,
`rol text not null check (rol in ('ADMIN','RECEPCION'))`. En el demo los dos roles pueden hacer todo.

**`servicios`**: lo que se agenda y sus precios.
`id uuid pk`, `negocio_id`, `clave text not null` (ej. `consulta`; `unique(negocio_id, clave)`), `nombre text not null`,
`precio numeric(10,2) not null check (precio >= 0)`, `minutos int not null check (minutos > 0)`,
`descripcion text not null default ''`, `activo boolean not null default true`, `orden int not null default 0`.
**No se borran, se desactivan** (las citas viejas los usan).

**`preguntas_frecuentes`**: `id uuid pk`, `negocio_id`, `pregunta text not null`, `respuesta text not null`,
`activa boolean not null default true`, `orden int not null default 0`.

**`whatsapp_cuentas`**: el número de WhatsApp de cada negocio. **Solo backend.**
`id uuid pk`, `negocio_id`, `phone_number_id text not null unique`, `numero_visible text not null default ''`,
`access_token text` (null = usar `WHATSAPP_ACCESS_TOKEN` del `.env`), `activo boolean not null default true`.

**`whatsapp_mensajes_procesados`**: para no contestar dos veces el mismo mensaje. **Solo backend.**
`wa_message_id text pk`, `negocio_id`, `created_at`.

**`conversaciones`**: una plática de WhatsApp, una llamada o una prueba del panel.

| Columna | Tipo | Notas |
| --- | --- | --- |
| `id` | uuid pk | |
| `negocio_id` | uuid | |
| `canal` | text not null | `check in ('whatsapp','llamada','prueba')` |
| `contacto` | text not null | WhatsApp: `wa_id`. Llamada y prueba: `llamada-<8 hex>` / `prueba-<8 hex>` (lo genera B) |
| `nombre_contacto` | text not null default '' | Nombre del perfil de WhatsApp o el que dio en la llamada |
| `telefono` | text not null default '' | 10 dígitos si se conoce (de WhatsApp o lo que dictó en la llamada) |
| `estado` | text not null default 'BOT' | `check in ('BOT','HUMANO','URGENCIA','CERRADA')` (sección 6.3) |
| `tomada_por` | uuid null | `user_id` de quien tomó el chat |
| `ultimo_mensaje_en` | timestamptz not null default now() | Lo actualiza un trigger (abajo) |
| `ultimo_mensaje_cliente_en` | timestamptz null | Lo actualiza el trigger; sirve para la ventana de 24 h de Meta |
| `resumen` | text not null default '' | Resumen de la llamada (lo escribe B al colgar) |
| `updated_at` | timestamptz not null default now() | Trigger |

Índice único parcial: `(negocio_id, contacto) where canal = 'whatsapp'` (una plática por número).

**`mensajes`**: cada mensaje de una conversación.
`id uuid pk`, `negocio_id`, `conversacion_id uuid not null references conversaciones(id) on delete cascade`,
`rol text not null check in ('cliente','asistente','humano','sistema')`, `texto text not null`,
`tipo text not null default 'texto' check in ('texto','audio','imagen','otro')`, `wa_message_id text null`.
`humano` = alguien del equipo escribió desde el panel. `sistema` = aviso interno (ej. "Se pasó al médico de guardia").
Índice `(conversacion_id, created_at)`.

**`citas`**

| Columna | Tipo | Notas |
| --- | --- | --- |
| `id` | uuid pk | |
| `negocio_id` | uuid | |
| `folio` | text not null | `unique(negocio_id, folio)` |
| `servicio_id` | uuid not null references servicios(id) | |
| `inicio`, `fin` | timestamptz not null | `fin = inicio + servicios.minutos` |
| `nombre_dueno`, `mascota`, `especie` | text not null | |
| `telefono` | text not null | 10 dígitos |
| `motivo` | text not null default '' | |
| `estado` | text not null default 'AGENDADA' | `check in ('AGENDADA','CANCELADA','ATENDIDA','NO_ASISTIO')` |
| `origen` | text not null | `check in ('whatsapp','llamada','panel','prueba')` |
| `conversacion_id` | uuid null references conversaciones(id) on delete set null | |
| `recordatorio_enviado_en` | timestamptz null | |
| `updated_at` | timestamptz not null default now() | Trigger |

**Regla que garantiza la base:** dos citas `AGENDADA` del mismo negocio nunca se enciman (una sola agenda en el demo).
Índice `(negocio_id, inicio)`.

**`urgencias`**: `id uuid pk`, `negocio_id`, `conversacion_id uuid null` (on delete set null), `canal text not null`
(`whatsapp`/`llamada`/`prueba`), `nombre_dueno text not null default ''`, `telefono text not null default ''`,
`descripcion text not null`, `estado text not null default 'NUEVA' check in ('NUEVA','ATENDIDA')`,
`atendida_por uuid null`, `atendida_en timestamptz null`.

**`pendientes`**: llamadas de regreso y cosas que la IA no puede resolver.
`id uuid pk`, `negocio_id`, `conversacion_id uuid null` (on delete set null), `canal text not null`,
`nombre text not null default ''`, `telefono text not null default ''`, `motivo text not null`,
`estado text not null default 'NUEVO' check in ('NUEVO','RESUELTO')`, `resuelto_en timestamptz null`.

**`uso_ia`**: cuánto gasta la IA. **Solo backend.**
`id bigint generated always as identity pk`, `negocio_id uuid null`, `proveedor text not null` (`gemini`/`claude`),
`modelo text not null`, `para text not null default ''` (ej. `whatsapp`, `llamada`, `resumen`),
`tokens_entrada int not null default 0`, `tokens_cache int not null default 0`, `tokens_salida int not null default 0`,
`costo_usd numeric(12,6) not null default 0`.

### 3.2 Triggers

- Al insertar en `mensajes`: `conversaciones.ultimo_mensaje_en = new.created_at`; si `rol = 'cliente'`, también
  `ultimo_mensaje_cliente_en = new.created_at`.
- `updated_at = now()` en cada `update` de `conversaciones` y `citas`.

### 3.3 Funciones

**`auth_negocio_id() returns uuid`**: negocio del usuario con sesión (`perfiles_usuarios` por `auth.uid()`).
Es `security definer` con `search_path` fijo, igual que `auth_restaurante_id()` de CocinaEnOrden.

**`agendar_cita(...)`**: crea la cita de forma atómica. **Solo `service_role`** (la usa B).

```sql
agendar_cita(
  p_negocio_id uuid, p_servicio_clave text, p_inicio timestamptz,
  p_nombre_dueno text, p_telefono text, p_mascota text, p_especie text,
  p_motivo text, p_origen text, p_conversacion_id uuid
) returns citas   -- la fila completa creada
```

1. Busca el servicio activo por `(negocio, clave)`.
2. Calcula `fin`.
3. Bloquea por negocio para que dos citas al mismo tiempo no se crucen.
4. Revisa que no se encime.
5. Asigna el siguiente folio del negocio e inserta.

Errores (`raise exception` con este texto exacto al inicio del mensaje):

- `NEGOCIO_NO_EXISTE`
- `SERVICIO_NO_EXISTE`
- `HORARIO_OCUPADO`

La función **no** revisa el horario de atención; eso lo hace B antes de llamarla.

### 3.4 Permisos (RLS)

RLS activado en **todas** las tablas. `anon` no tiene acceso a nada. Las políticas de `authenticated` siempre filtran
`negocio_id = auth_negocio_id()` (en `negocios`: `id = auth_negocio_id()`). Los permisos por columna son `grant` de
columnas.

| Tabla | El panel (`authenticated`) puede |
| --- | --- |
| `negocios` | leer; cambiar solo `nombre, nombre_asistente, direccion, referencias, telefono, telefono_guardia, zona_horaria, urgencias_24h, horario_citas, politicas, bot_activo` |
| `perfiles_usuarios` | leer solo su propia fila |
| `servicios` | leer, insertar, cambiar (sin borrar) |
| `preguntas_frecuentes` | leer, insertar, cambiar, borrar |
| `conversaciones`, `mensajes` | solo leer (las acciones van por el backend) |
| `citas` | leer; cambiar solo `estado` y `motivo` |
| `urgencias` | leer; cambiar solo `estado, atendida_por, atendida_en` |
| `pendientes` | leer; cambiar solo `estado, resuelto_en` |
| `whatsapp_cuentas`, `whatsapp_mensajes_procesados`, `uso_ia` | nada |

`service_role` (el backend) puede todo y salta RLS.

### 3.5 Tiempo real

Las tablas `mensajes`, `conversaciones`, `citas`, `urgencias` y `pendientes` se agregan a la publicación
`supabase_realtime`. El panel se suscribe a sus cambios; RLS decide qué le llega.

### 3.6 Entregables de A

| Archivo | Qué lleva |
| --- | --- |
| `supabase/migraciones/01_esquema.sql` | Tablas, índices y triggers |
| `supabase/migraciones/02_seguridad.sql` | RLS, grants y `auth_negocio_id` |
| `supabase/migraciones/03_funciones.sql` | `agendar_cita` |
| `supabase/migraciones/04_tiempo_real.sql` | Publicación de tiempo real |
| `supabase/semilla_demo.sql` | Negocio demo con id fijo, servicios, horario, políticas y unas 8 preguntas frecuentes de veterinaria. Sin `whatsapp_cuentas` ni usuarios: eso se agrega en la Fase 2 |

Requisitos de las migraciones:
- Se pueden correr **dos veces** sin error.
- Se pueden pegar en el editor SQL de Supabase **en orden**.

## 4. Variables de entorno

Cada parte crea su `.env.example` con estos nombres, sin valores reales. Las llaves reales se ponen en la Fase 2.

**`backend/.env`**

| Variable | Valor / ejemplo | Para qué |
| --- | --- | --- |
| `ENTORNO` | `desarrollo` \| `produccion` | En producción se exige la firma de Meta |
| `SUPABASE_URL` | `https://xxxx.supabase.co` | |
| `SUPABASE_KEY` | llave **secreta** (`sb_secret_…` o `service_role`) | El backend salta RLS |
| `IA_PROVEEDOR` | `gemini` (default) \| `claude` | Qué IA usa la recepcionista |
| `GEMINI_API_KEY` | | Google AI Studio (gratis) |
| `GEMINI_MODELOS` | `gemini-3.8-flash,gemini-3.5-flash-lite` | Se prueban en orden |
| `ANTHROPIC_API_KEY` | | Solo si `IA_PROVEEDOR=claude` |
| `CLAUDE_MODELO` | `claude-haiku-5-5` | |
| `WHATSAPP_VERIFY_TOKEN` | texto largo inventado | Verificación del webhook en Meta |
| `WHATSAPP_APP_SECRET` | | Clave secreta de la app de Meta (firma `X-Hub-Signature-256`) |
| `WHATSAPP_ACCESS_TOKEN` | | Token de Meta si la cuenta no trae uno propio |
| `WHATSAPP_API_VERSION` | `v24.0` | Usar la que muestre la app de Meta |
| `WHATSAPP_PLANTILLA_RECORDATORIO` | vacío | Nombre de la plantilla aprobada (vacío en el demo) |
| `CLAVE_INTERNA` | texto largo inventado | La misma en `voz/.env` |
| `CORS_ORIGINS` | `http://localhost:3000` | |
| `BOT_ESPERA_SEGUNDOS` | `4` | Espera a que el cliente termine de escribir |
| `RECORDATORIOS_ACTIVOS` | `true` | |

**`panel/.env.local`**

| Variable | Ejemplo |
| --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | `https://xxxx.supabase.co` |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | llave **pública** (`sb_publishable_…` o `anon`) |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` |

**`voz/.env`**

| Variable | Ejemplo | Para qué |
| --- | --- | --- |
| `BACKEND_URL` | `http://localhost:8000` | |
| `CLAVE_INTERNA` | la misma del backend | |
| `NEGOCIO_ID` | `00000000-0000-4000-8000-000000000001` | Qué negocio contesta |
| `WHISPER_MODELO` | `small` | Tamaño del modelo de Whisper |
| `WHISPER_DISPOSITIVO` | `auto` \| `cpu` \| `cuda` | La laptop tiene una RTX 3050 |
| `KOKORO_VOZ` | `ef_dora` | Voz en español |
| `KOKORO_VELOCIDAD` | `1.0` | |
| `MODO_LLAMADA` | `live` \| `local` | Fase 2: `live` usa Gemini Live; `local`, Whisper + Kokoro |
| `GEMINI_API_KEY` | `AQ.…` (la misma del backend) | Para Gemini Live; sin ella, la llamada usa Whisper + Kokoro |
| `LIVE_MODELO` | `gemini-3.8-live` | Modelo de Gemini Live |
| `LIVE_VOZ` | `Sulafat` | Voz de Gemini (la eligió Jesús el 30/11/2026) |

Los modelos de voz se guardan en `voz/modelos/`, que no se sube a git.

## 5. API del backend (dueño: B)

### 5.1 Públicas

| Método y ruta | Qué hace |
| --- | --- |
| `GET /` | `{"estado": "activo", "servicio": "Recepcionista API"}` |
| `GET /api/v1/webhooks/whatsapp` | Verificación de Meta: si `hub.mode=subscribe` y `hub.verify_token` = `WHATSAPP_VERIFY_TOKEN`, responde `hub.challenge` en texto plano; si no, 403 |
| `POST /api/v1/webhooks/whatsapp` | Mensajes de Meta. Valida `X-Hub-Signature-256` con `WHATSAPP_APP_SECRET`; en `desarrollo` y sin secreto, se acepta sin firma. Responde 200 `{"status": "ok"}` de inmediato y trabaja en segundo plano. El negocio sale de `metadata.phone_number_id` → `whatsapp_cuentas` |

### 5.2 Internas (solo para la voz)

Header obligatorio `X-Clave-Interna: <CLAVE_INTERNA>`. Sin él, o si es distinta: 401. Si `CLAVE_INTERNA` está vacía,
el backend rechaza todas estas rutas.

**`POST /api/v1/interno/llamadas`**: empieza una llamada.

```json
// pide
{"negocio_id": "00000000-0000-4000-8000-000000000001"}
// responde 200
{
  "conversacion_id": "uuid",
  "saludo": "Hospital Veterinario Huellitas, le atiende Lucía, asistente virtual. Esta llamada puede grabarse. ¿En qué le puedo ayudar?",
  "negocio": {"nombre": "Hospital Veterinario Huellitas", "nombre_asistente": "Lucía"}
}
```

Errores: 404 (no existe el negocio) y 409 (`bot_activo` apagado).

**`POST /api/v1/interno/llamadas/{conversacion_id}/turno`**: lo que dijo la persona (ya transcrito).

```json
// pide
{"texto": "quiero una cita para vacunar a mi perro mañana"}
// responde 200
{
  "respuesta": "Claro. ¿A qué hora le acomoda mañana?",
  "accion": "SEGUIR",
  "telefono_transferencia": null
}
```

- `accion`:
  - `SEGUIR`: la llamada continúa.
  - `TRANSFERIR`: urgencia. Después de decir la respuesta, la página muestra "Pasando la llamada al médico de guardia" y
    el número de `telefono_transferencia`, y cuelga.
  - `COLGAR`: ya se despidió.
- `respuesta` viene lista para decirse en voz alta: sin emojis, sin listas ni formato.
- Errores: 404 (no existe la conversación) y 409 (la llamada ya terminó).

**`POST /api/v1/interno/llamadas/{conversacion_id}/terminar`**: la persona colgó, o terminó la llamada.
Pide `{}` y responde 200 `{"resumen": "Agendó vacuna para Max el jueves 4 a las 10:00."}`. Pone la conversación en
`CERRADA`. Se puede llamar dos veces: la segunda devuelve el mismo resumen.

#### 5.2.1 Llamada con Gemini Live (agregado en la Fase 2, 30/11/2026)

Con Gemini Live un solo modelo oye, piensa y habla (voz `Sulafat`). La voz abre la llamada con
`POST /api/v1/interno/llamadas` igual que antes y luego usa estas rutas (mismo header `X-Clave-Interna`; 404 si no
existe la llamada y 409 si ya terminó):

| Método y ruta | Pide | Responde |
| --- | --- | --- |
| `POST …/llamadas/{id}/live` | `{}` | `{"sistema": "...", "herramientas": [{"nombre", "descripcion", "parametros"}], "saludo": "..."}`: instrucciones del canal llamada + estilo de voz en tiempo real + fecha y hora, y las mismas herramientas de la sección 6 |
| `POST …/llamadas/{id}/live/mensaje` | `{"rol": "cliente" \| "asistente", "texto": "..."}` | `{"urgencia": null}` o, si el detector fijo encuentra una urgencia en lo que dijo la persona, la registra y responde `{"urgencia": {"texto": "<indicación fija>", "telefono": "<guardia>"}}` |
| `POST …/llamadas/{id}/live/herramienta` | `{"nombre": "agendar_cita", "args": {...}}` | `{"resultado": "...", "error": false, "accion": "SEGUIR" \| "TRANSFERIR" \| "COLGAR", "telefono_transferencia": null}`. `registrar_urgencia` responde `TRANSFERIR` y la indicación fija para decir tal cual; `terminar_llamada`, `COLGAR` |
| `POST …/llamadas/{id}/live/uso` | `{"modelo", "tokens_entrada", "tokens_salida", "costo_usd"}` | `{"ok": true}`; se guarda en `uso_ia` con `para = "llamada"`. El costo es lo que costaría en el nivel de pago |

El resumen sigue saliendo de `…/terminar`. Si Gemini Live no conecta, la página usa la ruta `turno` de arriba
(Whisper + Kokoro) como respaldo.

### 5.3 Del panel

Header obligatorio `Authorization: Bearer <access_token de Supabase>`. El backend valida el token, saca el negocio de
`perfiles_usuarios` y solo deja tocar cosas de ese negocio. Si no se cumple: 401 (sin sesión) o 403 (sin negocio, o es
de otro negocio).

| Método y ruta | Pide | Responde |
| --- | --- | --- |
| `GET /api/v1/admin/estado` | — | `{"bot_activo": true, "whatsapp": {"configurado": true, "conectado": true, "numero": "+1 555…", "nombre_verificado": "…"}, "ia": {"proveedor": "gemini", "modelo": "gemini-3.8-flash"}, "uso_hoy": {"llamadas_ia": 42, "costo_usd": 0.0}}` |
| `POST /api/v1/admin/conversaciones/{id}/tomar` | — | `{"estado": "HUMANO"}` |
| `POST /api/v1/admin/conversaciones/{id}/soltar` | — | `{"estado": "BOT"}` (también saca de `URGENCIA`) |
| `POST /api/v1/admin/conversaciones/{id}/mensajes` | `{"texto": "…"}` | `{"enviado": true, "mensaje_id": "uuid"}` |
| `POST /api/v1/admin/citas/{id}/recordar` | — | `{"enviado": true}` |
| `POST /api/v1/admin/probar` | `{"texto": "…", "conversacion_id": "uuid" \| null}` | `{"conversacion_id": "uuid", "respuesta": "…", "accion": "SEGUIR"}` |

Detalles:
- **Datos de WhatsApp en `estado`.** `numero` y `nombre_verificado` pueden ser `null`. `conectado` se revisa con Meta.
- **Mandar un mensaje desde el panel** (`…/mensajes`):
  - solo sirve en canal `whatsapp`; si es otro canal, 400;
  - se manda por WhatsApp y se guarda con `rol = 'humano'`;
  - si la conversación estaba en `BOT`, pasa a `HUMANO`;
  - si ya pasaron 24 horas desde el último mensaje del cliente, 409 con el texto "Pasaron más de 24 horas desde su
    último mensaje; WhatsApp no deja escribirle hasta que él vuelva a escribir".
- **Recordar una cita** (`…/recordar`): manda el recordatorio en ese momento (sirve en la visita). Si la cita no está
  `AGENDADA`, 409. Si la ventana de 24 h está cerrada y no hay plantilla, 409.
- **Probar** (`…/probar`) es el chat de prueba del panel:
  - usa el mismo cerebro que WhatsApp, con canal `prueba`;
  - sin `conversacion_id`, empieza una conversación nueva;
  - las citas de prueba se guardan con `origen = 'prueba'`.

Todo lo demás (editar el negocio, servicios, preguntas, marcar citas, atender urgencias y pendientes, el interruptor
`bot_activo`) lo hace el panel **directo en Supabase**, con los permisos de la sección 3.4.

## 6. Comportamiento de la recepcionista (dueño: B; C y D lo muestran)

### 6.1 Lo que hace

- Contesta solo con lo que hay en la base: `negocios`, `servicios` activos y `preguntas_frecuentes` activas.
- Agenda con herramientas, igual que en la primera demo de voz:
  - fecha y hora actual;
  - consultar disponibilidad;
  - agendar;
  - buscar citas por teléfono;
  - cancelar (mover = cancelar y agendar otra);
  - registrar urgencia;
  - pedir llamada de regreso (crea un `pendiente`).
- **Horarios libres:**
  - los calcula B con `horario_citas`, en pasos de 30 minutos;
  - no se ofrecen horas con menos de 30 minutos de anticipación;
  - no se ofrecen horas que choquen con citas `AGENDADA`.
- **Antes de agendar:** repite servicio, día, hora y mascota, y pide que confirme.
- **WhatsApp:**
  - mensajes cortos, de "usted", máximo 1 emoji;
  - espera `BOT_ESPERA_SEGUNDOS` por si el cliente manda varios mensajes seguidos (agrupador de CocinaEnOrden);
  - la confirmación de cita lleva folio, dirección y precio.
- **Llamada:** frases cortas para decirse en voz alta.
- **Audio de WhatsApp:** si la IA puede oírlo (Gemini), se transcribe y se atiende. Si no, pide amablemente que lo
  escriba.
- **Foto:** dice que no puede ver fotos. Si parece urgencia, aplica 6.2.

### 6.2 Urgencias (antes que todo)

1. **Detector fijo, sin IA,** antes de llamar a la IA, con palabras como estas (B la amplía):
   - no respira, le cuesta respirar, encías moradas o blancas;
   - convulsiona, atropell-, sangra mucho, no para de sangrar;
   - envenen-, veneno, raticida, comió chocolate;
   - no puede orinar, abdomen hinchado o duro, vomita sangre;
   - se desmayó, no se levanta, golpe de calor;
   - se tragó.

   La IA también puede marcarla con la herramienta `registrar_urgencia`.
2. **En WhatsApp:**
   - responde un texto fijo con la dirección y el teléfono de guardia ("Tráigalo de inmediato, no necesita cita. Ya
     avisé al médico de guardia…");
   - crea la fila en `urgencias` y pone la conversación en `URGENCIA`. El bot **se calla** en ese chat hasta "Devolver
     al bot" en el panel;
   - intenta avisar por WhatsApp a `telefono_guardia`. Si Meta lo rechaza (ventana de 24 h), queda solo el aviso del
     panel.
3. **En la llamada:** responde con la indicación de traerlo ya y la dirección, crea la fila en `urgencias` y devuelve
   `accion: "TRANSFERIR"` con `telefono_transferencia = telefono_guardia`.
4. **En el panel:** cada `urgencia` nueva suena y se queda visible hasta que alguien la marca `ATENDIDA`.

### 6.3 Estados de una conversación

| Estado | Qué hace el bot | Cómo se llega |
| --- | --- | --- |
| `BOT` | Contesta | Al empezar; con "Devolver al bot" (`/soltar`) |
| `HUMANO` | Se calla; guarda los mensajes del cliente | "Tomar el chat" (`/tomar`), o alguien escribe desde el panel |
| `URGENCIA` | Se calla; guarda los mensajes del cliente | El detector o la herramienta de urgencia |
| `CERRADA` | Nada | La llamada o la prueba terminó |

Si `negocios.bot_activo = false`, el bot no contesta en ningún chat; los mensajes se guardan igual.

### 6.4 Recordatorios

- Cada 10 minutos, B busca citas `AGENDADA` sin `recordatorio_enviado_en` que cumplan dos cosas:
  - faltan entre 2 y 24 horas para la cita;
  - se agendaron con más de 24 horas de anticipación.
- **Ventana de 24 h abierta** (el cliente escribió en las últimas 24 h): manda texto libre.
- **Ventana cerrada:** usa `WHATSAPP_PLANTILLA_RECORDATORIO`. Si está vacía, no manda nada y lo anota en el registro.
- Al mandar, llena `recordatorio_enviado_en`.

### 6.5 Detalle de Meta que B debe cuidar

- **Número de México:** Meta manda el `from` como `521` + 10 dígitos. Para **enviar**, B quita el `1`:
  `5215512345678` → `525512345678`. Así lo acepta la lista de números permitidos del número de prueba.
- **De `wa_id` a 10 dígitos:** se quitan los primeros `521` o `52`.

## 7. Qué hace cada subagente (resumen)

| | Carpeta | Usa del contrato | Entrega |
| --- | --- | --- | --- |
| **A** | `supabase/` | Sección 3 | Migraciones, semilla y `pruebas/` con PGlite |
| **B** | `backend/` | Secciones 2–6 | FastAPI completo, `.env.example`, `pytest` sin red; adapta lo copiado de CocinaEnOrden y borra lo que ya no sirva (Evolution, pedidos) |
| **C** | `panel/` | Secciones 2, 3, 4 y 5.3 | Pantallas Hoy, Citas, Pláticas, Información del negocio y Probar, con login; estilo y marco de CocinaEnOrden con acento propio |
| **D** | `voz/` | Secciones 2, 4 y 5.2 | Servicio en 8001: página `/llamada` (botón Llamar/Colgar, detección de silencio, transcripción en pantalla), Whisper, Kokoro y puente con el backend; su API interna página↔servidor la decide D |

Ninguno toca la carpeta de otro. Si un subagente cree que el contrato está mal, lo sigue igual y lo anota en
`NOTAS.md`.

## 8. Cambios de la Fase 2 (aprobados por Jesús el 30/11/2026)

Salen de las propuestas en los `NOTAS.md` de cada parte. Donde este apartado y el resto del contrato digan cosas
distintas, gana este apartado.

### 8.1 Ya hechos y probados (solo se anotan)

**Base de datos (A):**
- `perfiles_usuarios` tiene `id uuid pk`; `user_id` sigue `not null unique`.
- `agendar_cita` tiene un error extra, `CONVERSACION_NO_EXISTE`: la conversación no existe o es de otro negocio.
- Si una cita llega sin folio, el trigger `citas_asignar_folio` se lo pone.
- La restricción que impide encimar citas se llama `citas_sin_encimarse` y falla con el código `23P01`.
- Checks extra:
  - `urgencias.canal` y `pendientes.canal` en (`whatsapp`, `llamada`, `prueba`);
  - `citas.fin > inicio`;
  - `negocios.horario_citas` es un objeto y `negocios.politicas` es una lista.
  - `uso_ia.proveedor` no tiene check.
- RLS encendido desde la migración 01.
- `anon` no recibe permisos nuevos en `public`.

**Backend (B):**
- Un 422 por validación responde `{"detail": "Faltan datos o no son válidos"}`.
- `/admin/probar` puede responder `accion: "TRANSFERIR"` (urgencia), y funciona aunque `bot_activo` sea `false`.
- Si `bot_activo` es `false`, los recordatorios no se mandan.
- En `uso_ia`, `tokens_entrada` no cuenta lo que se leyó de caché.
- Una cita hecha por llamada se confirma por WhatsApp solo si esa persona tiene la ventana de 24 h abierta. Mandar
  la confirmación sin ventana pide una plantilla aprobada, y esa se hará cuando haya cliente.

**Variables nuevas (sección 4):**
- Backend:
  - `WHATSAPP_PLANTILLA_IDIOMA` (`es_MX`);
  - `CORS_RED_LOCAL` (`true` deja abrir el panel desde otro aparato de la red);
  - `WHATSAPP_PIN`: PIN de 6 dígitos con el que se registró el número de WhatsApp. Solo hace falta para volver a
    registrarlo.
- Voz: `MODO_LLAMADA`, `GEMINI_API_KEY`, `LIVE_MODELO` y `LIVE_VOZ` (ver 5.2.1).
- Para cualquier programa en Python, `BACKEND_URL` va como `http://127.0.0.1:8000`, no `localhost`: en esta laptop,
  `localhost` pierde unos 0.3 s en cada petición.
- `WHATSAPP_API_VERSION=v25.0`.
- `GEMINI_MODELOS`: el modelo rápido va primero (`gemini-3.5-flash-lite,gemini-3.8-flash`).

**Voz (D):**
- El backend nunca recibe un `texto` vacío en `turno`.
- La voz espera al backend hasta 45 s; el backend debe contestar en menos de 15 s.

### 8.2 Se hacen ahora (para la demo)

1. **Terminar una prueba.** `POST /api/v1/admin/probar/{conversacion_id}/terminar` hace dos cosas:
   - pasa la conversación de canal `prueba` a `CERRADA`;
   - cancela sus citas de origen `prueba`, para que no ocupen horarios reales.

   Responde `{"ok": true, "citas_canceladas": n}`. Si la conversación no es de canal `prueba`, responde 400. El panel
   la llama al tocar "Empezar de nuevo".
2. **Horario con descanso.** Cada día de `negocios.horario_citas` acepta dos formas:
   - un rango, como hoy: `["09:00","20:00"]`;
   - una lista de rangos: `[["09:00","14:00"],["16:00","20:00"]]`.

   Las dos formas valen para la agenda, para los horarios libres y para el panel.

### 8.3 Para cuando haya cliente

- Agendar desde el panel (`POST /admin/citas`).
- Llaves foráneas compuestas `(conversacion_id, negocio_id)`.
- Check de 10 dígitos en los teléfonos.
- `negocio_id default auth_negocio_id()`.
- Último mensaje guardado en `conversaciones`.
- Que se vea el nombre de quien tomó el chat.
- Índice único de `whatsapp_cuentas` por negocio.
- Tokens de escritura de caché de Claude en `uso_ia`.
- Pedir al backend que mande horas y precios ya en palabras.
