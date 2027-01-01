// Página de llamada: micrófono con detección de voz, envío de cada frase al servidor y reproducción de la respuesta.
// Semidúplex: mientras la recepcionista habla (o piensa) no se escucha el micrófono.
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const ui = {
    negocio: $("negocio"),
    asistente: $("asistente"),
    estado: $("estado"),
    estadoTexto: $("estado-texto"),
    cronometro: $("cronometro"),
    aviso: $("aviso"),
    platica: $("platica"),
    vacio: $("vacio"),
    resumen: $("resumen"),
    resumenTexto: $("resumen-texto"),
    nivel: $("nivel"),
    boton: $("boton"),
    transferencia: $("transferencia"),
    transferenciaTelefono: $("transferencia-telefono"),
    transferenciaCerrar: $("transferencia-cerrar"),
  };

  // Detección de voz por energía, con piso de ruido que se adapta.
  const VAD = {
    umbralMinimo: 0.012,   // RMS mínimo para considerar que alguien habla
    factorRuido: 3.0,      // o 3 veces el ruido de fondo, lo que sea mayor
    msParaEmpezar: 90,     // tanto tiempo arriba del umbral para empezar a grabar
    silencioMs: 900,       // tanto silencio corta la frase (0.8 a 1 s)
    prerollMs: 350,        // se guarda un poco antes de la voz para no comer la primera sílaba
    maxFraseMs: 20000,     // una frase muy larga se manda de todos modos
    minVozMs: 300,         // menos voz que esto es tos, golpe o ruido: se ignora
    pausaTrasHablarMs: 350 // después de hablar, espera para no oír el eco de su propia voz
  };
  const FRECUENCIA_ENVIO = 16000;
  const MOSTRAR_TIEMPOS = new URLSearchParams(location.search).get("tiempos") !== "0";
  const FASES = {
    cargando: "Preparando la voz…",
    lista: "Lista para llamar",
    conectando: "Llamando…",
    escuchando: "Escuchando…",
    oyendo: "Escuchando…",
    pensando: "Pensando…",
    hablando: "Hablando…",
    terminada: "Llamada terminada",
    error: "Sin voz",
  };

  let ctx = null;
  let micStream = null;
  let fuenteMic = null;
  let nodoCaptura = null;
  let nodoSilencio = null;
  let candadoPantalla = null;
  let control = null;
  let llamadaActiva = false;
  let colgando = false;
  let conversacionId = null;
  let escuchando = false;
  let finAudio = 0;
  const fuentes = new Set();
  let reloj = null;
  let inicioLlamada = 0;

  // estado de la detección de voz
  let ruido = 0.004;
  let grabando = false;
  let msArriba = 0;
  let preroll = [];
  let prerollMs = 0;
  let trozos = [];
  let msFrase = 0;
  let msVoz = 0;
  let msSilencio = 0;

  // ------------------------------------------------------------------------------------------ interfaz

  function ponerFase(fase, texto) {
    ui.estado.dataset.fase = fase;
    ui.estadoTexto.textContent = texto || FASES[fase] || fase;
  }

  function mostrarAviso(texto) {
    ui.aviso.textContent = texto;
    ui.aviso.hidden = !texto;
  }

  function botonModo(modo) {
    ui.boton.classList.toggle("llamar", modo !== "colgar");
    ui.boton.classList.toggle("colgar", modo === "colgar");
    ui.boton.textContent = modo === "colgar" ? "Colgar" : "Llamar";
  }

  function bajarPlatica() {
    ui.platica.scrollTop = ui.platica.scrollHeight;
  }

  function agregarBurbuja(quien, texto, clase) {
    ui.vacio.hidden = true;
    const fila = document.createElement("div");
    fila.className = `fila ${quien}`;
    const nombre = document.createElement("div");
    nombre.className = "quien";
    nombre.textContent = quien === "persona" ? "Usted" : (ui.negocio.dataset.asistente || "Recepcionista");
    const burbuja = document.createElement("div");
    burbuja.className = "burbuja" + (clase ? ` ${clase}` : "");
    burbuja.textContent = texto;
    fila.append(nombre, burbuja);
    ui.platica.append(fila);
    bajarPlatica();
    return fila;
  }

  function segundos(ms) {
    return `${(ms / 1000).toFixed(1)} s`;
  }

  function ponerTiempos(fila, tiempos, percibidoMs) {
    if (!MOSTRAR_TIEMPOS || !fila || !tiempos) return;
    const partes = [];
    if (tiempos.transcribir_ms != null) partes.push(`oír ${segundos(tiempos.transcribir_ms)}`);
    if (tiempos.backend_ms != null) partes.push(`pensar ${segundos(tiempos.backend_ms)}`);
    if (tiempos.sintetizar_ms) partes.push(`voz ${segundos(tiempos.sintetizar_ms)}`);
    if (percibidoMs != null) partes.push(`empezó a hablar a los ${segundos(percibidoMs)}`);
    if (!partes.length) return;
    const p = document.createElement("div");
    p.className = "tiempos";
    p.textContent = partes.join(" · ");
    fila.append(p);
    bajarPlatica();
  }

  function formatoTelefono(t) {
    const d = String(t || "").replace(/\D/g, "");
    return d.length === 10 ? `${d.slice(0, 2)} ${d.slice(2, 6)} ${d.slice(6)}` : (t || "");
  }

  function arrancarCronometro() {
    inicioLlamada = Date.now();
    ui.cronometro.textContent = "00:00";
    clearInterval(reloj);
    reloj = setInterval(() => {
      const s = Math.floor((Date.now() - inicioLlamada) / 1000);
      ui.cronometro.textContent = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
    }, 500);
  }

  function pararCronometro() {
    clearInterval(reloj);
    reloj = null;
  }

  const dormir = (ms) => new Promise((r) => setTimeout(r, ms));

  // ------------------------------------------------------------------------------------------- audio

  function base64AArreglo(b64) {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return bytes.buffer;
  }

  async function reproducir(b64) {
    if (!ctx || !b64) return;
    let buffer;
    try {
      buffer = await ctx.decodeAudioData(base64AArreglo(b64));
    } catch (e) {
      console.warn("No se pudo decodificar el audio", e);
      return;
    }
    if (!ctx) return;
    const fuente = ctx.createBufferSource();
    fuente.buffer = buffer;
    fuente.connect(ctx.destination);
    const inicio = Math.max(ctx.currentTime + 0.03, finAudio);
    fuente.start(inicio);
    finAudio = inicio + buffer.duration;
    fuentes.add(fuente);
    fuente.onended = () => fuentes.delete(fuente);
  }

  async function esperarFinDeAudio() {
    while (ctx && llamadaActiva && !colgando && ctx.currentTime < finAudio) {
      await dormir(Math.min(200, (finAudio - ctx.currentTime) * 1000 + 30));
    }
  }

  function callarAudio() {
    for (const f of fuentes) {
      try { f.stop(); } catch (_) { /* ya terminó */ }
    }
    fuentes.clear();
    finAudio = 0;
    if ("speechSynthesis" in window) speechSynthesis.cancel();
  }

  function decirConNavegador(texto) {
    // Solo si Kokoro no mandó audio: la voz del navegador, para no dejar a la persona en silencio.
    return new Promise((listo) => {
      if (!("speechSynthesis" in window) || !texto) return listo();
      const u = new SpeechSynthesisUtterance(texto);
      u.lang = "es-MX";
      u.onend = u.onerror = () => listo();
      speechSynthesis.speak(u);
    });
  }

  function unir(trozosAudio) {
    let n = 0;
    for (const t of trozosAudio) n += t.length;
    const salida = new Float32Array(n);
    let o = 0;
    for (const t of trozosAudio) { salida.set(t, o); o += t.length; }
    return salida;
  }

  function reducir(muestras, de, a) {
    if (de === a) return muestras;
    const razon = de / a;
    const n = Math.floor(muestras.length / razon);
    const salida = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const ini = Math.floor(i * razon);
      const fin = Math.min(muestras.length, Math.max(ini + 1, Math.floor((i + 1) * razon)));
      let suma = 0;
      for (let j = ini; j < fin; j++) suma += muestras[j];
      salida[i] = suma / (fin - ini);
    }
    return salida;
  }

  function codificarWav(muestras, frecuencia) {
    const buffer = new ArrayBuffer(44 + muestras.length * 2);
    const v = new DataView(buffer);
    const texto = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
    texto(0, "RIFF");
    v.setUint32(4, 36 + muestras.length * 2, true);
    texto(8, "WAVE");
    texto(12, "fmt ");
    v.setUint32(16, 16, true);
    v.setUint16(20, 1, true);
    v.setUint16(22, 1, true);
    v.setUint32(24, frecuencia, true);
    v.setUint32(28, frecuencia * 2, true);
    v.setUint16(32, 2, true);
    v.setUint16(34, 16, true);
    texto(36, "data");
    v.setUint32(40, muestras.length * 2, true);
    let o = 44;
    for (let i = 0; i < muestras.length; i++, o += 2) {
      const s = Math.max(-1, Math.min(1, muestras[i]));
      v.setInt16(o, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
    return buffer;
  }

  // --------------------------------------------------------------------------------- micrófono y VAD

  const CODIGO_CAPTURA = `
    class Captura extends AudioWorkletProcessor {
      constructor() { super(); this.buf = new Float32Array(1024); this.n = 0; }
      process(entradas) {
        const canal = entradas[0] && entradas[0][0];
        if (canal) {
          for (let i = 0; i < canal.length; i++) {
            this.buf[this.n++] = canal[i];
            if (this.n === this.buf.length) { this.port.postMessage(this.buf.slice(0)); this.n = 0; }
          }
        }
        return true;
      }
    }
    registerProcessor("captura", Captura);
  `;

  async function prepararCaptura() {
    fuenteMic = ctx.createMediaStreamSource(micStream);
    nodoSilencio = ctx.createGain();
    nodoSilencio.gain.value = 0;
    nodoSilencio.connect(ctx.destination);
    if (ctx.audioWorklet && window.AudioWorkletNode) {
      const url = URL.createObjectURL(new Blob([CODIGO_CAPTURA], { type: "application/javascript" }));
      try {
        await ctx.audioWorklet.addModule(url);
        nodoCaptura = new AudioWorkletNode(ctx, "captura");
        nodoCaptura.port.onmessage = (e) => alRecibir(e.data);
      } finally {
        URL.revokeObjectURL(url);
      }
    } else {
      nodoCaptura = ctx.createScriptProcessor(1024, 1, 1);
      nodoCaptura.onaudioprocess = (e) => alRecibir(e.inputBuffer.getChannelData(0).slice(0));
    }
    fuenteMic.connect(nodoCaptura);
    nodoCaptura.connect(nodoSilencio);
  }

  function reiniciarDeteccion() {
    grabando = false;
    msArriba = 0;
    preroll = [];
    prerollMs = 0;
    trozos = [];
    msFrase = msVoz = msSilencio = 0;
  }

  function alRecibir(cuadro) {
    if (!ctx) return;
    let suma = 0;
    for (let i = 0; i < cuadro.length; i++) suma += cuadro[i] * cuadro[i];
    const rms = Math.sqrt(suma / cuadro.length);
    ui.nivel.style.width = escuchando ? `${Math.min(100, Math.round(Math.sqrt(rms / 0.2) * 100))}%` : "0%";
    if (!escuchando) return;

    const ms = (cuadro.length / ctx.sampleRate) * 1000;
    const umbral = Math.max(VAD.umbralMinimo, ruido * VAD.factorRuido);
    if (!grabando) {
      preroll.push(cuadro);
      prerollMs += ms;
      while (prerollMs > VAD.prerollMs && preroll.length > 1) {
        prerollMs -= (preroll.shift().length / ctx.sampleRate) * 1000;
      }
      if (rms > umbral) {
        msArriba += ms;
        if (msArriba >= VAD.msParaEmpezar) {
          grabando = true;
          trozos = preroll;
          msFrase = prerollMs;
          msVoz = msArriba;
          msSilencio = 0;
          preroll = [];
          prerollMs = 0;
          ponerFase("oyendo");
        }
      } else {
        msArriba = 0;
        ruido = Math.min(0.05, ruido * 0.95 + rms * 0.05);
      }
      return;
    }
    trozos.push(cuadro);
    msFrase += ms;
    if (rms > umbral * 0.6) {
      msSilencio = 0;
      msVoz += ms;
    } else {
      msSilencio += ms;
    }
    if (msSilencio >= VAD.silencioMs || msFrase >= VAD.maxFraseMs) terminarFrase();
  }

  function volverAEscuchar(esperaMs) {
    if (!llamadaActiva || colgando) return;
    setTimeout(() => {
      if (!llamadaActiva || colgando) return;
      reiniciarDeteccion();
      escuchando = true;
      ponerFase("escuchando");
    }, esperaMs || 0);
  }

  async function terminarFrase() {
    escuchando = false;
    const datos = trozos;
    const voz = msVoz;
    reiniciarDeteccion();
    if (voz < VAD.minVozMs) {
      volverAEscuchar(0);
      return;
    }
    const wav = codificarWav(reducir(unir(datos), ctx.sampleRate, FRECUENCIA_ENVIO), FRECUENCIA_ENVIO);
    ponerFase("pensando");
    const marcador = agregarBurbuja("persona", "…", "esperando");
    const forma = new FormData();
    forma.append("audio", new Blob([wav], { type: "audio/wav" }), "frase.wav");
    const t0 = performance.now();
    try {
      const r = await fetch(`/api/llamadas/${encodeURIComponent(conversacionId)}/turno`, {
        method: "POST",
        body: forma,
        signal: control.signal,
      });
      await atender(r, t0, marcador);
    } catch (e) {
      if (!llamadaActiva || colgando) return;
      marcador.remove();
      console.error(e);
      mostrarAviso("Se perdió la conexión con el servidor de voz. Siga hablando o cuelgue y vuelva a llamar.");
      volverAEscuchar(0);
    }
  }

  // ------------------------------------------------------------------------------- respuestas del servidor

  async function leerEventos(respuesta, alEvento) {
    const lector = respuesta.body.getReader();
    const decodificador = new TextDecoder();
    let resto = "";
    for (;;) {
      const { value, done } = await lector.read();
      if (done) break;
      resto += decodificador.decode(value, { stream: true });
      let i;
      while ((i = resto.indexOf("\n")) >= 0) {
        const linea = resto.slice(0, i).trim();
        resto = resto.slice(i + 1);
        if (linea) await alEvento(JSON.parse(linea));
      }
    }
    if (resto.trim()) await alEvento(JSON.parse(resto));
  }

  async function atender(r, t0, marcador) {
    if (!r.ok) {
      const e = await r.json().catch(() => ({}));
      if (marcador) marcador.remove();
      mostrarAviso(e.detail || "Hubo un problema con el servidor de voz.");
      if (e.audio_wav_base64) {
        await reproducir(e.audio_wav_base64);
        await esperarFinDeAudio();
      }
      return volverAEscuchar(0);
    }
    let primera = null;
    let fila = null;
    let tiempos = null;
    let percibido = null;
    let huboAudio = false;
    await leerEventos(r, async (ev) => {
      if (!llamadaActiva || colgando) return;
      if (ev.tipo === "llamada" || ev.tipo === "respuesta") {
        primera = ev;
        if (ev.tipo === "llamada") empezoLaLlamada(ev);
        if (marcador) {
          if (ev.texto_usuario) {
            const b = marcador.querySelector(".burbuja");
            b.textContent = ev.texto_usuario;
            b.classList.remove("esperando");
          } else {
            marcador.remove();
          }
        }
        const texto = ev.tipo === "llamada" ? ev.saludo : ev.respuesta;
        if (texto) fila = agregarBurbuja("recepcionista", texto, ev.aviso && ev.aviso !== "sin_voz" ? "problema" : "");
      } else if (ev.tipo === "audio") {
        if (!huboAudio) {
          huboAudio = true;
          percibido = performance.now() - t0;
          ponerFase("hablando");
        }
        await reproducir(ev.audio_wav_base64);
      } else if (ev.tipo === "fin") {
        tiempos = ev.tiempos;
      }
    });
    if (!llamadaActiva || colgando || !primera) return;
    ponerTiempos(fila, tiempos, percibido);
    const texto = primera.tipo === "llamada" ? primera.saludo : primera.respuesta;
    if (!huboAudio && texto) {
      ponerFase("hablando");
      await decirConNavegador(texto);
    }
    await esperarFinDeAudio();
    if (!llamadaActiva || colgando) return;

    const accion = primera.accion || "SEGUIR";
    if (accion === "TRANSFERIR") {
      mostrarTransferencia(primera.telefono_transferencia);
      return colgar();
    }
    if (accion === "COLGAR") return colgar();
    volverAEscuchar(huboAudio || texto ? VAD.pausaTrasHablarMs : 0);
  }

  function empezoLaLlamada(ev) {
    conversacionId = ev.conversacion_id;
    const negocio = ev.negocio || {};
    if (negocio.nombre) {
      ui.negocio.textContent = negocio.nombre;
      document.title = `Llamada · ${negocio.nombre}`;
    }
    if (negocio.nombre_asistente) {
      ui.negocio.dataset.asistente = negocio.nombre_asistente;
      ui.asistente.textContent = `Le atiende ${negocio.nombre_asistente}, asistente virtual`;
    }
    arrancarCronometro();
  }

  function mostrarTransferencia(telefono) {
    const visible = formatoTelefono(telefono);
    ui.transferenciaTelefono.textContent = visible || "Sin número de guardia";
    ui.transferenciaTelefono.href = telefono ? `tel:${String(telefono).replace(/\D/g, "")}` : "#";
    ui.transferencia.hidden = false;
  }

  // ----------------------------------------------------------------------------------- llamar y colgar

  async function llamar() {
    if (!window.isSecureContext || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      mostrarAviso("El micrófono solo funciona si la página se abre en localhost o en una dirección https.");
      return;
    }
    mostrarAviso("");
    ui.resumen.hidden = true;
    ui.transferencia.hidden = true;
    ui.platica.querySelectorAll(".fila").forEach((f) => f.remove());
    ui.vacio.hidden = false;
    ui.cronometro.textContent = "00:00";
    llamadaActiva = true;
    colgando = false;
    conversacionId = null;
    control = new AbortController();
    botonModo("colgar");
    ponerFase("conectando");

    const Contexto = window.AudioContext || window.webkitAudioContext;
    ctx = new Contexto();
    try {
      await ctx.resume();
      micStream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
      if (!llamadaActiva) return apagarTodo();
      await prepararCaptura();
    } catch (e) {
      console.error(e);
      mostrarAviso("No se pudo usar el micrófono. Revise que el navegador tenga permiso para usarlo.");
      return terminarSinLlamada();
    }
    try {
      if ("wakeLock" in navigator) candadoPantalla = await navigator.wakeLock.request("screen");
    } catch (_) { /* no pasa nada si el celular no deja */ }

    const t0 = performance.now();
    let r;
    try {
      r = await fetch("/api/llamadas", { method: "POST", signal: control.signal });
    } catch (e) {
      if (!llamadaActiva) return;
      mostrarAviso("No se pudo conectar con el servidor de voz.");
      return terminarSinLlamada();
    }
    if (!r.ok) {
      const e = await r.json().catch(() => ({}));
      mostrarAviso(e.detail || "No se pudo empezar la llamada.");
      if (e.audio_wav_base64) {
        ponerFase("hablando");
        await reproducir(e.audio_wav_base64);
        await esperarFinDeAudio();
      }
      return terminarSinLlamada();
    }
    try {
      await atender(r, t0, null);
    } catch (e) {
      if (!llamadaActiva || colgando) return;
      console.error(e);
      mostrarAviso("Se cortó la llamada con el servidor de voz.");
      colgar();
    }
  }

  function apagarTodo() {
    escuchando = false;
    reiniciarDeteccion();
    if (control) control.abort();
    callarAudio();
    try { if (nodoCaptura) nodoCaptura.disconnect(); } catch (_) { /* nada */ }
    try { if (fuenteMic) fuenteMic.disconnect(); } catch (_) { /* nada */ }
    if (micStream) micStream.getTracks().forEach((t) => t.stop());
    if (ctx) ctx.close().catch(() => {});
    if (candadoPantalla) candadoPantalla.release().catch(() => {});
    ctx = micStream = fuenteMic = nodoCaptura = nodoSilencio = candadoPantalla = null;
    ui.nivel.style.width = "0%";
    pararCronometro();
  }

  function terminarSinLlamada() {
    llamadaActiva = false;
    apagarTodo();
    botonModo("llamar");
    ponerFase("lista");
  }

  async function colgar() {
    if (!llamadaActiva || colgando) return;
    colgando = true;
    apagarTodo();
    botonModo("llamar");
    ui.boton.disabled = true;
    ponerFase("terminada");
    const id = conversacionId;
    if (id) {
      ui.resumen.hidden = false;
      ui.resumenTexto.textContent = "Preparando el resumen…";
      try {
        const r = await fetch(`/api/llamadas/${encodeURIComponent(id)}/terminar`, { method: "POST" });
        const d = await r.json().catch(() => ({}));
        ui.resumenTexto.textContent = r.ok
          ? (d.resumen || "La llamada terminó sin resumen.")
          : (d.detail || "No se pudo obtener el resumen.");
      } catch (_) {
        ui.resumenTexto.textContent = "No se pudo obtener el resumen (sin conexión con el servidor de voz).";
      }
    }
    llamadaActiva = false;
    colgando = false;
    conversacionId = null;
    ui.boton.disabled = false;
  }

  ui.boton.addEventListener("click", () => {
    if (llamadaActiva) {
      if (conversacionId) colgar();
      else terminarSinLlamada();
    } else {
      llamar();
    }
  });

  ui.transferenciaCerrar.addEventListener("click", () => { ui.transferencia.hidden = true; });

  // Al cerrar la pestaña con la llamada abierta, avisa al backend que terminó.
  window.addEventListener("pagehide", () => {
    if (llamadaActiva && conversacionId && navigator.sendBeacon) {
      navigator.sendBeacon(`/api/llamadas/${encodeURIComponent(conversacionId)}/terminar`);
    }
  });

  // -------------------------------------------------------------------------- ¿ya cargaron los modelos?

  async function revisarEstado() {
    try {
      const r = await fetch("/api/estado", { cache: "no-store" });
      const e = await r.json();
      if (e.faltan && e.faltan.length) {
        mostrarAviso(`Falta configurar ${e.faltan.join(", ")} en voz/.env.`);
      }
      if (e.error) {
        ponerFase("error");
        mostrarAviso(`La voz no pudo cargar: ${e.error}`);
        return;
      }
      if (e.listo) {
        if (!llamadaActiva) ponerFase("lista");
        ui.boton.disabled = false;
        return;
      }
      ponerFase("cargando");
      setTimeout(revisarEstado, 1500);
    } catch (_) {
      ponerFase("error", "Sin conexión con el servidor de voz");
      setTimeout(revisarEstado, 3000);
    }
  }

  if (!window.isSecureContext) {
    mostrarAviso("El micrófono solo funciona en localhost o en una dirección https. Abra la página con un túnel https.");
  } else if (new URLSearchParams(location.search).get("aviso") === "respaldo") {
    mostrarAviso("La voz en línea no está disponible en este momento: se usa la voz de respaldo. Toque “Llamar”.");
  }
  revisarEstado();
})();
