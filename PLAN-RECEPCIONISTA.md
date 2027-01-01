# PLAN-RECEPCIONISTA: demo de $0 de la recepcionista de IA

> Este es el plan real con el que se construyó la primera versión. En esta copia pública no van las carpetas
> `_referencia/` ni los datos de negocios reales.

## 1. Qué se construye

Una recepcionista de IA para una veterinaria que corre en la laptop y cuesta $0. Tiene tres partes:

1. **WhatsApp:** contesta con el número de prueba gratis de Meta (Cloud API oficial). Da precios, horarios y servicios.
   También agenda, cambia y cancela citas, manda el recordatorio un día antes y pasa las urgencias a una persona.
2. **Llamada:** una página web en la que se habla con la recepcionista por voz. Whisper escucha y Kokoro habla, los dos
   corren en la laptop, sin Twilio ni Vapi. Usa la misma información y la misma agenda que el WhatsApp.
3. **Panel:** Next.js con login. Tiene cinco pantallas:
   - *Hoy:* todo lo que entró hoy, con sonido para las urgencias.
   - *Citas.*
   - *Pláticas:* con el botón "Tomar el chat".
   - *Información del negocio:* precios, horarios y preguntas frecuentes.
   - *Probar:* chat de prueba sin WhatsApp.

Primero se arma con un negocio ficticio ("Hospital Veterinario Huellitas"). Después se cambia la información
por la de un negocio real desde el panel.

## 2. Por qué cuesta $0

| Pieza | Con qué | Costo |
| --- | --- | --- |
| Base de datos y login | Supabase, plan gratis | $0 |
| WhatsApp | Número de prueba de la Cloud API de Meta (hasta 5 celulares registrados) | $0 |
| IA | Gemini, plan gratis de Google AI Studio. Claude Haiku 5.5 queda como opción (centavos por día) | $0 |
| Voz | Whisper (escuchar) y Kokoro (hablar) en la laptop | $0 |
| Dirección pública para el webhook de Meta | ngrok, plan gratis con un dominio fijo | $0 |
| Servidor | La laptop | $0 |

## 3. Reglas fijas (nadie las cambia)

1. **No se toca la carpeta de `cocina-en-orden`** (está en servicio en la cocina). Solo se copiaron
   archivos de ahí en la Fase 0. Ningún subagente lo abre.
2. **La recepcionista nunca da diagnósticos, dosis ni medicinas**, y no dice si algo "no es grave".
3. **Solo habla del negocio.** Si le preguntan otra cosa, contesta que solo ayuda con la veterinaria. Meta prohíbe
   asistentes de propósito general desde el 15/01/2026.
4. **Toda urgencia pasa a una persona.** En WhatsApp el bot se calla en ese chat hasta que alguien lo regrese desde el
   panel, y suena un aviso en el panel.
5. **Precios, horarios y disponibilidad salen solo de la base de datos.** La IA nunca los inventa.
6. **El bot nunca inicia conversaciones.** La única excepción es el recordatorio de una cita que el cliente agendó.
7. **Si le preguntan, dice que es una asistente virtual.** En la llamada avisa al empezar que la llamada puede grabarse.
8. **Las llaves nunca se suben a git ni se escriben en el chat.** Viven en archivos `.env` que están en `.gitignore`.
9. **Sin mezclar negocios:** el negocio siempre sale del número de WhatsApp, del login o de la configuración de la voz.
   Nunca se usa un negocio "por defecto".

## 4. Carpetas

```
Negocio/recepcionista/
├── PLAN-RECEPCIONISTA.md   este plan
├── CONTRATOS.md            lo que las 4 partes acuerdan (tablas, API, variables, formatos)
├── CLAUDE.md               reglas para Claude y los subagentes
├── supabase/               subagente A: base de datos
├── backend/                subagente B: FastAPI (WhatsApp, cerebro de la recepcionista, API)
├── panel/                  subagente C: Next.js
└── voz/                    subagente D: página de llamada con Whisper y Kokoro
```

Cada carpeta trae `_referencia/` con lo copiado de CocinaEnOrden y del demo de voz que le sirve. Es solo para leer.

## 5. Fases

### Fase 0: preparar (Claude principal) ✅ al aprobar CONTRATOS.md

1. Crear la carpeta `recepcionista` y copiar de CocinaEnOrden y del demo de voz lo que se reutiliza (sección 6).
2. Escribir `CLAUDE.md` con las reglas de trabajo.
3. Escribir `CONTRATOS.md`.
4. **Jesús revisa y aprueba `CONTRATOS.md`.** Sin esa aprobación no empieza la Fase 1.

### Fase 1: construir (4 subagentes en paralelo, cada uno solo en su carpeta)

Ninguno tiene llaves reales todavía. Cada uno prueba su parte con dobles falsos: PGlite en lugar de Supabase, y Meta y
la IA simulados en las pruebas.

| Subagente | Carpeta | Qué entrega | Listo cuando |
| --- | --- | --- | --- |
| A | `supabase/` | Migraciones (tablas, seguridad por negocio, función para agendar sin encimar citas, tiempo real) y semilla del negocio demo | `npm test` en `supabase/pruebas` pasa: aislamiento entre negocios, no se enciman citas, folios, permisos del panel |
| B | `backend/` | Webhook y envío de WhatsApp Cloud API, cerebro de la recepcionista con herramientas (agenda, precios, urgencias, llamadas de regreso), Gemini o Claude con registro de costo, detector de urgencias, "Tomar el chat", recordatorios, API del panel y API interna para la voz | `pytest` pasa sin red, con pruebas de los flujos: precio, cita, cambio, urgencia, fuera de tema y persona tomando el chat |
| C | `panel/` | Login, Hoy, Citas, Pláticas, Información del negocio y Probar, con el marco y el estilo de CocinaEnOrden | `npm run build` y `npm run lint` pasan |
| D | `voz/` | Servicio en el puerto 8001: página `/llamada`, Whisper, Kokoro y el puente con la API interna del backend | `pytest` pasa con el backend simulado, y una prueba de ida y vuelta (Kokoro dice una frase y Whisper la entiende) funciona en la laptop |

Al terminar, cada subagente deja en su carpeta un `NOTAS.md` con:
- cómo se instala y se corre;
- qué probó;
- qué quedó pendiente;
- los cambios que propone al contrato.

### Fase 2: juntar (Claude principal y Jesús)

1. Revisar el trabajo de los 4 y las propuestas de cambio al contrato.
2. Jesús hace los pasos que solo él puede hacer (sección 7). Claude se los da paso a paso.
3. Correr las migraciones en Supabase, crear el usuario del panel y conectar el número de prueba de Meta con ngrok.
4. Prueba de punta a punta:
   - un WhatsApp desde el celular agenda una cita, y la cita aparece en el panel;
   - una urgencia suena en el panel;
   - la llamada web agenda otra cita.
5. `iniciar.bat` y `apagar.bat` para prender y apagar todo con doble clic.

### Fase 3: pulir y ensayar

1. 30 conversaciones de WhatsApp:
   - precios, cita, cambio de cita y urgencia;
   - pregunta fuera de tema y groserías;
   - audio y foto.
2. 30 llamadas web: con ruido, con prisa, con nombres raros de mascotas y con una urgencia. Se mide cuánto tarda en
   contestar cada frase.
3. Cambiar la información del negocio por la de un negocio real y ensayar la demostración.

## 6. Qué se copió en la Fase 0

| Origen | Destino | Para qué |
| --- | --- | --- |
| CocinaEnOrden `backend/app` (config, auth, database, agrupador, humano, conversaciones, cola_salida, ai_service, main) | `backend/app/` | Base que el subagente B adapta |
| CocinaEnOrden, historial de git (commit `3c29f26`): `whatsapp_cloud.py` y el webhook de la Cloud API | `backend/app/` | El adaptador oficial que ya existió |
| CocinaEnOrden `bot.py`, webhook de Evolution y pruebas | `backend/_referencia/` | Ejemplos de flujo y de pruebas |
| `demo-voz-veterinaria`: herramientas, agenda, prompt y negocio demo | `backend/_referencia/` y `supabase/_referencia/` | Herramientas y reglas de la recepcionista ya probadas |
| CocinaEnOrden `frontend` (marco, login, sesión, estilos, configuración) | `panel/` | Marco del panel |
| CocinaEnOrden pantallas Hoy y WhatsApp | `panel/_referencia/` | Ejemplo de sonido, tiempo real y estilo |
| CocinaEnOrden `supabase/migrations` y `pruebas` (PGlite) | `supabase/_referencia/` y `supabase/pruebas/` | Estilo de seguridad por negocio y cómo probar sin Supabase |
| `demo-voz-veterinaria`: página demo y prompt de voz | `voz/_referencia/` | Reglas para hablar por voz |

## 7. Lo que solo Jesús puede hacer

Claude da los pasos para principiante en el momento en que cada uno haga falta:

1. **Supabase:** crear el proyecto gratis, copiar la URL y las dos llaves a los `.env`, y correr las migraciones en el
   editor SQL. También crear el usuario del panel.
2. **Gemini:** sacar la llave gratis en Google AI Studio. Si quieres probar Claude Haiku 5.5, también una llave de
   Anthropic.
3. **Meta:** crear la app en developers.facebook.com, activar WhatsApp, sacar el número de prueba, registrar tu celular y
   copiar el token, el ID del número y la clave secreta de la app.
4. **ngrok:** crear la cuenta gratis, sacar tu dominio fijo e instalar el programa. Con ese dominio se registra el webhook
   en Meta.
5. **Datos del negocio:** juntar su información pública (horario, servicios, precios publicados, dirección) para
   cargarla en el panel.

## 8. Lo que no va en el demo

- Pagos y facturación.
- Historial clínico.
- Varios doctores con agendas separadas.
- Número telefónico real.
- Servidor en la nube.
- Plantillas aprobadas por Meta (en el demo el recordatorio va dentro de las 24 horas).

Todo eso entra cuando un cliente acepte.
