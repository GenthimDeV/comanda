// Construye la demo que se ve en línea. Usa las plantillas, los estilos y el JavaScript de la aplicación;
// lo único distinto es quién contesta: servidor.js en vez de Django.
//   cd demo && npm install && npm run build   →   demo/dist
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import nunjucks from "nunjucks";

const DEMO = dirname(fileURLToPath(import.meta.url)), SALA = join(DEMO, "../sala"), DIST = join(DEMO, "dist");
const WEB = "https://gdv-comanda.pages.dev";
const TITULO = "Comanda, la noche de un restaurante", TEXTO = "La sala, la cocina y la caja de un restaurante inventado, en una noche que puedes mover. Demo de GenthimDeV.";

/** Django y Nunjucks casi hablan el mismo idioma: aquí se traduce lo que cambia. */
const FIJAS = { inicio: "/", papel: "/papel/", sala: "/sala/", escena: "/sala/escena/", cocina: "/cocina/", carta: "/carta/", caja: "/caja/", cerrar: "/caja/cerrar/", reservas: "/reservas/", reservar: "/reservas/nueva/", reiniciar: "/reiniciar/" };
const CON_DATOS = {
  mesa: (n) => `/sala/{{ ${n} }}/`, en_mesa: (n, a) => `/sala/{{ ${n} }}/${a}/`, en_linea: (n, a) => `/linea/{{ ${n} }}/${a}/`,
  en_reserva: (n, a) => `/reservas/{{ ${n} }}/${a}/`, lista: (n) => `/linea/{{ ${n} }}/lista/`, plato: (n) => `/carta/{{ ${n} }}/`, reponer: (n) => `/despensa/{{ ${n} }}/`,
};
const direccion = (_, dentro) => {
  const [nombre, ...datos] = dentro.split(" ").map((x) => x.replace(/'/g, ""));
  if (!(nombre in FIJAS) && !(nombre in CON_DATOS)) throw new Error(`La demo no conoce la dirección «${nombre}»: añádela en construir.mjs`);
  return FIJAS[nombre] ?? CON_DATOS[nombre](...datos);
};
const traduce = (s) => s
  .replace(/{% url (.*?) %}/g, direccion)
  .replace(/{% (load static|csrf_token) %}/g, "")
  .replace(/ hx-vals='js:[^']*'/, "")
  // Una lista vacía es falsa en Django y verdadera en Nunjucks.
  .replace(/{% if (m\.(?:listas|en_cocina|servidas|apuntadas)|e\.voz|k\.suma|k\.tickets|r\.lista) %}/g, "{% if $1.length %}")
  .replace(/{% block titulo %}.*?{% endblock %}/, "");
const plantilla = (n) => traduce(readFileSync(join(SALA, `templates/sala/${n}.html`), "utf8"));

const NOCHE = "Es solo tuyo, siempre se abre a las 21:20 y se borra a los tres días.";
let base = plantilla("base");
if (!base.includes(NOCHE)) throw new Error("Ha cambiado el pie de base.html: revisa NOCHE en construir.mjs");
base = base.slice(base.indexOf('<a class="salto"'), base.indexOf("</body>")).replace(NOCHE, "Esta demo vive en tu navegador: siempre se abre a las 21:20 y se pierde al recargar.");

const env = new nunjucks.Environment(null, { autoescape: true });
const PAGINAS = ["base", "no", "sala", "reservas", "cocina", "carta", "caja", "informes", "partes/escena", "partes/mesa", "partes/reservas", "partes/comandas", "partes/carta", "partes/caja"];
const compiladas = PAGINAS.map((n) => nunjucks.precompileString(n === "base" ? base : plantilla(n), { name: `sala/${n}.html`, env })).join("\n");

rmSync(DIST, { recursive: true, force: true });
mkdirSync(DIST);
cpSync(join(SALA, "static/sala"), join(DIST, "sala"), { recursive: true });
cpSync(join(DEMO, "miniatura.jpg"), join(DIST, "miniatura.jpg"));

// En la aplicación la página entera se recarga; aquí se cambia el contenido, y hay que avisar a la barra de la noche.
const suyo = readFileSync(join(SALA, "static/sala/comanda.js"), "utf8"), FINAL = /  repasa\(\);\n}\)\(\);/;
if (!FINAL.test(suyo)) throw new Error("Ha cambiado el final de comanda.js: revisa construir.mjs");
writeFileSync(join(DIST, "sala/comanda.js"), suyo.replace(FINAL, "  window.vistaNueva = () => { mirando = vistos = null; repasa(); };\n})();"));

const motor = readFileSync(join(dirname(createRequire(import.meta.url).resolve("nunjucks/package.json")), "browser/nunjucks-slim.min.js"), "utf8");
writeFileSync(join(DIST, "plantillas.js"), `${motor.replace(/\n\/\/# source.*/g, "")}\n${compiladas}\nconst DATOS=${readFileSync(join(DEMO, "datos.json"), "utf8")};`);
cpSync(join(DEMO, "servidor.js"), join(DIST, "servidor.js"));

const scripts = ["sala/htmx.min.js", "sala/morph.min.js", "plantillas.js", "sala/comanda.js", "servidor.js"].map((f) => `<script src="/${f}"></script>`).join("");
writeFileSync(join(DIST, "index.html"), `<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${TITULO}</title><meta name="description" content="${TEXTO}"><meta name="theme-color" content="#0b1015">
<link rel="icon" href="/sala/icono.svg" type="image/svg+xml"><link rel="canonical" href="${WEB}/">
<meta property="og:type" content="website"><meta property="og:title" content="${TITULO}"><meta property="og:description" content="${TEXTO}">
<meta property="og:url" content="${WEB}/"><meta property="og:image" content="${WEB}/miniatura.jpg"><meta name="twitter:card" content="summary_large_image">
<link rel="preload" href="/sala/letrero.woff2" as="font" type="font/woff2" crossorigin><link rel="stylesheet" href="/sala/estilo.css"><link rel="stylesheet" href="/sala/mesas.css">
</head>
<body hx-ext="morph" hx-swap="morph:{morphStyle:'innerHTML',ignoreActiveValue:true}"><noscript><p>Esta demo necesita JavaScript.</p></noscript>${scripts}</body>
</html>
`);
const guarda = (ruta) => `${ruta}\n  Cache-Control: public, max-age=2592000\n`;
writeFileSync(join(DIST, "_headers"), ["/sala/img/*", "/sala/letrero.woff2", "/sala/texto.woff2"].map(guarda).join(""));
console.log("Demo lista en demo/dist");
