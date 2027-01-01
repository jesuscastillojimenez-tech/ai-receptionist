-- =====================================================================
-- 03_funciones.sql: agendar_cita(), crea una cita de forma atómica.
-- Contrato: CONTRATOS.md, sección 3.3. Solo la puede ejecutar service_role (el backend).
--
-- Errores (el mensaje empieza exactamente con estos textos):
--   NEGOCIO_NO_EXISTE    el negocio no existe
--   SERVICIO_NO_EXISTE   no hay servicio ACTIVO con esa clave en ese negocio
--   HORARIO_OCUPADO      choca con otra cita AGENDADA del negocio
--   CONVERSACION_NO_EXISTE  (extra, ver NOTAS.md) la conversación no es de ese negocio
--
-- No revisa el horario de atención: eso lo hace el backend antes de llamarla.
-- Se puede correr dos veces sin error.
-- =====================================================================

create or replace function public.agendar_cita(
  p_negocio_id      uuid,
  p_servicio_clave  text,
  p_inicio          timestamptz,
  p_nombre_dueno    text,
  p_telefono        text,
  p_mascota         text,
  p_especie         text,
  p_motivo          text,
  p_origen          text,
  p_conversacion_id uuid
)
returns public.citas
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_servicio  public.servicios;
  v_fin       timestamptz;
  v_choque    text;
  v_cita      public.citas;
begin
  -- 0. El negocio existe
  if p_negocio_id is null
     or not exists (select 1 from public.negocios n where n.id = p_negocio_id) then
    raise exception 'NEGOCIO_NO_EXISTE'
      using detail = format('No existe el negocio %s', p_negocio_id);
  end if;

  -- 1. Servicio activo por (negocio, clave)
  select s.* into v_servicio
    from public.servicios s
   where s.negocio_id = p_negocio_id
     and s.clave = p_servicio_clave
     and s.activo;
  if not found then
    raise exception 'SERVICIO_NO_EXISTE'
      using detail = format('No hay servicio activo con clave "%s"', p_servicio_clave);
  end if;

  -- La conversación (si viene) debe ser del mismo negocio
  if p_conversacion_id is not null
     and not exists (select 1 from public.conversaciones c
                      where c.id = p_conversacion_id and c.negocio_id = p_negocio_id) then
    raise exception 'CONVERSACION_NO_EXISTE'
      using detail = format('La conversación %s no es de este negocio', p_conversacion_id);
  end if;

  -- 2. Fin = inicio + minutos del servicio
  v_fin := p_inicio + make_interval(mins => v_servicio.minutos);

  -- 3. Candado por negocio: dos citas del mismo negocio se agendan una tras otra
  --    (se suelta solo al terminar la transacción). Es el mismo que usa el trigger del folio.
  perform pg_advisory_xact_lock(hashtextextended('agenda:' || p_negocio_id::text, 0));

  -- 4. Que no se encime con otra cita AGENDADA (tocarse en el borde sí se vale)
  select c.folio into v_choque
    from public.citas c
   where c.negocio_id = p_negocio_id
     and c.estado = 'AGENDADA'
     and c.inicio < v_fin
     and c.fin > p_inicio
   order by c.inicio
   limit 1;
  if found then
    raise exception 'HORARIO_OCUPADO'
      using detail = format('Choca con la cita %s', v_choque);
  end if;

  -- 5. Insertar; el folio siguiente del negocio lo pone el trigger citas_asignar_folio
  begin
    insert into public.citas (
      negocio_id, servicio_id, inicio, fin, nombre_dueno, telefono,
      mascota, especie, motivo, origen, conversacion_id
    ) values (
      p_negocio_id, v_servicio.id, p_inicio, v_fin, p_nombre_dueno, p_telefono,
      p_mascota, p_especie, coalesce(p_motivo, ''), p_origen, p_conversacion_id
    )
    returning * into v_cita;
  exception when exclusion_violation then
    -- Respaldo: alguien insertó directo una cita que choca justo en este momento
    raise exception 'HORARIO_OCUPADO'
      using detail = 'Choca con otra cita agendada';
  end;

  return v_cita;
end;
$$;

revoke execute on function public.agendar_cita(uuid, text, timestamptz, text, text, text, text, text, text, uuid)
  from public, anon, authenticated;
grant execute on function public.agendar_cita(uuid, text, timestamptz, text, text, text, text, text, text, uuid)
  to service_role;
