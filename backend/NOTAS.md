# Backend (subagente B): NOTAS

FastAPI en un solo proceso: webhook y envío de la WhatsApp Cloud API, cerebro de la recepcionista (Gemini o Claude con
herramientas), urgencias, "Tomar el chat", recordatorios, API del panel y API interna para la voz.

## Cómo se instala y se corre

```bat
cd backend
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env        (y llenar los valores en la Fase 2)
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

- Un solo proceso (sin `--workers`): el agrupador de mensajes y los recordatorios viven en memoria.
- Webhook para registrar en Meta: `https://<dominio de ngrok>/api/v1/webhooks/whatsapp`, con el token de verificación
  `WHATSAPP_VERIFY_TOKEN` y suscripción al campo `messages`.
- Pruebas: `cd backend && .venv\Scripts\python -m pytest -q -p no:cacheprovider`

## Estructura

| Archivo | Qué hace |
| --- | --- |
| `app/main.py` | App, CORS, rutas, `GET /`, tarea de recordatorios, errores como `{"detail": "texto"}` |
| `app/core/config.py` | Variables de la sección 4 |
| `app/core/auth.py` | JWT del panel (`perfiles_usuarios.negocio_id`) y `X-Clave-Interna` |
| `app/api/v1/webhooks.py` | GET de verificación y POST con firma, idempotencia y agrupador |
| `app/api/v1/interno.py` | `/interno/llamadas…` (5.2) |
| `app/api/v1/admin.py` | `/admin/…` (5.3) |
| `app/services/datos.py` | **Única** capa de acceso a Supabase (`DatosSupabase`); las pruebas la cambian por una en memoria |
| `app/services/database.py` | Cliente de Supabase por hilo (de CocinaEnOrden) |
| `app/services/whatsapp_cloud.py` | Firma, enviar texto/plantilla, leído + "escribiendo…", descargar audio, info del número |
| `app/services/telefonos.py` | 521→52 al enviar; wa_id→10 dígitos |
| `app/services/atencion_whatsapp.py` | Flujo de un grupo de mensajes de WhatsApp |
| `app/services/recepcionista.py` | Cerebro común (WhatsApp, llamada, prueba) |
| `app/services/instrucciones.py` | Instrucciones del sistema con los datos de la base y reglas fijas; estilo por canal |
| `app/services/herramientas.py` | Herramientas sobre Supabase (fecha, disponibilidad, agendar, buscar, cancelar, urgencia, llamada de regreso, terminar llamada) |
| `app/services/horarios.py` | Horarios libres (lógica pura) |
| `app/services/urgencias.py` | Detector fijo, textos fijos y registro |
| `app/services/ia/` | Interfaz única + adaptadores `gemini.py` y `claude.py`, tabla de precios `costos.py` |
| `app/services/llamadas.py`, `prueba.py`, `recordatorios.py`, `avisos.py` | Llamada, chat de prueba, recordatorios, textos de confirmación |

Se borró lo de CocinaEnOrden que ya no sirve: `cola_salida.py` (ritmo anti-bloqueo de Evolution), `humano.py`
(solo se conservó partir en burbujas, en `texto.py`), `ai_service.py` (pedidos, cuaderno) y el viejo `conversaciones.py`.

## Qué se probó

`.venv\Scripts\python -m pytest -q -p no:cacheprovider` → **156 pruebas pasan, 0 fallan** (sin red: Supabase, Meta,
Gemini y Claude simulados). Cubren:

- Webhook: verificación GET (bien, mal, sin token), firma inválida → 401, sin secreto solo en desarrollo, texto →
  respuesta a Meta (con 521→52, token y "escribiendo…") y guardada, duplicado ignorado, número desconocido o cuenta
  inactiva ignorados, negocio por `phone_number_id` (con su propio token), mensajes seguidos en una sola respuesta,
  avisos de entrega, JSON inválido, CORS.
- Cerebro: precio sale de la base (se cambia a $777 y eso dice), flujo de cita completo (parámetros exactos de
  `agendar_cita` y confirmación con folio, dirección, precio y "(Mensaje de demostración)"), `HORARIO_OCUPADO`,
  `SERVICIO_NO_EXISTE`, horario fuera de agenda, buscar y cancelar (con folio + teléfono), llamada de regreso,
  urgencia por palabra (texto fijo, fila, estado `URGENCIA`, aviso a guardia y la IA NO se llama), urgencia por
  herramienta de la IA, Meta rechaza el aviso a guardia, `HUMANO`/`URGENCIA`/`bot_activo=false` → no contesta pero
  guarda, alguien toma el chat mientras la IA piensa, falla de la IA, audio con Gemini (transcribe) y con Claude (pide
  que lo escriba), audio urgente, fotos, stickers, historial para la IA.
- Horarios libres: día cerrado, pasos de 30 min, borde del cierre, anticipación de 30 min (justo en el borde),
  choques, zona horaria.
- Llamada: sin clave / clave mala / clave vacía → 401, iniciar (saludo exacto), 404/409, turno con texto limpio para
  voz, cita por llamada, urgencia → `TRANSFERIR` con `telefono_guardia`, `COLGAR`, terminar dos veces (mismo resumen),
  turno después de terminar → 409, resumen sin IA.
- Panel: sin token / token malo → 401, sin negocio → 403, de otro negocio → 403, 404, tomar/soltar (también sale de
  `URGENCIA`), mandar mensaje (ventana vencida → 409 con el texto exacto, otro canal → 400, Meta rechaza → 502),
  estado, recordar (texto libre, 409, plantilla), probar (nueva, continúa, cita con `origen='prueba'`, urgencia).
- Recordatorios: selección (2–24 h, más de 24 h de anticipación, bordes), ventana abierta, sin plantilla, con
  plantilla, bot apagado.
- Adaptadores de IA con clientes falsos de los SDK: llamado de herramientas, uso y costo, cambio de modelo de Gemini
  cuando uno falla, transcripción; Claude con caché en el sistema, esfuerzo "low", rechazo y errores del SDK.
- `DatosSupabase.agendar_cita`: parámetros `p_…` y traducción de errores `HORARIO_OCUPADO` / `SERVICIO_NO_EXISTE` /
  `NEGOCIO_NO_EXISTE`.

También se encendió `uvicorn` de verdad: `GET /` responde y `/admin/estado` sin token da 401.

## Decisiones que conviene saber

- **Costo de IA estimado.** `uso_ia.costo_usd` sale de una tabla de precios aproximados en `app/services/ia/costos.py`
  (Claude Haiku 5.5: $0.10 / $0.50 por millón de tokens; Gemini por familia Flash/Flash-Lite). En el plan gratis de
  Gemini el costo real es $0: lo anotado es lo que costaría con el plan de pago. La factura real manda.
- `uso_ia.tokens_entrada` = tokens de entrada cobrados completos (en Claude incluye los que se escriben en caché);
  `tokens_cache` = los leídos de la caché; `tokens_salida` incluye el razonamiento del modelo.
- Claude: modelo `CLAUDE_MODELO` (`claude-haiku-5-5`), razonamiento adaptativo del modelo con esfuerzo `low`,
  `cache_control` en las instrucciones del sistema (las herramientas quedan dentro de esa caché). La fecha y la hora
  van en el último mensaje para no romper la caché. Un rechazo (`refusal`) se trata como falla: el cliente recibe una
  disculpa.
- Gemini: modelos de `GEMINI_MODELOS` en orden; el que falla se deja al final de la fila 10 minutos.
- El detector de urgencias corre antes de la IA y también sobre la transcripción de audios y el texto de las fotos.
  Prefiere equivocarse de más ("¿tienen veneno para pulgas?" lo dispara); se arregla con "Devolver al bot".
- El bot guarda mensajes `sistema` para el panel: "X tomó el chat", "X devolvió el chat", el aviso de urgencia
  (si se pudo avisar al médico de guardia o no) y "No se pudo enviar la respuesta por WhatsApp".
- Cancelar pide folio **y** teléfono (para que nadie cancele citas ajenas adivinando folios).
- La confirmación de una cita agendada por **llamada** solo se manda por WhatsApp si ese teléfono escribió en las
  últimas 24 h; si no, la recepcionista dicta el folio (Meta no deja mandar texto libre y el bot no inicia pláticas).
- Probar (`/admin/probar`) funciona aunque `bot_activo=false` (es una prueba; nadie de fuera recibe nada) y no avisa al
  médico de guardia. Si la prueba quedó en `URGENCIA` o `HUMANO`, responde un texto entre paréntesis que lo explica.
- Los recordatorios no se mandan si el negocio tiene `bot_activo=false`. Si no se puede (ventana cerrada sin
  plantilla), se anota una sola vez en el registro.
- Variables de la plantilla de recordatorio (si algún día se aprueba): {{1}} dueño, {{2}} mascota, {{3}} día,
  {{4}} hora, {{5}} negocio; idioma `WHATSAPP_PLANTILLA_IDIOMA` (default `es_MX`).
- Variables extra opcionales (no están en el contrato): `WHATSAPP_PLANTILLA_IDIOMA` y `CORS_RED_LOCAL` (abrir el panel
  desde otro aparato de la red local, como en CocinaEnOrden).

## Pendiente

- Probar con Supabase real (las migraciones de A) y con Meta, Gemini y Claude reales: nada de eso se pudo en la Fase 1.
  Revisar en especial que PostgREST devuelva la fila de `agendar_cita` y que el texto del error traiga el código.
- Confirmar en Google AI Studio que los nombres de `GEMINI_MODELOS` existen.
- El webhook no maneja plantillas aprobadas por Meta para confirmar citas de llamadas (fuera del demo).
- Las fotos no se analizan (a propósito: el bot dice que no puede verlas).

## Cambios que propongo al contrato

1. **Confirmación por WhatsApp de citas hechas por llamada (6.1 / regla 6).** Con la Cloud API no se puede mandar texto
   libre a un número que no escribió en 24 h. Propongo escribir en el contrato que en la llamada solo se confirma por
   WhatsApp si hay ventana abierta (o agregar una plantilla de confirmación aprobada cuando haya cliente).
2. **`/admin/probar`:** documentar que `accion` puede ser `TRANSFERIR` (urgencia) además de `SEGUIR`, que funciona con
   `bot_activo=false` y qué responde si la prueba está en `URGENCIA`/`HUMANO`. No hay forma de cerrar una prueba
   (`CERRADA`): proponer `POST /admin/probar/{id}/terminar` o quitar `CERRADA` para pruebas.
3. **`uso_ia`:** aclarar si `tokens_entrada` incluye lo leído de caché (yo no lo incluyo) o agregar
   `tokens_escritura_cache` para Claude.
4. **Mensajes `sistema`:** el panel (C) debería mostrarlos como avisos (tomar/soltar, urgencia, envío fallido).
5. **Recordatorios con `bot_activo=false`:** decir explícitamente si se mandan o no (yo no los mando).
6. **`whatsapp_cuentas`:** un índice único por `negocio_id` (hoy un negocio podría tener dos cuentas; tomo la activa).
7. **Errores de validación (422):** el contrato no los menciona; los devuelvo como `{"detail": "Faltan datos o no son
   válidos"}` para respetar el formato de la sección 2.
8. **Variables:** agregar `WHATSAPP_PLANTILLA_IDIOMA` y `CORS_RED_LOCAL` a la sección 4, y el orden de variables de la
   plantilla de recordatorio.

## Fase 2: integración con llaves reales (30/11/2026)

- Supabase real (llaves nuevas `sb_publishable_…` / `sb_secret_…`) y Gemini en un proyecto de nivel gratuito: funcionan.
- **Probado en el panel (`/probar`):** precio y horario correctos; agendó una cita real (folio C-0001, vacunación,
  martes 1/12 11:00) después de pedir confirmación.
- **Arreglo 1, `ia/gemini.py`:** `gemini-3.8-flash` (gratis) a veces tarda ~30 s en contestar 503 "high demand". Ahora
  cada petición a Gemini tiene un límite de 12 s (`LIMITE_POR_PETICION_MS`) y pasa al siguiente modelo
  (`gemini-3.5-flash-lite`, que contesta en ~1 s). El modelo que falló se salta 10 min, como ya hacía.
- **Arreglo 2, `datos.py`:** `CODIGOS_AGENDA` ya reconoce `CONVERSACION_NO_EXISTE` (error extra de la base).
- Pruebas: 156 pasan después de los dos arreglos.
- Pendiente de rendimiento: cada mensaje hace ~9 consultas a Supabase antes de llamar a la IA (~1.8 s). Se puede
  bajar guardando en memoria negocio, servicios y preguntas por unos segundos.

## Fase 2: llamadas con Gemini Live (30/11/2026)

Jesús eligió la voz **Sulafat** de Gemini y pasar las llamadas a **Gemini Live** (un solo modelo oye, piensa y habla).
El backend sigue mandando: instrucciones, herramientas, agenda, urgencias y lo que se guarda.

- Rutas nuevas en `api/v1/interno.py` (CONTRATOS.md 5.2.1): `/live`, `/live/mensaje`, `/live/herramienta`, `/live/uso`.
- `services/llamadas.py`: `preparar_live` (instrucciones del canal llamada + `ESTILO_LIVE` + fecha), `mensaje_live`
  (guarda lo dicho y corre el detector fijo de urgencias), `herramienta_live` (ejecuta la herramienta y dice
  SEGUIR/TRANSFERIR/COLGAR; si la urgencia ya estaba registrada no crea otra ni repite la indicación), `uso_live`.
- Pruebas nuevas: `tests/test_llamadas_live.py` (11). Total: **167 pasan**.

## Fase 2: WhatsApp real con el número de prueba de Meta (30/11/2026)

**Meta:** una app con el caso de uso WhatsApp en modo desarrollo y el número de prueba gratis, ligado al negocio demo en
`whatsapp_cuentas`. Los identificadores y el token de la cuenta no van en esta copia pública.

- **Webhook:** campo `messages`, por un túnel https. Los avisos llegan firmados (`X-Hub-Signature-256`) y se revisan.
- **Meta cambió sus cuentas en 2026:** ahora hay "WhatsApp account" (el número) y "Messaging account"
  (plantillas y pagos). `subscribed_apps` y `phone_numbers` solo funcionan con la **Messaging
  account**; el usuario del sistema necesita tenerla asignada.
- **El número de prueba nació "PENDING"** y Meta contestaba `133010 Account not registered`. Se registró con
  `POST /{phone_number_id}/register` y un PIN de 6 dígitos (quedó en `.env` como `WHATSAPP_PIN`, fuera del contrato;
  solo sirve para volver a registrar el número). Ahora está `CONNECTED`.
- `WHATSAPP_API_VERSION=v25.0` (la que muestra la app).
- **Probado:** un WhatsApp desde el celular llegó, Lucía contestó y la plática quedó en Supabase.
- **Velocidad:** la primera respuesta tardó 14 s porque `gemini-3.8-flash` (gratis) se quedó sin contestar 12 s
  (504) y luego `gemini-3.5-flash-lite` contestó en 0.8 s. Además, el gratis de 3.8-flash es de solo 20 peticiones al
  día. En `.env` quedó `GEMINI_MODELOS=gemini-3.5-flash-lite,gemini-3.8-flash` (el rápido primero).

## Fase 2: cambios aprobados al contrato (CONTRATOS.md 8.2, 30/11/2026)

- `POST /api/v1/admin/probar/{id}/terminar` (`services/prueba.py: terminar`): cierra la prueba (`CERRADA`) y cancela
  sus citas `prueba` AGENDADA → `{"ok": true, "citas_canceladas": n}`. 400 si no es prueba, 404 si no existe.
- `services/horarios.py`: cada día acepta un rango o una lista de rangos (descanso). `rangos_crudos` ordena, junta los
  que se enciman e ignora lo inválido; los horarios libres no cruzan el descanso; `describir_horario` dice
  "de 09:00 a 14:00 y de 16:00 a 20:00".
- Pruebas nuevas: 11 (horario con descanso y terminar prueba). Total: **178 pasan**.
