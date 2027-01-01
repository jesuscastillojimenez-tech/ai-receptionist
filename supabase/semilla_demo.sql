-- =====================================================================
-- semilla_demo.sql: negocio demo "Hospital Veterinario Huellitas".
-- Datos de supabase/pruebas/negocio_demo.json + 8 preguntas frecuentes.
-- Sin whatsapp_cuentas ni usuarios (eso va en la Fase 2).
--
-- Se corre DESPUÉS de las 4 migraciones. Se puede correr dos veces: si el negocio,
-- los servicios o las preguntas ya existen, se regresan a estos datos (no se duplican).
-- OJO: si ya cambiaste la información del demo desde el panel, correrla de nuevo la
-- regresa a como está aquí. Las preguntas y servicios que agregaste en el panel se quedan.
-- =====================================================================

-- 1. Negocio (id fijo del contrato)
insert into public.negocios (
  id, nombre, nombre_asistente, giro, direccion, referencias, telefono, telefono_guardia,
  zona_horaria, urgencias_24h, horario_citas, politicas, bot_activo, es_demo
) values (
  '00000000-0000-4000-8000-000000000001',
  'Hospital Veterinario Huellitas',
  'Lucía',
  'veterinaria',
  'Av. Ejemplo 123, Colonia Ejemplo, CDMX',
  'Frente al parque, con estacionamiento propio',
  '5500000000',   -- teléfono público de ejemplo (falso)
  '5500000001',   -- celular de guardia de ejemplo (falso)
  'America/Mexico_City',
  true,
  '{
    "lunes":     ["09:00", "20:00"],
    "martes":    ["09:00", "20:00"],
    "miercoles": ["09:00", "20:00"],
    "jueves":    ["09:00", "20:00"],
    "viernes":   ["09:00", "20:00"],
    "sabado":    ["09:00", "15:00"],
    "domingo":   ["10:00", "14:00"]
  }'::jsonb,
  '[
    "Los precios son de la consulta; estudios, medicamentos y hospitalización se cotizan aparte después de revisar a la mascota.",
    "Para cancelar o mover una cita, avisar con al menos 3 horas de anticipación.",
    "Aceptamos efectivo, tarjeta y transferencia.",
    "Atendemos perros, gatos, conejos, aves y otros animales pequeños."
  ]'::jsonb,
  true,
  true
)
on conflict (id) do update set
  nombre           = excluded.nombre,
  nombre_asistente = excluded.nombre_asistente,
  giro             = excluded.giro,
  direccion        = excluded.direccion,
  referencias      = excluded.referencias,
  telefono         = excluded.telefono,
  telefono_guardia = excluded.telefono_guardia,
  zona_horaria     = excluded.zona_horaria,
  urgencias_24h    = excluded.urgencias_24h,
  horario_citas    = excluded.horario_citas,
  politicas        = excluded.politicas,
  bot_activo       = excluded.bot_activo,
  es_demo          = excluded.es_demo;

-- 2. Servicios (la clave es la que usa agendar_cita)
insert into public.servicios (negocio_id, clave, nombre, precio, minutos, activo, orden) values
  ('00000000-0000-4000-8000-000000000001', 'consulta',        'Consulta general',                                                 450, 30, true, 1),
  ('00000000-0000-4000-8000-000000000001', 'vacuna',          'Vacunación',                                                       380, 20, true, 2),
  ('00000000-0000-4000-8000-000000000001', 'desparasitacion', 'Desparasitación',                                                  250, 20, true, 3),
  ('00000000-0000-4000-8000-000000000001', 'estetica',        'Baño y corte (estética)',                                          350, 60, true, 4),
  ('00000000-0000-4000-8000-000000000001', 'especialidad',    'Consulta con especialista (ortopedia, cardiología, dermatología)', 850, 45, true, 5),
  ('00000000-0000-4000-8000-000000000001', 'urgencia',        'Consulta de urgencia (24 horas)',                                  900, 30, true, 6)
on conflict (negocio_id, clave) do update set
  nombre  = excluded.nombre,
  precio  = excluded.precio,
  minutos = excluded.minutos,
  activo  = excluded.activo,
  orden   = excluded.orden;

-- 3. Preguntas frecuentes (ids fijos para que no se dupliquen). Nada de consejos médicos.
insert into public.preguntas_frecuentes (id, negocio_id, pregunta, respuesta, activa, orden) values
  ('00000000-0000-4000-8000-000000000101', '00000000-0000-4000-8000-000000000001',
   '¿Tienen estacionamiento?',
   'Sí, contamos con estacionamiento propio para clientes. Estamos frente al parque.',
   true, 1),
  ('00000000-0000-4000-8000-000000000102', '00000000-0000-4000-8000-000000000001',
   '¿Qué formas de pago aceptan?',
   'Aceptamos efectivo, tarjeta y transferencia.',
   true, 2),
  ('00000000-0000-4000-8000-000000000103', '00000000-0000-4000-8000-000000000001',
   '¿Qué debo traer a la cita de vacunación?',
   'Traiga la cartilla de vacunación de su mascota si ya tiene una, y tráigala con correa o en transportadora.',
   true, 3),
  ('00000000-0000-4000-8000-000000000104', '00000000-0000-4000-8000-000000000001',
   '¿Atienden animales exóticos?',
   'Atendemos perros, gatos, conejos, aves y otros animales pequeños. Si su mascota es de otra especie, pregúntenos antes y con gusto le confirmamos si la podemos atender.',
   true, 4),
  ('00000000-0000-4000-8000-000000000105', '00000000-0000-4000-8000-000000000001',
   '¿Atienden urgencias?',
   'Sí, atendemos urgencias las 24 horas, todos los días, y no necesita cita. Si es una urgencia, traiga a su mascota de inmediato.',
   true, 5),
  ('00000000-0000-4000-8000-000000000106', '00000000-0000-4000-8000-000000000001',
   '¿Necesito cita?',
   'Para consulta, vacunas, desparasitación, estética y especialidad sí le recomendamos agendar. Las urgencias se atienden sin cita.',
   true, 6),
  ('00000000-0000-4000-8000-000000000107', '00000000-0000-4000-8000-000000000001',
   '¿Cómo llevo a mi mascota?',
   'Por su seguridad y la de los demás pacientes, traiga a los perros con correa y a los gatos en transportadora.',
   true, 7),
  ('00000000-0000-4000-8000-000000000108', '00000000-0000-4000-8000-000000000001',
   '¿Puedo cancelar o cambiar mi cita?',
   'Sí. Avísenos con al menos 3 horas de anticipación y con gusto la cancelamos o la cambiamos a otro horario.',
   true, 8)
on conflict (id) do update set
  negocio_id = excluded.negocio_id,
  pregunta   = excluded.pregunta,
  respuesta  = excluded.respuesta,
  activa     = excluded.activa,
  orden      = excluded.orden;
