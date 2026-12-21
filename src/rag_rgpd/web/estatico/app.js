"use strict";

// Todo el texto que llega del servidor se inserta con textContent: nunca como HTML.

const $ = (id) => document.getElementById(id);
const pct = (v) => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(1).replace(".", ",")} %`);
const seg = (v) => (v === null || v === undefined ? "—" : `${v.toFixed(2).replace(".", ",")} s`);

function enlace(texto, url) {
  if (!url || !/^https:\/\/(eur-lex\.europa\.eu|www\.boe\.es)\//.test(url)) {
    const s = document.createElement("span");
    s.textContent = texto;
    return s;
  }
  const a = document.createElement("a");
  a.href = url;
  a.textContent = texto;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}

function vaciar(nodo) {
  while (nodo.firstChild) nodo.removeChild(nodo.firstChild);
}

async function actualizarUso() {
  try {
    const r = await fetch("/api/uso");
    if (!r.ok) return;
    const d = await r.json();
    $("uso").textContent = `Consultas de hoy en la demo: ${d.consultas} de ${d.maximo}.`;
  } catch (_) { /* sin red: no pasa nada */ }
}

async function preguntar(evento) {
  evento.preventDefault();
  const pregunta = $("pregunta").value.trim();
  if (pregunta.length < 3) return;
  const boton = $("enviar");
  boton.disabled = true;
  boton.textContent = "Pensando…";
  $("resultado").hidden = false;
  $("respuesta").textContent = "";
  vaciar($("citas"));
  vaciar($("recuperadas"));
  $("meta").textContent = "";
  try {
    const r = await fetch("/api/preguntar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pregunta }),
    });
    const d = await r.json();
    if (!r.ok) {
      $("respuesta").textContent = d.error || "No se ha podido responder.";
      $("respuesta").className = "respuesta error";
      return;
    }
    $("respuesta").className = d.abstencion ? "respuesta abstencion" : "respuesta";
    $("respuesta").textContent = d.texto;
    if (!d.citas.length) {
      const li = document.createElement("li");
      li.textContent = d.abstencion ? "Sin citas: no consta en los textos." : "Sin citas.";
      $("citas").appendChild(li);
    }
    for (const c of d.citas) {
      const li = document.createElement("li");
      li.appendChild(enlace(c.id, c.url));
      if (!c.valida) {
        const aviso = document.createElement("span");
        aviso.className = "invalida";
        aviso.textContent = " — cita no verificada (no estaba entre los fragmentos recuperados)";
        li.appendChild(aviso);
      }
      $("citas").appendChild(li);
    }
    for (const u of d.recuperadas) {
      const li = document.createElement("li");
      li.appendChild(enlace(u.id, u.url));
      $("recuperadas").appendChild(li);
    }
    $("meta").textContent = `${seg(d.latencia_s)} · ${d.modelo}`;
  } catch (_) {
    $("respuesta").textContent = "Error de red. Prueba de nuevo.";
    $("respuesta").className = "respuesta error";
  } finally {
    boton.disabled = false;
    boton.textContent = "Preguntar";
    actualizarUso();
  }
}

function celda(fila, texto, cabecera = false) {
  const c = document.createElement(cabecera ? "th" : "td");
  c.textContent = texto;
  fila.appendChild(c);
}

async function cargarMetricas() {
  const caja = $("metricas");
  try {
    const r = await fetch("/api/metricas");
    const d = await r.json();
    vaciar(caja);
    if (!d.disponible) {
      caja.textContent = "Todavía no hay evaluación publicada.";
      return;
    }
    const resp = d.resumenes.filter((x) => x.nivel === "respuesta");
    const tabla = document.createElement("table");
    const cab = document.createElement("tr");
    ["Generador", "Contexto", "Abst. correcta", "Abst. indebida", "Citas válidas",
      "Correcta (juez)", "Alucinación (juez)", "Latencia p50 / p95"].forEach((t) => celda(cab, t, true));
    tabla.appendChild(cab);
    for (const x of resp) {
      const f = document.createElement("tr");
      const r2 = x.resumen;
      const j = x.juicio || {};
      celda(f, x.generador);
      const emb = x.embeddings ? `, ${x.embeddings.replace(/^google:/, "")}` : "";
      celda(f, x.con_rag ? `RAG ${x.modo} k=${x.k}, ${x.estrategia}${emb}` : "sin RAG");
      celda(f, pct(r2.abstencion_correcta));
      celda(f, pct(r2.abstencion_indebida));
      celda(f, pct(r2.citas_validas));
      celda(f, pct(j.correcta));
      celda(f, pct(j.alucinacion));
      celda(f, `${seg(r2.latencia_total_p50_s)} / ${seg(r2.latencia_total_p95_s)}`);
      tabla.appendChild(f);
    }
    const titulo = document.createElement("p");
    titulo.textContent = `Última evaluación: ${d.fecha}. Las columnas del juez las da otro modelo, no una persona: coincidió en el 79,2 % de 24 respuestas con una calificación de referencia hecha por un tercer modelo.`;
    caja.appendChild(titulo);
    caja.appendChild(tabla);
  } catch (_) {
    caja.textContent = "No se han podido cargar las métricas.";
  }
}

document.addEventListener("DOMContentLoaded", () => {
  $("formulario").addEventListener("submit", preguntar);
  $("pregunta").addEventListener("input", () => {
    $("contador").textContent = `${$("pregunta").value.length}/500`;
  });
  actualizarUso();
  cargarMetricas();
});
