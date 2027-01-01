-- =====================================================================
-- 01_esquema.sql: tablas, índices y triggers de la recepcionista.
-- Contrato: CONTRATOS.md, secciones 3.1 y 3.2.
--
-- Se puede correr dos veces sin error (todo usa "if not exists" u "or replace").
-- Orden en el editor SQL de Supabase: 01 -> 02 -> 03 -> 04 -> semilla_demo.sql
-- =====================================================================

-- ---------------------------------------------------------------------
-- 0. Extensión btree_gist
-- Sirve para la regla "dos citas AGENDADA del mismo negocio nunca se enciman":
-- deja mezclar "mismo negocio" (uuid, =) con "rangos de tiempo que se cruzan" (&&)
-- en una sola restricción de exclusión. En Supabase las extensiones van en el
-- esquema "extensions" (ya existe; el "if not exists" no hace nada ahí).
-- ---------------------------------------------------------------------
create schema if not exists extensions;
create extension if not exists btree_gist with schema extensions;

-- ---------------------------------------------------------------------
-- 1. Tablas
-- ---------------------------------------------------------------------

-- Cada cliente (veterinaria).
create table if not exists public.negocios (
  id                uuid primary key default gen_random_uuid(),
  nombre            text not null,
  nombre_asistente  text not null default 'Lucía',
  giro              text not null default 'veterinaria',
  direccion         text not null default '',
  referencias       text not null default '',
  telefono          text not null default '',          -- teléfono público, 10 dígitos
  telefono_guardia  text not null default '',          -- celular del médico de guardia, 10 dígitos
  zona_horaria      text not null default 'America/Mexico_City',
  urgencias_24h     boolean not null default true,
  -- {"lunes": ["09:00","20:00"], ..., "domingo": null}; null o ausente = no hay citas ese día
  horario_citas     jsonb not null default '{}'::jsonb,
  politicas         jsonb not null default '[]'::jsonb, -- lista de textos
  bot_activo        boolean not null default true,
  es_demo           boolean not null default true,
  created_at        timestamptz not null default now(),
  constraint negocios_horario_es_objeto check (jsonb_typeof(horario_citas) = 'object'),
  constraint negocios_politicas_es_lista check (jsonb_typeof(politicas) = 'array')
);

-- Usuario del panel (Supabase Auth) -> negocio.
-- El contrato no nombra una llave primaria; se agrega "id" como en CocinaEnOrden (ver NOTAS.md).
create table if not exists public.perfiles_usuarios (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null unique,                    -- id de Supabase Auth
  negocio_id  uuid not null references public.negocios(id),
  nombre      text not null default '',
  rol         text not null check (rol in ('ADMIN', 'RECEPCION')),
  created_at  timestamptz not null default now()
);
create index if not exists perfiles_usuarios_negocio_idx on public.perfiles_usuarios (negocio_id);

-- Lo que se agenda y sus precios. No se borran: se desactivan (las citas viejas los usan).
create table if not exists public.servicios (
  id           uuid primary key default gen_random_uuid(),
  negocio_id   uuid not null references public.negocios(id),
  clave        text not null,                          -- ej. 'consulta'
  nombre       text not null,
  precio       numeric(10,2) not null check (precio >= 0),
  minutos      int not null check (minutos > 0),
  descripcion  text not null default '',
  activo       boolean not null default true,
  orden        int not null default 0,
  created_at   timestamptz not null default now(),
  constraint servicios_clave_unica unique (negocio_id, clave)
);

create table if not exists public.preguntas_frecuentes (
  id          uuid primary key default gen_random_uuid(),
  negocio_id  uuid not null references public.negocios(id),
  pregunta    text not null,
  respuesta   text not null,
  activa      boolean not null default true,
  orden       int not null default 0,
  created_at  timestamptz not null default now()
);
create index if not exists preguntas_frecuentes_negocio_idx on public.preguntas_frecuentes (negocio_id, orden);

-- El número de WhatsApp de cada negocio. Solo backend.
create table if not exists public.whatsapp_cuentas (
  id               uuid primary key default gen_random_uuid(),
  negocio_id       uuid not null references public.negocios(id),
  phone_number_id  text not null unique,
  numero_visible   text not null default '',
  access_token     text,                               -- null = usar WHATSAPP_ACCESS_TOKEN del .env
  activo           boolean not null default true,
  created_at       timestamptz not null default now()
);
create index if not exists whatsapp_cuentas_negocio_idx on public.whatsapp_cuentas (negocio_id);

-- Para no contestar dos veces el mismo mensaje (Meta reintenta). Solo backend.
create table if not exists public.whatsapp_mensajes_procesados (
  wa_message_id  text primary key,
  negocio_id     uuid not null references public.negocios(id),
  created_at     timestamptz not null default now()
);
create index if not exists whatsapp_mensajes_procesados_fecha_idx on public.whatsapp_mensajes_procesados (created_at);

-- Una plática de WhatsApp, una llamada o una prueba del panel.
create table if not exists public.conversaciones (
  id                         uuid primary key default gen_random_uuid(),
  negocio_id                 uuid not null references public.negocios(id),
  canal                      text not null check (canal in ('whatsapp', 'llamada', 'prueba')),
  contacto                   text not null,            -- wa_id, 'llamada-<8 hex>' o 'prueba-<8 hex>'
  nombre_contacto            text not null default '',
  telefono                   text not null default '',
  estado                     text not null default 'BOT' check (estado in ('BOT', 'HUMANO', 'URGENCIA', 'CERRADA')),
  tomada_por                 uuid null,                -- user_id de quien tomó el chat
  ultimo_mensaje_en          timestamptz not null default now(),  -- lo actualiza un trigger
  ultimo_mensaje_cliente_en  timestamptz null,                    -- lo actualiza un trigger (ventana de 24 h)
  resumen                    text not null default '',
  created_at                 timestamptz not null default now(),
  updated_at                 timestamptz not null default now()   -- trigger
);
-- Una sola plática de WhatsApp por número en cada negocio (las llamadas y pruebas pueden repetirse).
create unique index if not exists conversaciones_whatsapp_unica
  on public.conversaciones (negocio_id, contacto) where canal = 'whatsapp';
create index if not exists conversaciones_recientes_idx on public.conversaciones (negocio_id, ultimo_mensaje_en desc);

-- Cada mensaje de una conversación.
create table if not exists public.mensajes (
  id               uuid primary key default gen_random_uuid(),
  negocio_id       uuid not null references public.negocios(id),
  conversacion_id  uuid not null references public.conversaciones(id) on delete cascade,
  rol              text not null check (rol in ('cliente', 'asistente', 'humano', 'sistema')),
  texto            text not null,
  tipo             text not null default 'texto' check (tipo in ('texto', 'audio', 'imagen', 'otro')),
  wa_message_id    text null,
  created_at       timestamptz not null default now()
);
create index if not exists mensajes_conversacion_idx on public.mensajes (conversacion_id, created_at);
create index if not exists mensajes_negocio_idx on public.mensajes (negocio_id, created_at);

-- Citas. La base garantiza que dos citas AGENDADA del mismo negocio nunca se enciman
-- (restricción "citas_sin_encimarse"). Si solo se tocan en el borde (una termina cuando
-- empieza la otra) sí se permite. Las CANCELADA, ATENDIDA y NO_ASISTIO no bloquean.
create table if not exists public.citas (
  id                       uuid primary key default gen_random_uuid(),
  negocio_id               uuid not null references public.negocios(id),
  folio                    text not null,              -- 'C-0001'; si llega vacío lo pone un trigger
  servicio_id              uuid not null references public.servicios(id),
  inicio                   timestamptz not null,
  fin                      timestamptz not null,       -- inicio + servicios.minutos
  nombre_dueno             text not null,
  mascota                  text not null,
  especie                  text not null,
  telefono                 text not null,              -- 10 dígitos
  motivo                   text not null default '',
  estado                   text not null default 'AGENDADA'
                             check (estado in ('AGENDADA', 'CANCELADA', 'ATENDIDA', 'NO_ASISTIO')),
  origen                   text not null check (origen in ('whatsapp', 'llamada', 'panel', 'prueba')),
  conversacion_id          uuid null references public.conversaciones(id) on delete set null,
  recordatorio_enviado_en  timestamptz null,
  created_at               timestamptz not null default now(),
  updated_at               timestamptz not null default now(),   -- trigger
  constraint citas_folio_unico unique (negocio_id, folio),
  constraint citas_fin_despues_de_inicio check (fin > inicio),
  constraint citas_sin_encimarse exclude using gist (
    negocio_id with =,
    tstzrange(inicio, fin, '[)') with &&
  ) where (estado = 'AGENDADA')
);
create index if not exists citas_negocio_inicio_idx on public.citas (negocio_id, inicio);
create index if not exists citas_conversacion_idx on public.citas (conversacion_id);

create table if not exists public.urgencias (
  id               uuid primary key default gen_random_uuid(),
  negocio_id       uuid not null references public.negocios(id),
  conversacion_id  uuid null references public.conversaciones(id) on delete set null,
  canal            text not null check (canal in ('whatsapp', 'llamada', 'prueba')),
  nombre_dueno     text not null default '',
  telefono         text not null default '',
  descripcion      text not null,
  estado           text not null default 'NUEVA' check (estado in ('NUEVA', 'ATENDIDA')),
  atendida_por     uuid null,
  atendida_en      timestamptz null,
  created_at       timestamptz not null default now()
);
create index if not exists urgencias_negocio_idx on public.urgencias (negocio_id, created_at desc);
create index if not exists urgencias_conversacion_idx on public.urgencias (conversacion_id);

-- Llamadas de regreso y cosas que la IA no puede resolver.
create table if not exists public.pendientes (
  id               uuid primary key default gen_random_uuid(),
  negocio_id       uuid not null references public.negocios(id),
  conversacion_id  uuid null references public.conversaciones(id) on delete set null,
  canal            text not null check (canal in ('whatsapp', 'llamada', 'prueba')),
  nombre           text not null default '',
  telefono         text not null default '',
  motivo           text not null,
  estado           text not null default 'NUEVO' check (estado in ('NUEVO', 'RESUELTO')),
  resuelto_en      timestamptz null,
  created_at       timestamptz not null default now()
);
create index if not exists pendientes_negocio_idx on public.pendientes (negocio_id, created_at desc);
create index if not exists pendientes_conversacion_idx on public.pendientes (conversacion_id);

-- Cuánto gasta la IA. Solo backend. negocio_id puede ser null (llamadas sin negocio).
create table if not exists public.uso_ia (
  id              bigint generated always as identity primary key,
  negocio_id      uuid null references public.negocios(id),
  proveedor       text not null,                       -- 'gemini' | 'claude'
  modelo          text not null,
  para            text not null default '',            -- 'whatsapp', 'llamada', 'resumen'...
  tokens_entrada  int not null default 0,
  tokens_cache    int not null default 0,
  tokens_salida   int not null default 0,
  costo_usd       numeric(12,6) not null default 0,
  created_at      timestamptz not null default now()
);
create index if not exists uso_ia_negocio_idx on public.uso_ia (negocio_id, created_at);

-- Cerradas desde que nacen: con RLS activado y sin políticas nadie del panel ni anónimo
-- ve nada hasta correr 02_seguridad.sql (que lo vuelve a activar y pone los permisos).
-- También evita el aviso de Supabase "tabla sin RLS" al pegar este archivo.
alter table public.negocios                      enable row level security;
alter table public.perfiles_usuarios             enable row level security;
alter table public.servicios                     enable row level security;
alter table public.preguntas_frecuentes          enable row level security;
alter table public.whatsapp_cuentas              enable row level security;
alter table public.whatsapp_mensajes_procesados  enable row level security;
alter table public.conversaciones                enable row level security;
alter table public.mensajes                      enable row level security;
alter table public.citas                         enable row level security;
alter table public.urgencias                     enable row level security;
alter table public.pendientes                    enable row level security;
alter table public.uso_ia                        enable row level security;

-- ---------------------------------------------------------------------
-- 2. Triggers
-- ---------------------------------------------------------------------

-- updated_at = now() en cada update de conversaciones y citas.
create or replace function public.poner_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

create or replace trigger conversaciones_updated_at
  before update on public.conversaciones
  for each row execute function public.poner_updated_at();

create or replace trigger citas_updated_at
  before update on public.citas
  for each row execute function public.poner_updated_at();

-- Al insertar un mensaje: la conversación guarda la hora del último mensaje y,
-- si lo mandó el cliente, también la del último mensaje del cliente (ventana de 24 h de Meta).
create or replace function public.mensajes_actualizar_conversacion()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  update public.conversaciones c
     set ultimo_mensaje_en = new.created_at,
         ultimo_mensaje_cliente_en = case when new.rol = 'cliente'
                                          then new.created_at
                                          else c.ultimo_mensaje_cliente_en end
   where c.id = new.conversacion_id;
  return null;
end;
$$;

create or replace trigger mensajes_actualizar_conversacion
  after insert on public.mensajes
  for each row execute function public.mensajes_actualizar_conversacion();

-- Folio de cita: 'C-' + 4 dígitos, consecutivo por negocio. Si la cita llega sin folio
-- (así la inserta agendar_cita), se asigna aquí. El candado por negocio evita que dos
-- citas creadas al mismo tiempo saquen el mismo número; la restricción unique es el respaldo.
create or replace function public.citas_asignar_folio()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_siguiente int;
begin
  if new.folio is null or new.folio = '' then
    -- Mismo candado que usa agendar_cita (se suelta al terminar la transacción).
    perform pg_advisory_xact_lock(hashtextextended('agenda:' || new.negocio_id::text, 0));

    select coalesce(max(substring(c.folio from 3)::int), 0) + 1
      into v_siguiente
      from public.citas c
     where c.negocio_id = new.negocio_id
       and c.folio ~ '^C-[0-9]{1,9}$';

    new.folio := 'C-' || lpad(v_siguiente::text, greatest(4, length(v_siguiente::text)), '0');
  end if;
  return new;
end;
$$;

create or replace trigger citas_asignar_folio
  before insert on public.citas
  for each row execute function public.citas_asignar_folio();
