# NOTAS del panel (subagente C, Fase 1)

Panel de Next.js 16.3.6 para la recepcionista de IA: login, **Hoy**, **Citas**, **Pláticas**, **Información del
negocio** y **Probar**. Sigue `CONTRATOS.md` (secciones 2, 3, 4, 5.3 y 6).

## Cómo instalar y correr

```bash
cd panel
npm install
copy .env.example .env.local   # y poner la URL y la llave PÚBLICA de Supabase (Fase 2)
npm run dev                    # http://localhost:3000
npm run build && npm run lint  # revisión completa
```

- Sin `.env.local`, el panel **compila igual**: `lib/supabase.ts` usa valores de relleno y la pantalla de entrada
  dice "Falta conectar el panel con la base de datos (archivo .env.local)". No se creó ningún `.env.local`.
- Variables (`.env.example`): `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `NEXT_PUBLIC_API_URL`.
- El usuario del panel se crea en Supabase Auth y necesita su fila en `perfiles_usuarios` (rol `ADMIN` o
  `RECEPCION`, los dos ven y hacen todo).

## Qué hay

| Ruta | Qué hace |
| --- | --- |
| `/` | Manda a `/hoy` |
| `/login` | Correo y contraseña de Supabase Auth |
| `/hoy` | Urgencias `NUEVA` arriba en grande con "Ya la atendí" (`ATENDIDA`, `atendida_por`, `atendida_en`); contadores (pláticas de WhatsApp, llamadas, citas agendadas hoy, urgencias nuevas, pendientes); pendientes `NUEVO` con "Resuelto"; lista de pláticas y llamadas de hoy con canal, nombre/teléfono, último mensaje y estado; estado del sistema (`GET /api/v1/admin/estado`) e interruptor `bot_activo` (directo en `negocios`) |
| `/citas` | Hoy / Mañana / Próximos 7 días, agrupadas por día; folio, hora, servicio y precio, mascota y especie, dueño, teléfono, origen, estado, motivo; Atendida / No asistió / Cancelar (con confirmación) directo en Supabase y "Mandar recordatorio" (`POST …/recordar`, muestra el `detail` si falla); casilla "Ver canceladas" |
| `/platicas` | Lista filtrable por canal (WhatsApp / Llamadas / Pruebas), estado y búsqueda por nombre o teléfono; detalle (`?c=<id>`) con burbujas por rol (cliente, asistente, "Equipo", aviso del sistema), resumen de la llamada, "Tomar el chat" / "Devolver al bot" (`/tomar`, `/soltar`) y caja para escribir solo en WhatsApp (`/mensajes`; el 409 de las 24 h se muestra tal cual) |
| `/negocio` | Datos (solo columnas permitidas en 3.4), horario de citas por día (`horario_citas` con llaves sin acento y `null` los días cerrados), servicios (agregar, editar, activar/desactivar; nunca borrar), preguntas frecuentes (agregar, editar, activar, borrar con confirmación) y políticas (lista) |
| `/probar` | Chat con `POST /api/v1/admin/probar`, guarda el `conversacion_id` (también en `sessionStorage`), "Empezar de nuevo", ejemplos con un clic y aviso de que las citas de prueba quedan con origen prueba y ocupan el horario |

Archivos principales:

- `lib/sesion.tsx`: sesión → `perfiles_usuarios` → `negocios (nombre, zona_horaria, nombre_asistente)`.
- `lib/alarma.tsx`: urgencias nuevas para **todas** las pantallas, sirena con Web Audio (sin archivos) que se repite
  cada 3 s hasta "Ya la atendí", botón "Activar sonido" (el navegador pide un clic), banda roja en las otras
  pantallas y el título de la pestaña con "🚨 (1) Urgencia". Si en ese aparato ya activaron el sonido, se vuelve a
  activar solo con el primer clic o tecla.
- `lib/tiempoReal.ts`: suscripción a cambios (sección 3.5) filtrada por `negocio_id` (o por conversación en el
  detalle), recarga de respaldo cada 30 s y al volver a la pestaña.
- `lib/fechas.ts`: todo en la zona del negocio y en español ("jueves 4 de diciembre, 10:30", 24 h); rangos de día
  calculados en esa zona.
- `lib/api.ts`: manda el JWT; convierte errores en texto sencillo (sin servidor, 401, 403, 422, 500) y respeta el
  `detail` del backend.
- `lib/tipos.ts` y `lib/estados.ts`: columnas del contrato y textos de cada estado, canal y origen.
- `components/Marco.tsx` (pestañas, claro/oscuro, botón de sonido), `components/ui.tsx`, `FilaConversacion.tsx`,
  `DetallePlatica.tsx`, `components/negocio/*`.

Cambios al marco copiado: acento verde azulado (`teal`) en lugar de naranja, logo 🐾, modo oscuro con la paleta
nueva, se quitó todo lo de cocina/pedidos (`lib/releer.ts` borrado), se quitó `next/font/google` (descarga fuentes
al compilar y el build debe funcionar sin internet; se usa la letra del sistema), `_referencia/` excluido de
TypeScript y ESLint, y el paquete se llama `panel-recepcionista`.

## Qué probé (resultado real, 29/11/2026)

1. `npm install`: 366 paquetes, sin errores (avisos abajo).
2. `npx eslint` (`npm run lint`): **0 errores, 0 avisos**. `npx tsc --noEmit`: sin errores.
3. `npm run build` **sin `.env.local`**: compila; 8 rutas estáticas (`/`, `/citas`, `/hoy`, `/login`, `/negocio`,
   `/platicas`, `/probar`, `/_not-found`).
4. `next start` del build sin variables: `/` → `/hoy` → `/login` con el aviso de "Falta conectar…", **0 errores de
   consola**.
5. `next dev` contra un Supabase falso (PostgREST y Auth mínimos) y un backend falso, hechos con un script temporal
   en la carpeta temporal de la sesión (no es parte del proyecto ni se entrega). En el navegador:
   - Login con contraseña mala → "Correo o contraseña incorrectos"; con la buena entra a `/hoy`.
   - Hoy: urgencia en grande; "Activar sonido" → la sirena sonó (8 tonos en 6.5 s, contados en la página); "Ya la
     atendí" → mandó `{"estado":"ATENDIDA","atendida_por":<user_id>,"atendida_en":<ISO>}` con filtro
     `estado=eq.NUEVA`, la sirena paró (0 tonos) y el título volvió a la normalidad. "Resuelto" →
     `{"estado":"RESUELTO","resuelto_en":…}`. Interruptor → `{"bot_activo":false}` y `true`. Estado del sistema
     mostró WhatsApp, IA y costo.
   - Citas: "Mandar recordatorio" con 409 → se mostró el `detail`; Cancelar → `{"estado":"CANCELADA"}` con
     filtro `estado=eq.AGENDADA`; agrupación por día correcta en `America/Mexico_City` (una cita a las 00:40 cayó en
     "Mañana").
   - Pláticas: burbujas por rol, resumen de llamada, `/tomar` y `/soltar` llamados con token, mensaje con 409 → el
     texto de las 24 h tal cual y el texto escrito se conserva.
   - Negocio: el `update` de datos solo llevó las 8 columnas permitidas; horario guardado como
     `{"lunes":["09:00","20:00"],…,"sabado":null,"domingo":null}`; el encabezado cambió al nuevo nombre; servicio
     nuevo con clave `desparasitacion_interna`; activar/desactivar; pregunta agregada y borrada; políticas guardadas.
   - Probar: respuesta, aviso de urgencia con `accion: TRANSFERIR` y el `conversacion_id` reusado en el segundo
     mensaje.
   - Vista de celular (375 px) y modo oscuro revisados.
   - Consola: sin errores de React ni de hidratación. Solo los esperados: el 400 del login malo, los 409 a propósito
     y "WebSocket … failed" porque el Supabase falso no tiene tiempo real.

## Pendiente

- Probar con Supabase real (RLS, `grant` de columnas, tiempo real) y con el backend real: Fase 2. El tiempo real
  **no** se pudo probar (el respaldo de 30 s sí funciona).
- No hay pruebas automáticas del panel (no se pidió marco de pruebas).
- `npm audit` reporta 11 vulnerabilidades (7 moderadas, 3 altas, 1 crítica) en las dependencias tal como se
  copiaron; no corrí `npm audit fix` para no cambiar versiones. Revisar en Fase 2.
- `npm` avisó que el script de instalación de `unrs-resolver` no está aprobado (`allowScripts`); ESLint funciona igual.
- No se pueden crear citas desde el panel (el contrato no da ruta ni permiso; ver propuesta 1).

## Cambios que propongo al contrato

1. **Agendar desde el panel.** `citas.origen` acepta `panel`, pero el panel no puede insertar citas ni hay ruta.
   Propongo `POST /api/v1/admin/citas` (`{servicio_clave, inicio, nombre_dueno, telefono, mascota, especie, motivo}`
   → la cita creada con `agendar_cita`, 409 `HORARIO_OCUPADO`) para la persona que contesta el teléfono fijo.
2. **Terminar una prueba.** Nada pasa una conversación `prueba` a `CERRADA`, y las citas de prueba ocupan horarios
   reales. Propongo `POST /api/v1/admin/probar/{conversacion_id}/terminar`: la cierra y cancela sus citas de origen
   `prueba`. El panel lo llamaría en "Empezar de nuevo".
3. **Último mensaje en `conversaciones`.** Agregar `ultimo_mensaje_texto text not null default ''` (y su `rol`) al
   trigger de `mensajes`. Hoy el panel tiene que pedir los mensajes de hasta 100 conversaciones para la vista previa.
4. **Nombre de quien tomó el chat.** `perfiles_usuarios` solo deja leer la propia fila, así que el panel solo puede
   decir "La tomaste tú" u "otra persona del equipo". Propongo dejar leer `user_id, nombre` de los perfiles del mismo
   negocio.
5. **Horario con descanso.** `horario_citas` admite un solo rango por día; muchas veterinarias cierran a comer.
   Propongo permitir también una lista de rangos (`[["09:00","14:00"],["16:00","20:00"]]`) más adelante.

## Fase 2: cambios aprobados al contrato (CONTRATOS.md 8.2, 30/11/2026)

- **Probar → "Empezar de nuevo"** llama a `POST /api/v1/admin/probar/{id}/terminar`: cierra la prueba y cancela sus
  citas de prueba. El aviso amarillo ya lo explica.
- **Horario de citas:** cada día abierto tiene la casilla "Descanso" con dos horas. Se guarda como
  `[["09:00","14:00"],["16:00","20:00"]]`; sin descanso sigue siendo `["09:00","20:00"]`. `HorarioCitas` en
  `lib/tipos.ts` acepta las dos formas.
- `npx tsc --noEmit` y `npm run lint` pasan. Falta verlo en el navegador con sesión iniciada.
