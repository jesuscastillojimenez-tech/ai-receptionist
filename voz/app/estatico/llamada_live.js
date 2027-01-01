// Página de llamada con Gemini Live: el micrófono va al servidor en tiempo real y la voz de la recepcionista
// regresa en pedacitos que se reproducen al llegar. Si la persona habla fuerte mientras la recepcionista habla,
// Gemini la deja interrumpir. Si Live no está disponible, cambia a la voz de respaldo (/llamada?modo=local).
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

  const parametros = new URLSearchParams(location.search);
  const MOSTRAR_TIEMPOS = parametros.get("tiempos") !== "0";
  const DEJAR_INTERRUMPIR = parametros.get("interrumpir") !== "0";
  const FRECUENCIA_ENVIO = 16000;   // lo que espera Gemini Live
  const FRECUENCIA_VOZ = 24000;     // lo que manda Gemini Live
  const MS_POR_ENVIO = 60;          // se junta el audio en paquetes de ~60 ms
  const UMBRAL_VOZ = 0.015;         // nivel a partir del cual la persona está hablando (para medir la espera)
  const UMBRAL_INTERRUMPIR = 0.06;  // mientras la recepcionista habla solo pasa la voz fuerte, no el eco
  const FASES = {
    cargando: "Preparando la voz…",
    lista: "Lista para llamar",
    conectando: "Llamando…",
    escuchando: "Escuchando…",
    oyendo: "Escuchando…",
    pensando: "Revisando…",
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
  let ws = null;
  let llamadaActiva = false;
  let colgando = false;
  let conversacionId = null;
  let accionFinal = null;
  let finAudio = 0;
  const fuentes = new Set();
  let reloj = null;
  let inicioLlamada = 0;
  let pendiente = [];
  let pendienteMs = 0;
  let ultimaVoz = 0;
  let esperandoRespuesta = false;
  let actual = null; // burbuja que se está llenando: { quien, fila, burbuja, cerrada }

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

  function agregarTexto(quien, texto) {
    if (!texto) return;
    if (!actual || actual.quien !== quien || actual.cerrada) {
      const fila = agregarBurbuja(quien, "");
      actual = { quien, fila, burbuja: fila.querySelector(".burbuja"), cerrada: false };
    }
    actual.burbuja.textContent = (actual.burbuja.textContent + texto).replace(/^\s+/, "").replace(/\s{2,}/g, " ");
    bajarPlatica();
  }

  function cerrarTexto(quien) {
    if (actual && (!quien || actual.quien === quien)) actual.cerrada = true;
  }

  function ponerEspera(ms) {
    if (!MOSTRAR_TIEMPOS) return;
    const filas = ui.platica.querySelectorAll(".fila.persona");
    const fila = filas[filas.length - 1];
    if (!fila || fila.querySelector(".tiempos")) return;
    const p = document.createElement("div");
    p.className = "tiempos";
    p.textContent = `Le contestó a los ${(ms / 1000).toFixed(1)} s`;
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

  function reproducirPcm(datos) {
    if (!ctx || !datos || !datos.byteLength) return;
    const muestras = new Int16Array(datos);
    const buffer = ctx.createBuffer(1, muestras.length, FRECUENCIA_VOZ);
    const canal = buffer.getChannelData(0);
    for (let i = 0; i < muestras.length; i++) canal[i] = muestras[i] / 32768;
    const fuente = ctx.createBufferSource();
    fuente.buffer = buffer;
    fuente.connect(ctx.destination);
    // Un colchón de 60 ms al empezar a hablar evita cortes si un pedacito llega tarde.
    const inicio = finAudio > ctx.currentTime ? finAudio : ctx.currentTime + 0.06;
    fuente.start(inicio);
    finAudio = inicio + buffer.duration;
    fuentes.add(fuente);
    fuente.onended = () => fuentes.delete(fuente);
  }

  function hablandoRecepcionista() {
    return !!ctx && ctx.currentTime < finAudio;
  }

  async function esperarFinDeAudio(maxMs) {
    const limite = performance.now() + (maxMs || 30000);
    while (ctx && hablandoRecepcionista() && performance.now() < limite) {
      await dormir(Math.min(200, (finAudio - ctx.currentTime) * 1000 + 30));
    }
  }

  function callarAudio() {
    for (const f of fuentes) {
      try { f.stop(); } catch (_) { /* ya terminó */ }
    }
    fuentes.clear();
    finAudio = 0;
  }

  function unir(trozos) {
    let n = 0;
    for (const t of trozos) n += t.length;
    const salida = new Float32Array(n);
    let o = 0;
    for (const t of trozos) { salida.set(t, o); o += t.length; }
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

  function aPcm16(muestras) {
    const salida = new Int16Array(muestras.length);
    for (let i = 0; i < muestras.length; i++) {
      const s = Math.max(-1, Math.min(1, muestras[i]));
      salida[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
    }
    return salida.buffer;
  }

  // ---------------------------------------------------------------------------------------- micrófono

  const CODIGO_CAPTURA = `
    class Captura extends AudioWorkletProcessor {
      constructor() { super(); this.buf = new Float32Array(512); this.n = 0; }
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
    registerProcessor("captura-live", Captura);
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
        nodoCaptura = new AudioWorkletNode(ctx, "captura-live");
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

  function alRecibir(cuadro) {
    if (!ctx) return;
    let suma = 0;
    for (let i = 0; i < cuadro.length; i++) suma += cuadro[i] * cuadro[i];
    const rms = Math.sqrt(suma / cuadro.length);
    ui.nivel.style.width = conversacionId ? `${Math.min(100, Math.round(Math.sqrt(rms / 0.2) * 100))}%` : "0%";
    if (!ws || ws.readyState !== WebSocket.OPEN || !conversacionId || colgando) return;

    let enviar = cuadro;
    if (hablandoRecepcionista()) {
      // Mientras ella habla, el eco de su voz no debe interrumpirla: solo pasa la voz fuerte.
      if (!DEJAR_INTERRUMPIR || rms < UMBRAL_INTERRUMPIR) enviar = new Float32Array(cuadro.length);
      else { ultimaVoz = performance.now(); esperandoRespuesta = true; }
    } else if (rms > UMBRAL_VOZ) {
      ultimaVoz = performance.now();
      esperandoRespuesta = true;
      ponerFase("oyendo");
    }
    pendiente.push(reducir(enviar, ctx.sampleRate, FRECUENCIA_ENVIO));
    pendienteMs += (cuadro.length / ctx.sampleRate) * 1000;
    if (pendienteMs >= MS_POR_ENVIO) {
      ws.send(aPcm16(unir(pendiente)));
      pendiente = [];
      pendienteMs = 0;
    }
  }

  // ------------------------------------------------------------------------------- mensajes del servidor

  function alAudio(datos) {
    if (!llamadaActiva || colgando) return;
    if (esperandoRespuesta && ultimaVoz) {
      const ms = Math.round(performance.now() - ultimaVoz);
      esperandoRespuesta = false;
      ponerEspera(ms);
      try { ws.send(JSON.stringify({ tipo: "latencia", ms })); } catch (_) { /* nada */ }
    }
    ponerFase("hablando");
    reproducirPcm(datos);
  }

  async function alEvento(ev) {
    if (!llamadaActiva || colgando) return;
    switch (ev.tipo) {
      case "llamada":
        empezoLaLlamada(ev);
        break;
      case "texto":
        agregarTexto(ev.quien, ev.texto);
        break;
      case "cerrar":
        cerrarTexto(ev.quien);
        break;
      case "pensando":
        ponerFase("pensando", "Revisando la agenda…");
        break;
      case "interrumpido":
        callarAudio();
        cerrarTexto("recepcionista");
        ponerFase("escuchando");
        break;
      case "turno_fin":
        cerrarTexto();
        esperarFinDeAudio().then(() => {
          if (llamadaActiva && !colgando && !accionFinal && !hablandoRecepcionista()) ponerFase("escuchando");
        });
        break;
      case "accion":
        accionFinal = ev;
        await esperarFinDeAudio(40000);
        if (!llamadaActiva || colgando) return;
        if (ev.accion === "TRANSFERIR") mostrarTransferencia(ev.telefono);
        colgar();
        break;
      case "error":
        if (ev.respaldo) {
          // Gemini Live no conectó: la llamada no empezó de verdad; se usa la voz de respaldo
          apagarTodo();
          llamadaActiva = false;
          location.href = "/llamada?modo=local&aviso=respaldo";
          return;
        }
        mostrarAviso(ev.detalle || "Hubo un problema con la voz en línea.");
        if (conversacionId) colgar(); else terminarSinLlamada();
        break;
      default:
        break;
    }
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
    ponerFase("conectando", "Contestando…");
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
    accionFinal = null;
    actual = null;
    esperandoRespuesta = false;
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

    const protocolo = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${protocolo}://${location.host}/api/live`);
    ws.binaryType = "arraybuffer";
    ws.onmessage = (e) => {
      if (typeof e.data === "string") {
        let ev = null;
        try { ev = JSON.parse(e.data); } catch (_) { return; }
        alEvento(ev);
      } else {
        alAudio(e.data);
      }
    };
    ws.onerror = () => {
      if (llamadaActiva && !conversacionId) mostrarAviso("No se pudo conectar con el servidor de voz.");
    };
    ws.onclose = () => {
      if (!llamadaActiva || colgando || accionFinal) return;
      if (!conversacionId) return terminarSinLlamada();
      esperarFinDeAudio(15000).then(() => {
        if (llamadaActiva && !colgando && !accionFinal) colgar();
      });
    };
  }

  function apagarTodo() {
    if (ws) {
      try {
        if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ tipo: "colgar" }));
        ws.close();
      } catch (_) { /* nada */ }
    }
    callarAudio();
    try { if (nodoCaptura) nodoCaptura.disconnect(); } catch (_) { /* nada */ }
    try { if (fuenteMic) fuenteMic.disconnect(); } catch (_) { /* nada */ }
    if (micStream) micStream.getTracks().forEach((t) => t.stop());
    if (ctx) ctx.close().catch(() => {});
    if (candadoPantalla) candadoPantalla.release().catch(() => {});
    ws = ctx = micStream = fuenteMic = nodoCaptura = nodoSilencio = candadoPantalla = null;
    pendiente = [];
    pendienteMs = 0;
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

  window.addEventListener("pagehide", () => {
    if (llamadaActiva && conversacionId && navigator.sendBeacon) {
      navigator.sendBeacon(`/api/llamadas/${encodeURIComponent(conversacionId)}/terminar`);
    }
  });

  // ------------------------------------------------------------------------------- ¿está lista la voz?

  async function revisarEstado() {
    try {
      const r = await fetch("/api/estado", { cache: "no-store" });
      const e = await r.json();
      if (e.faltan && e.faltan.length) mostrarAviso(`Falta configurar ${e.faltan.join(", ")} en voz/.env.`);
      if (!e.live || !e.live.activo) {
        location.href = "/llamada?modo=local";
        return;
      }
      if (!llamadaActiva) ponerFase("lista");
      ui.boton.disabled = false;
    } catch (_) {
      ponerFase("error", "Sin conexión con el servidor de voz");
      setTimeout(revisarEstado, 3000);
    }
  }

  if (!window.isSecureContext) {
    mostrarAviso("El micrófono solo funciona en localhost o en una dirección https. Abra la página con un túnel https.");
  }
  revisarEstado();
})();
