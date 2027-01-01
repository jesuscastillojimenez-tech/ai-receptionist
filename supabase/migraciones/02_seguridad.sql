-- =====================================================================
-- 02_seguridad.sql: RLS, permisos por tabla y por columna, y auth_negocio_id().
-- Contrato: CONTRATOS.md, secciones 3.3 y 3.4.
--
-- Idea: Supabase le da TODO a anon y authenticated en cada tabla nueva de "public".
-- Aquí primero se quita todo y luego se da solo lo que dice el contrato.
-- Se puede correr dos veces sin error.
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. auth_negocio_id(): negocio del usuario con sesión
-- security definer + search_path fijo para que nadie la pueda "secuestrar".
-- ---------------------------------------------------------------------
create or replace function public.auth_negocio_id()
returns uuid
language sql
stable
security definer
set search_path = ''
as $$
  select p.negocio_id
    from public.perfiles_usuarios p
   where p.user_id = auth.uid()
   limit 1;
$$;

revoke execute on function public.auth_negocio_id() from public, anon;
grant execute on function public.auth_negocio_id() to authenticated, service_role;

-- Las funciones de trigger no se llaman directo (Postgres no revisa EXECUTE al disparar un trigger).
revoke execute on function public.poner_updated_at() from public, anon, authenticated;
revoke execute on function public.mensajes_actualizar_conversacion() from public, anon, authenticated;
revoke execute on function public.citas_asignar_folio() from public, anon, authenticated;

-- ---------------------------------------------------------------------
-- 2. RLS activado en todas las tablas
-- Las tablas sin políticas (whatsapp_cuentas, whatsapp_mensajes_procesados, uso_ia)
-- quedan cerradas para todos menos service_role (el backend), que salta RLS.
-- ---------------------------------------------------------------------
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
-- 3. Permisos de tabla y de columna
-- "revoke all" también quita los permisos por columna que hubiera.
-- ---------------------------------------------------------------------
revoke all on table
  public.negocios, public.perfiles_usuarios, public.servicios, public.preguntas_frecuentes,
  public.whatsapp_cuentas, public.whatsapp_mensajes_procesados, public.conversaciones,
  public.mensajes, public.citas, public.urgencias, public.pendientes, public.uso_ia
from anon, authenticated;

do $$
begin
  execute format('revoke all on sequence %s from anon, authenticated',
                 pg_get_serial_sequence('public.uso_ia', 'id'));
  execute format('grant all on sequence %s to service_role',
                 pg_get_serial_sequence('public.uso_ia', 'id'));
end;
$$;

-- El backend (service_role) puede todo.
grant usage on schema public to authenticated, service_role;
grant all on table
  public.negocios, public.perfiles_usuarios, public.servicios, public.preguntas_frecuentes,
  public.whatsapp_cuentas, public.whatsapp_mensajes_procesados, public.conversaciones,
  public.mensajes, public.citas, public.urgencias, public.pendientes, public.uso_ia
to service_role;

-- El panel (authenticated), tabla 3.4 del contrato:
-- negocios: leer; cambiar solo estas columnas (no id, giro, es_demo ni created_at)
grant select on public.negocios to authenticated;
grant update (nombre, nombre_asistente, direccion, referencias, telefono, telefono_guardia,
              zona_horaria, urgencias_24h, horario_citas, politicas, bot_activo)
  on public.negocios to authenticated;

-- perfiles_usuarios: leer solo su propia fila (la política lo filtra)
grant select on public.perfiles_usuarios to authenticated;

-- servicios: leer, insertar, cambiar (sin borrar: se desactivan)
grant select, insert, update on public.servicios to authenticated;

-- preguntas_frecuentes: leer, insertar, cambiar, borrar
grant select, insert, update, delete on public.preguntas_frecuentes to authenticated;

-- conversaciones y mensajes: solo leer (las acciones van por el backend)
grant select on public.conversaciones, public.mensajes to authenticated;

-- citas: leer; cambiar solo estado y motivo
grant select on public.citas to authenticated;
grant update (estado, motivo) on public.citas to authenticated;

-- urgencias: leer; cambiar solo estado, atendida_por, atendida_en
grant select on public.urgencias to authenticated;
grant update (estado, atendida_por, atendida_en) on public.urgencias to authenticated;

-- pendientes: leer; cambiar solo estado, resuelto_en
grant select on public.pendientes to authenticated;
grant update (estado, resuelto_en) on public.pendientes to authenticated;

-- whatsapp_cuentas, whatsapp_mensajes_procesados, uso_ia: nada para el panel.

-- Lo que se cree después en "public" tampoco se le abre a anon.
alter default privileges in schema public revoke all on tables from anon;
alter default privileges in schema public revoke all on sequences from anon;
alter default privileges in schema public revoke all on functions from anon;

-- ---------------------------------------------------------------------
-- 4. Políticas (RLS) para el panel
-- Se borran todas las de estas tablas y se vuelven a crear, así correrlo dos veces
-- deja exactamente lo mismo.
-- ---------------------------------------------------------------------
do $$
declare
  v_pol record;
begin
  for v_pol in
    select policyname, tablename
      from pg_policies
     where schemaname = 'public'
       and tablename in ('negocios', 'perfiles_usuarios', 'servicios', 'preguntas_frecuentes',
                         'whatsapp_cuentas', 'whatsapp_mensajes_procesados', 'conversaciones',
                         'mensajes', 'citas', 'urgencias', 'pendientes', 'uso_ia')
  loop
    execute format('drop policy %I on public.%I', v_pol.policyname, v_pol.tablename);
  end loop;
end;
$$;

-- negocios: solo el mío (por id)
create policy "negocio propio: leer" on public.negocios
  for select to authenticated
  using (id = (select public.auth_negocio_id()));

create policy "negocio propio: cambiar" on public.negocios
  for update to authenticated
  using (id = (select public.auth_negocio_id()))
  with check (id = (select public.auth_negocio_id()));

-- perfiles_usuarios: solo mi fila
create policy "perfil propio: leer" on public.perfiles_usuarios
  for select to authenticated
  using (user_id = (select auth.uid()));

-- El resto: siempre negocio_id = auth_negocio_id(), solo con los comandos que permite el contrato.
do $$
declare
  v_t record;
  v_cmd text;
  v_filtro constant text := 'negocio_id = (select public.auth_negocio_id())';
begin
  for v_t in
    select * from (values
      ('servicios',            array['select', 'insert', 'update']),
      ('preguntas_frecuentes', array['select', 'insert', 'update', 'delete']),
      ('conversaciones',       array['select']),
      ('mensajes',             array['select']),
      ('citas',                array['select', 'update']),
      ('urgencias',            array['select', 'update']),
      ('pendientes',           array['select', 'update'])
    ) as t(tabla, comandos)
  loop
    foreach v_cmd in array v_t.comandos
    loop
      execute format(
        'create policy %I on public.%I for %s to authenticated %s',
        'mi negocio: ' || v_cmd,
        v_t.tabla,
        v_cmd,
        case v_cmd
          when 'insert' then format('with check (%s)', v_filtro)
          when 'update' then format('using (%s) with check (%s)', v_filtro, v_filtro)
          else format('using (%s)', v_filtro)
        end
      );
    end loop;
  end loop;
end;
$$;
