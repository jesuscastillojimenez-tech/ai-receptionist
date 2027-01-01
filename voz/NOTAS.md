# Voz: página de llamada (subagente D, Fase 1)

Servicio FastAPI en `http://localhost:8001`. La página `/llamada` deja hablar con la recepcionista como si fuera una
llamada. Whisper escucha y Kokoro habla, los dos en la laptop. Todo lo que "piensa" la recepcionista lo hace el backend
por la API interna (CONTRATOS 5.2). La voz no toca Supabase ni la IA.

## Qué hay en la carpeta

| Archivo | Para qué |
| --- | --- |
| `app/main.py` | El servicio: página, API página↔servidor, puente con el backend y registro de tiempos |
| `app/backend.py` | Cliente de la API interna del backend (`X-Clave-Interna`, rutas y cuerpos de 5.2) |
| `app/motores.py` | Whisper (faster-whisper) y Kokoro (kokoro-onnx). Se cargan una sola vez al arrancar |
| `app/texto_voz.py` | Limpia el texto antes de decirlo (emojis, markdown, viñetas, horas, teléfonos, precios, folios) |
| `app/config.py` | Lee `voz/.env` (sección 4). Sin negocio ni clave por defecto |
| `app/estatico/` | La página: `llamada.html`, `llamada.css`, `llamada.js` (sin framework) |
| `descargar_modelos.py` | Baja los modelos aprobados a `voz/modelos/` si faltan |
| `probar_ida_y_vuelta.py` | Kokoro dice 3 frases, Whisper las transcribe; imprime lo esperado contra lo entendido y los tiempos |
| `backend_simulado.py` | Backend de mentiras (solo 5.2) para probar la página sin el backend real |
| `pruebas/` | `pytest` sin red y sin modelos reales |

## Cómo se instala

Desde la carpeta `voz` (PowerShell):

```
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python descargar_modelos.py
copy .env.example .env
```

Luego abre `voz\.env` y llena `CLAVE_INTERNA` (la misma que en `backend\.env`) y `NEGOCIO_ID`
(`00000000-0000-4000-8000-000000000001` para el negocio demo). `descargar_modelos.py` baja unos 800 MB:
Whisper `small` (Systran/faster-whisper-small, 461 MB) y Kokoro v1.0 (`kokoro-v1.0.onnx` 310 MB y `voices-v1.0.bin`
27 MB). Si ya están, no baja nada.

## Cómo se corre

```
.venv\Scripts\python -m uvicorn app.main:crear_app --factory --port 8001
```

Abre `http://localhost:8001/llamada` en Chrome o Edge. Al arrancar, los modelos tardan unos 10 s en cargar; mientras,
la página dice "Preparando la voz…" y el botón está apagado.

**Sin el backend real** (para ver la página funcionando), en otra terminal:

```
.venv\Scripts\python -m uvicorn backend_simulado:app --port 8010
```

y en `voz\.env` pon `BACKEND_URL=http://localhost:8010`. Contesta fijo: "veneno", "convulsiona" o "no respira" →
TRANSFERIR; "adiós", "es todo" o "nada más" → COLGAR; lo demás → SEGUIR.

**Pruebas:** `.venv\Scripts\python -m pytest -q -p no:cacheprovider`

**Ida y vuelta con los modelos reales:** `.venv\Scripts\python probar_ida_y_vuelta.py`

### Abrirla desde un celular

El micrófono del navegador solo funciona en `localhost` o en `https`. Para el celular hace falta un túnel https gratis
hacia el puerto 8001 (no instalé ninguno):

- **Cloudflare (sin cuenta):** instala `cloudflared` y corre `cloudflared tunnel --url http://localhost:8001`. Te da
  una dirección `https://algo.trycloudflare.com`; ábrela en el celular agregando `/llamada`. Cambia cada vez.
- **ngrok:** `ngrok http 8001`. Ojo: en el plan gratis el dominio fijo ya se usa para el webhook del backend; revisa si
  tu plan deja abrir un segundo túnel. ngrok gratis muestra primero un aviso: toca "Visit Site".

Quien tenga la dirección puede "llamar" mientras el túnel esté abierto: ciérralo (Ctrl+C) al terminar la demostración.

## API página ↔ servidor (la decidí yo; el backend no la ve)

| Método y ruta | Qué hace |
| --- | --- |
| `GET /llamada` | La página |
| `GET /api/estado` | `{"listo", "cargando", "error", "faltan", "whisper", "kokoro"}` |
| `POST /api/llamadas` | Llama a `POST /api/v1/interno/llamadas` con `{"negocio_id": NEGOCIO_ID}` y devuelve el saludo con audio |
| `POST /api/llamadas/{id}/turno` | Multipart `audio` (WAV 16 kHz que arma la página) o campo `texto`. Transcribe, llama a `…/turno` y devuelve la respuesta con audio |
| `POST /api/llamadas/{id}/terminar` | Llama a `…/terminar` y devuelve `{"resumen", "duracion_segundos", "tiempos"}` |

Iniciar y turno contestan en **NDJSON** (una línea JSON por evento) para que la página empiece a hablar con la primera
frase mientras Kokoro todavía prepara las demás:

1. `{"tipo": "llamada", "conversacion_id", "saludo", "negocio"}` o
   `{"tipo": "respuesta", "texto_usuario", "respuesta", "accion", "telefono_transferencia", "aviso"}`;
2. `{"tipo": "audio", "indice", "texto", "audio_wav_base64"}`, una por frase;
3. `{"tipo": "fin", "tiempos": {"audio_ms", "transcribir_ms", "backend_ms", "sintetizar_ms", "primer_audio_ms", "total_ms", "respuesta_audio_ms"}}`.

Los errores al iniciar son JSON normal `{"detail": "...", "audio_wav_base64": "..."}` con su código (404 negocio no
existe, 409 recepcionista apagada, 503 backend caído o falta configuración, 502 clave equivocada).

Errores en un turno (la persona oye una frase amable, nunca un silencio):

| Qué pasó | Qué dice | Acción |
| --- | --- | --- |
| Backend caído, lento (45 s) o error 5xx/401 | "Perdón, tuve un problema, ¿me lo repite?" | SEGUIR (a la 3.ª seguida: se despide y COLGAR) |
| 409 (la llamada ya terminó) | "Esta llamada ya terminó. Gracias por llamar." | COLGAR |
| 404 (no existe la conversación) | "No encuentro esta llamada. Por favor vuelva a marcar." | COLGAR |
| Whisper no oyó nada | Nada la 1.ª vez; la 2.ª: "Perdón, no le escuché bien, ¿me lo repite?" | SEGUIR, sin llamar al backend |
| Kokoro falla | La página lo dice con la voz del navegador | — |

Cada paso se registra en la consola y en `voz/registros/latencias.csv` (fecha, llamada, paso, ms de cada etapa, acción),
listo para medir las 30 llamadas de la Fase 3. La página también muestra los tiempos bajo cada respuesta
(`/llamada?tiempos=0` los oculta).

## Qué probé (resultados reales, 29/11/2026, en la laptop)

**`pytest`:** `57 passed in 1.51s`. Cubre: iniciar (manda `negocio_id` y `X-Clave-Interna` correctos), sin negocio
configurado, clave equivocada, backend caído, 404 y 409 al iniciar; turno normal (Whisper, backend y voz por frases),
TRANSFERIR (con teléfono, y cierra la llamada), COLGAR, acción desconocida, backend caído (y a la 3.ª cuelga), 500,
409 y 404 en el turno; sin voz, Whisper falla, audio inválido, id inválido; terminar (dos veces) y terminar con backend
caído; limpieza del texto (emojis, markdown, viñetas, ligas, horas, teléfonos, precios, folios, abreviaturas); página
`/llamada` 200; CSV de tiempos; `localhost` → `127.0.0.1`; filtro de frases inventadas por Whisper.

**`probar_ida_y_vuelta.py`** (Whisper `small` en CPU int8, 8 hilos; Kokoro `ef_dora`, `es-419`):

| Frase | Lo que entendió Whisper | Parecido | Kokoro | Whisper |
| --- | --- | --- | --- | --- |
| Quiero una cita para vacunar a mi perro mañana a las diez. | Quiero una cita para vacunar a mi perro mañana a las 10. | 92 % | 1973 ms | 2385 ms |
| ¿Cuánto cuesta la consulta general para un gato? | ¿Cuánto cuesta la consulta general para un gato? | 100 % | 1998 ms | 2361 ms |
| Mi perro se comió veneno para ratas, ¿qué hago? | Mi perro se comió veneno para ratas que hago. | 100 % | 1751 ms | 2280 ms |

Promedio 97 %. Cargar Kokoro 3.3 s, Whisper 5.4 s. (El 92 % es solo "diez" contra "10".) Los audios quedan en
`voz/registros/ida_y_vuelta/`.

**Servicio real + `backend_simulado`** (modelos reales, audios de arriba mandados como si fueran del micrófono):

| Paso | Oír | Backend | Primera voz lista | Total |
| --- | --- | --- | --- | --- |
| Saludo | — | 133 ms | 1.6 s | 5.3 s (7.6 s de audio) |
| "Quiero una cita…" → SEGUIR | 2.9 s | 44 ms | 3.7 s | 7.7 s |
| "¿Cuánto cuesta…?" → SEGUIR | 2.4 s | 35 ms | 3.2 s | 6.8 s |
| "…veneno para ratas…" → TRANSFERIR (5598765432) | 2.7 s | 35 ms | 3.9 s | 7.8 s |
| Terminar | — | 28 ms | — | resumen OK |

"Primera voz lista" es lo que espera la persona después de que el navegador detecta que dejó de hablar (más ~0.9 s de
silencio para saber que terminó). Con la IA real hay que sumar lo que tarde el backend.

**Página en el navegador del app de Claude** (vista de celular 375×812), con un micrófono simulado que reproducía esos
audios: suena el saludo, la detección de voz empieza a grabar, corta tras el silencio, aparecen las burbujas con los
tiempos, "Escuchando… / Pensando… / Hablando…", la urgencia muestra en grande "Pasando la llamada al médico de guardia"
con 55 9876 5432, cuelga sola y muestra el resumen; el cronómetro se detiene. **No la probé con un micrófono y una voz
reales**: eso queda para Jesús.

## Lo que encontré en la laptop (importante)

1. **Windows bloquea algunas versiones de ctranslate2.** El "Control inteligente de aplicaciones" (Smart App Control)
   bloqueó la DLL de ctranslate2 4.9.1 y la de 4.7.1 ("Una directiva de Control de aplicaciones bloqueó este
   archivo"). 4.9.0 y 4.8.5 sí cargan, por eso `requirements.txt` fija 4.9.0. No hay que apagar esa protección; si un
   día bloquea 4.9.0, prueba `pip install ctranslate2==4.8.5`.
2. **Whisper usa la RTX 3050 (desde el 29/11/2026, aprobado por Jesús).** Se instaló `requirements-gpu.txt`
   (cuBLAS 12.9 y cuDNN 9.28 por pip; ~1.9 GB en disco) y `preparar_dlls_nvidia()` en `app/motores.py` agrega sus
   carpetas `bin` antes de cargar Whisper. Resultado real con `probar_ida_y_vuelta.py`: Whisper en `cuda (float16)`
   tarda **276–342 ms por frase** (antes 2.3–2.4 s en el procesador), mismo 97 % de parecido. La primera carga después
   de instalar tardó 49 s (la tarjeta prepara sus rutinas); las siguientes, 2.3 s. Con `WHISPER_DISPOSITIVO=auto`, si
   algún día falla la tarjeta, se pasa solo al procesador (int8). Ahora lo más lento es Kokoro (~1.7–2.1 s por frase,
   en el procesador).
3. **Kokoro en la tarjeta con DirectML no sirve:** probé `onnxruntime-directml` 1.24.4 y falla en un nodo
   `ConvTranspose` del modelo ("El parámetro no es correcto"). Regresé a `onnxruntime` normal (CPU).
4. **espeak-ng y la "ú" de "Jesús".** espeak-ng no encuentra sus datos si la ruta tiene acentos. `app/motores.py` le
   pasa la ruta corta de Windows (8.3, solo ASCII). Sin eso, Kokoro no habla.
5. **"localhost" es lento en Windows:** cada llamada nueva tardaba 352 ms contra 24 ms con `127.0.0.1` (intenta IPv6
   primero y uvicorn solo escucha en IPv4). El cliente del backend cambia `localhost` por `127.0.0.1` solo.
6. **Español de México:** Kokoro usa el idioma `es-419` de espeak (seseo: "cita" con s, no con z).

## Pendiente

- Probar con la voz de Jesús, con un micrófono real, en la laptop y en el celular por túnel.
- Kokoro en la tarjeta: probar `onnxruntime-gpu` (CUDA) en lugar de DirectML. Es otra descarga grande: pedir
  aprobación antes.
- Interrumpir a la recepcionista mientras habla (ahora es semidúplex, como se pidió).
- La detección de voz es por energía (`VAD` al inicio de `llamada.js`). Con mucho ruido puede cortar tarde o temprano:
  se ajusta ahí. Si no alcanza, usar Silero VAD en el navegador.
- Integración con el backend real (Fase 2).

## Cambios que propongo al contrato

1. **Sección 4, `BACKEND_URL`:** poner de ejemplo `http://127.0.0.1:8000` en lugar de `localhost`. Desde Python, en
   esta laptop, cada petición a `localhost` pierde ~0.3 s (más de 2 s con un cliente síncrono). La voz ya lo corrige
   sola; lo anoto para cualquier otro programa en Python que llame al backend.
2. **Sección 5.2, turno:** decir que `texto` nunca llega vacío (la voz no manda turnos sin voz) y fijar un tiempo
   máximo de respuesta del backend. La voz espera hasta 45 s y luego dice "Perdón, tuve un problema"; sugiero que el
   backend conteste en menos de 15 s.
3. **Sección 5.2, `respuesta`:** pedir que las horas, precios y teléfonos vengan ya en palabras ("a las diez y
   media", "cuatrocientos cincuenta pesos"), como dice el prompt de voz. La voz convierte "10:30", "$450" y los
   teléfonos de 10 dígitos por seguridad, pero solo con reglas fijas.

## Fase 2: llamada con el backend y Gemini reales (30/11/2026)

Audios de `registros/ida_y_vuelta/` mandados a `/api/llamadas/{id}/turno` (voz 8001 → backend 8000 → Gemini):

| Paso | Whisper (GPU) | Backend + Gemini | Primera voz lista | Kokoro total |
| --- | --- | --- | --- | --- |
| Saludo | — | 0.95 s | 2.7 s | 5.7 s (7.6 s de audio) |
| "¿Cuánto cuesta la consulta…?" → SEGUIR | 0.66 s | 2.8 s | **13.7 s** | 11.9 s (6.1 s de audio) |
| "…veneno para ratas…" → TRANSFERIR 5500000001 | 0.52 s | 1.8 s | 3.6 s | 11.1 s (16.6 s de audio) |

Respuestas correctas ("cuatrocientos cincuenta pesos"; la urgencia pasa al médico de guardia; resumen OK).
**Cuello de botella: Kokoro en el procesador.** Fuera del servidor tarda 2.2–3.8 s por frase corta; dentro, hasta
~10 s la primera frase. Siguiente paso propuesto: Kokoro en la RTX 3050 con `onnxruntime-gpu` (pide aprobación por la
descarga).

## Fase 2: llamadas con Gemini Live (30/11/2026)

**Cómo funciona:** `/llamada` abre un WebSocket a `/api/live` (`app/live.py`). El micrófono va en tiempo real (PCM 16 kHz)
a Gemini Live (`gemini-3.8-live`, voz `Sulafat`) y su voz regresa en pedacitos (PCM 24 kHz) que la página reproduce al
llegar. Las herramientas las ejecuta el backend (CONTRATOS.md 5.2.1). Si la persona habla fuerte mientras Lucía habla,
la interrumpe; el eco bajo se manda como silencio (`?interrumpir=0` lo apaga). Whisper + Kokoro quedan de respaldo:
si Live no conecta, la página pasa sola a `/llamada?modo=local`.

- Variables nuevas en `.env`: `MODO_LLAMADA`, `GEMINI_API_KEY`, `LIVE_MODELO`, `LIVE_VOZ`.
- `requirements.txt`: `google-genai==2.31.0` (la misma del backend).
- El saludo con la voz de Gemini se guarda en `registros/saludos_live/` la primera vez; desde la segunda llamada suena al
  instante mientras Gemini se conecta.
- Gemini avisa "fin de turno" también al pedir una herramienta: el puente no cuelga hasta que Lucía habló después de
  TRANSFERIR/COLGAR (o 15 s como máximo; 3 s si ya se había despedido antes de `terminar_llamada`).

**Medido en la laptop** (llamadas automáticas con frases grabadas mandadas en tiempo real):

| Paso | Antes (Whisper + Gemini + Kokoro) | Gemini Live |
| --- | --- | --- |
| Saludo | 2.7 s | 4.9 s la primera vez; **0.6 s** con el saludo guardado |
| Respuesta normal (precio) | 3.6 a 13.7 s | **1.3 a 1.8 s** después de que la persona terminó |
| Herramienta (ver horarios / agendar) | — | 1.1 s / 1.5 s en el backend |
| Urgencia (veneno) → TRANSFERIR | 3.6 s | 3.2 s y dice la indicación completa con la dirección |

Costo medido de una llamada de ~1.5 min con cita: entrada 20,014 tokens de texto + 4,710 de audio, salida 793 de
audio = **~$0.039 USD si fuera de pago** (en el nivel gratuito, $0). Lo que más pesa son las instrucciones, que Gemini
cobra en cada turno.

Pruebas nuevas: `pruebas/test_live.py` (9, con un Gemini falso). Total: **66 pasan**.

**Prueba con micrófono real (30/11/2026, 1 min 48 s, con cita C-0003): salió bien.**

- Saludo guardado: 1.2 s. Respuestas normales: 1.3 a 1.9 s.
- Cuando usa una herramienta (ver horarios, agendar, colgar): 3.5 a 3.8 s, porque Gemini pide la herramienta antes de
  decir "Permítame, reviso la agenda". La herramienta tarda 1.0 a 1.4 s en el backend.
- Costo: entrada 32,532 tokens de texto + 11,572 de audio, salida 1,431 de audio = ~$0.076 USD si fuera de pago.

Mejora posible: que diga una frase corta antes de la herramienta para que no se sienta el silencio de ~3.5 s.
