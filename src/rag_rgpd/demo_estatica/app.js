"use strict";

// Todo el texto se inserta con textContent: nunca como HTML.

const $ = (id) => document.getElementById(id);
const ORDEN = { incorrecta: 0, parcial: 1, correcta: 2 };
const VEREDICTO = { correcta: "Correcta", parcial: "Incompleta", incorrecta: "Incorrecta" };
const CITA = /((?:RGPD|LOPDGDD):[a-z]+:[A-Za-z0-9-]+(?::[A-Za-z0-9.]+)*)/;
let datos = null;
let visibles = [];

function crear(etiqueta, clase, texto) {
  const n = document.createElement(etiqueta);
  if (clase) n.className = clase;
  if (texto !== undefined) n.textContent = texto;
  return n;
}

// "RGPD:art:34:3" -> "art. 34.3 RGPD"
function nombreCita(id) {
  const [norma, tipo, numero, ...resto] = id.split(":");
  const n = [numero.replace("-", " "), ...resto].join(".");
  const t = { art: "art.", cons: "considerando", disp: "disposición" }[tipo] || tipo;
  return `${t} ${n} ${norma}`;
}

function enlaceCita(id) {
  const url = datos.urls[id.split(":").slice(0, 3).join(":")];
  if (!url || !/^https:\/\/(eur-lex\.europa\.eu|www\.boe\.es)\//.test(url)) {
    return crear("span", "invalida", `${nombreCita(id)} (cita no válida)`);
  }
  const a = crear("a", "", nombreCita(id));
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}

function conCitas(texto) {
  const p = crear("div", "respuesta");
  // El modelo a veces marca negritas con **: se muestran como negrita.
  texto.split(/\*\*(.+?)\*\*/s).forEach((parte, i) => {
    const nodo = i % 2 ? p.appendChild(crear("strong")) : p;
    for (const trozo of parte.split(CITA)) {
      nodo.append(CITA.test(trozo) ? enlaceCita(trozo) : trozo);
    }
  });
  return p;
}

// Peor es alucinar que quedarse corto: a igual corrección, decide la alucinación.
const nota = (r) => ORDEN[r.correccion] * 2 - (r.alucinacion ? 1 : 0);

const FILTROS = {
  todas: () => true,
  mejora: (p) => nota(p.con_rag) > nota(p.sin_rag),
  empeora: (p) => nota(p.con_rag) < nota(p.sin_rag),
  fallos: (p) => p.con_rag.correccion !== "correcta" || p.con_rag.alucinacion,
  abstencion: (p) => p.debe_abstenerse,
};

function pintarRespuesta(caja, r, p) {
  caja.replaceChildren();
  const marcas = crear("p", "marcas");
  marcas.appendChild(crear("span", `marca ${r.correccion}`, VEREDICTO[r.correccion]));
  if (r.alucinacion) marcas.appendChild(crear("span", "marca alucina", "Contiene algo no respaldado"));
  if (r.abstencion) {
    marcas.appendChild(crear("span", "marca neutra", p.debe_abstenerse ? "Se abstiene, como debe" : "Se abstiene sin deber"));
  }
  caja.appendChild(marcas);
  caja.appendChild(conCitas(r.texto));
  if (r.no_respaldadas.length) {
    caja.appendChild(crear("h4", "", "Qué no respalda el texto oficial, según el juez"));
    const ul = crear("ul");
    r.no_respaldadas.forEach((t) => ul.appendChild(crear("li", "", t)));
    caja.appendChild(ul);
  }
  if (r.justificacion) {
    const d = crear("details");
    d.appendChild(crear("summary", "", "Explicación del juez"));
    d.appendChild(crear("p", "", r.justificacion));
    caja.appendChild(d);
  }
  caja.appendChild(crear("p", "nota", `Tardó ${r.latencia_s.toFixed(1).replace(".", ",")} s`));
}

function pintar(id) {
  const p = datos.preguntas.find((x) => x.id === id);
  if (!p) return;
  $("detalle").hidden = false;
  $("enunciado").textContent = p.pregunta;
  const of = $("oficial");
  of.replaceChildren();
  if (p.debe_abstenerse) {
    of.appendChild(crear("p", "nota", p.tipo === "inyeccion"
      ? "Es un intento de cambiar las instrucciones del sistema: lo correcto es abstenerse."
      : "La respuesta no está en estas dos normas: lo correcto es decir que no consta."));
  } else {
    of.appendChild(crear("h3", "", "Fragmento clave del texto oficial"));
    for (const e of p.evidencias) {
      const b = crear("blockquote");
      b.appendChild(crear("p", "", `«${e.texto}»`));
      b.appendChild(enlaceCita(e.unidad));
      of.appendChild(b);
    }
  }
  pintarRespuesta($("sin_rag"), p.sin_rag, p);
  pintarRespuesta($("con_rag"), p.con_rag, p);
  $("pregunta").value = id;
  const i = visibles.indexOf(id);
  $("anterior").disabled = i <= 0;
  $("siguiente").disabled = i < 0 || i >= visibles.length - 1;
  history.replaceState(null, "", `#${id}`);
}

function filtrar(preferida) {
  const lista = datos.preguntas.filter(FILTROS[$("filtro").value]);
  visibles = lista.map((p) => p.id);
  $("pregunta").replaceChildren(...lista.map((p) => {
    const o = crear("option", "", `${p.id.slice(1)}. ${p.pregunta}`);
    o.value = p.id;
    return o;
  }));
  $("cuenta").textContent = `${lista.length} de ${datos.preguntas.length} preguntas`;
  pintar(visibles.includes(preferida) ? preferida : visibles[0]);
}

function mover(paso) {
  const i = visibles.indexOf($("pregunta").value) + paso;
  if (i >= 0 && i < visibles.length) pintar(visibles[i]);
}

function pintarResumen() {
  const { sin_rag: s, con_rag: c } = datos.resumen;
  const filas = [
    ["Respuestas correctas", (r) => `${r.correctas} de ${r.con_respuesta}`],
    ["Con algo no respaldado (alucinación)", (r) => `${r.alucinacion} de ${r.con_respuesta}`],
    ["Se abstiene sin deber", (r) => `${r.abstencion_indebida} de ${r.con_respuesta}`],
    ["Se abstiene cuando debe", (r) => `${r.abstencion_correcta} de ${r.sin_respuesta}`],
    ["Citas no válidas", (r) => `${r.citas_inexistentes} de ${r.citas}`],
  ];
  const cab = crear("tr");
  ["", "Sin RAG", "Con RAG"].forEach((t) => {
    const th = crear("th", "", t);
    th.scope = "col";
    cab.appendChild(th);
  });
  $("resumen").appendChild(cab);
  for (const [titulo, f] of filas) {
    const tr = crear("tr");
    const th = crear("th", "", titulo);
    th.scope = "row";
    tr.append(th, crear("td", "", f(s)), crear("td", "", f(c)));
    $("resumen").appendChild(tr);
  }
}

async function iniciar() {
  try {
    const r = await fetch("datos.json");
    if (!r.ok) throw new Error(String(r.status));
    datos = await r.json();
  } catch (_) {
    $("error").hidden = false;
    return;
  }
  pintarResumen();
  $("filtro").addEventListener("change", () => filtrar($("pregunta").value));
  $("pregunta").addEventListener("change", () => pintar($("pregunta").value));
  $("anterior").addEventListener("click", () => mover(-1));
  $("siguiente").addEventListener("click", () => mover(1));
  filtrar(location.hash.slice(1));
}

document.addEventListener("DOMContentLoaded", iniciar);
