import { Fragment } from "react";

// Markdown ligero para las respuestas del agente: párrafos, listas, negrita,
// cursiva, código y enlaces. Construye elementos de React (nunca HTML crudo),
// así que el texto del modelo no puede inyectar marcado.

const ENLINEA =
  /(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`|\[[^\]]+\]\((https?:\/\/[^)\s]+)\)|https?:\/\/[^\s)]+)/g;

function enLinea(texto, base) {
  const partes = [];
  let ultimo = 0;
  let m;
  let n = 0;
  ENLINEA.lastIndex = 0;
  while ((m = ENLINEA.exec(texto))) {
    if (m.index > ultimo) partes.push(texto.slice(ultimo, m.index));
    const t = m[0];
    const k = `${base}-${n++}`;
    if (t.startsWith("**")) {
      partes.push(<strong key={k}>{t.slice(2, -2)}</strong>);
    } else if (t.startsWith("`")) {
      partes.push(<code key={k}>{t.slice(1, -1)}</code>);
    } else if (t.startsWith("[")) {
      const etiqueta = t.slice(1, t.indexOf("]("));
      partes.push(
        <a key={k} href={m[2]} target="_blank" rel="noreferrer">
          {etiqueta}
        </a>,
      );
    } else if (t.startsWith("http")) {
      let host = t;
      try {
        host = new URL(t).hostname.replace(/^www\./, "");
      } catch {
        /* se deja el texto tal cual */
      }
      partes.push(
        <a key={k} href={t} target="_blank" rel="noreferrer">
          {host}
        </a>,
      );
    } else {
      partes.push(<em key={k}>{t.slice(1, -1)}</em>);
    }
    ultimo = m.index + t.length;
  }
  if (ultimo < texto.length) partes.push(texto.slice(ultimo));
  return partes;
}

function conSaltos(texto, base) {
  return texto.split("\n").map((linea, i, todas) => (
    <Fragment key={`${base}-l${i}`}>
      {enLinea(linea, `${base}-${i}`)}
      {i < todas.length - 1 ? <br /> : null}
    </Fragment>
  ));
}

const VINETA = /^\s*[-*•]\s+/;
const NUMERO = /^\s*\d+[.)]\s+/;
const TITULO = /^\s*#{1,4}\s+/;

export default function Markdown({ texto = "", className = "prosa" }) {
  const bloques = [];
  const lineas = String(texto).replace(/\r\n/g, "\n").split("\n");
  let i = 0;
  while (i < lineas.length) {
    const linea = lineas[i];
    if (!linea.trim()) {
      i += 1;
      continue;
    }
    if (VINETA.test(linea) || NUMERO.test(linea)) {
      const ordenada = NUMERO.test(linea) && !VINETA.test(linea);
      const patron = ordenada ? NUMERO : VINETA;
      const items = [];
      while (i < lineas.length && patron.test(lineas[i])) {
        items.push(lineas[i].replace(patron, ""));
        i += 1;
      }
      const Lista = ordenada ? "ol" : "ul";
      const k = `b${bloques.length}`;
      bloques.push(
        <Lista key={k}>
          {items.map((it, j) => (
            <li key={j}>{enLinea(it, `${k}-${j}`)}</li>
          ))}
        </Lista>,
      );
      continue;
    }
    if (TITULO.test(linea)) {
      const k = `b${bloques.length}`;
      bloques.push(
        <p key={k}>
          <strong>{enLinea(linea.replace(TITULO, ""), k)}</strong>
        </p>,
      );
      i += 1;
      continue;
    }
    const parrafo = [];
    while (
      i < lineas.length &&
      lineas[i].trim() &&
      !VINETA.test(lineas[i]) &&
      !NUMERO.test(lineas[i]) &&
      !TITULO.test(lineas[i])
    ) {
      parrafo.push(lineas[i]);
      i += 1;
    }
    const k = `b${bloques.length}`;
    bloques.push(<p key={k}>{conSaltos(parrafo.join("\n"), k)}</p>);
  }
  return <div className={className}>{bloques}</div>;
}
