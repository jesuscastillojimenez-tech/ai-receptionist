-- =====================================================================
-- 04_tiempo_real.sql: tablas que el panel escucha en tiempo real.
-- Contrato: CONTRATOS.md, sección 3.5. RLS decide qué cambios le llegan a cada usuario.
-- Se puede correr dos veces sin error (solo agrega lo que falta).
-- =====================================================================

do $$
declare
  v_tabla text;
begin
  -- En Supabase la publicación ya existe; esto es solo por si se corre en otro Postgres.
  if not exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    create publication supabase_realtime;
  end if;

  -- Si la publicación ya incluye todas las tablas, no hay nada que agregar.
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime' and puballtables) then
    return;
  end if;

  foreach v_tabla in array array['mensajes', 'conversaciones', 'citas', 'urgencias', 'pendientes']
  loop
    if not exists (
      select 1 from pg_publication_tables
       where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = v_tabla
    ) then
      execute format('alter publication supabase_realtime add table public.%I', v_tabla);
    end if;
  end loop;
end;
$$;
