// La demo: hace de servidor dentro del navegador.
// Las plantillas y los estilos son los de la aplicación; las reglas son las de sala/servicios.py, con los datos en memoria.
let D,
  T0,
  papel = "encargada",
  sig = 1e6;
const nace = () => {
  D = JSON.parse(JSON.stringify(DATOS));
  D.cerrado = null;
  D.contado = 0;
  T0 = Date.now();
};
const seg = () => (Date.now() - T0) / 1000,
  aM = (s) => 140 + Math.floor(s / 60),
  m0 = () => aM(seg()),
  min = (s) => Math.max(0, Math.floor((seg() - s) / 60)),
  sum = (a, f) => a.reduce((s, x) => s + f(x), 0);
const hora = (m) => {
  const t = (((1140 + m) % 1440) + 1440) % 1440;
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`;
};
const miles = (n) => (n < 1e4 ? n : String(n).replace(/\B(?=(\d{3})+$)/g, "\u00a0")),
  dinero = (c) => `${miles(Math.floor(c / 100))}${c % 100 ? "," + String(c % 100).padStart(2, "0") : ""}\u00a0$`,
  plural = (n, a, b) => `${n} ${n === 1 ? a : b}`;
const P = () => DATOS.papeles[papel],
  puede = (x) => P().puede.includes(x),
  plato = (id) => D.platos.find((p) => p.id == id),
  ing = (id) => D.ing.find((i) => i.id == id),
  abierta = (n) => D.cuentas.find((c) => c.mesa == n && c.cerrada === null),
  apunta = (t) => D.sucesos.unshift({ cuando: seg(), quien: P().nombre, texto: t });
const partes = (v, n) => Array.from({ length: n }, (_, i) => Math.floor(v / n) + (i < v % n ? 1 : 0)),
  dura = (g) => (g <= 2 ? 95 : g <= 4 ? 115 : 135),
  fin = (c) => Math.max(aM(c.abierta) + dura(c.gente), m0() + 10),
  quedan = (p) => Math.min(...p.receta.map(([i, n]) => Math.floor(ing(i).raciones / n)));
const vivas = (c) => c.lineas.filter((x) => x.estado !== "anulada"),
  falta = (c) =>
    sum(
      vivas(c).filter((x) => x.estado !== "apuntada"),
      (x) => x.precio,
    ) - sum(c.pagos, (p) => p.importe);
class No extends Error {}
const no = (t) => {
  throw new No(t);
};
const fecha = (d) => {
    const f = new Date(T0);
    f.setDate(f.getDate() + d);
    return f;
  },
  larga = (f) => `${DATOS.dias[(f.getDay() + 6) % 7]} ${f.getDate()} de ${DATOS.meses[f.getMonth()]}`;
const res = (dia = 0) =>
  D.reservas
    .filter((r) => r.estado === "pendiente" && r.desde >= dia * 1440 && r.desde <= dia * 1440 + 300)
    .sort((a, b) => a.desde - b.desde);
function mesasPara(g, desde, dia = 0, sin) {
  const a = desde + dia * 1440,
    b = a + dura(g),
    oc = new Set(
      D.reservas.filter((r) => r.estado === "pendiente" && r.id !== sin && r.desde < b && r.hasta > a).map((r) => r.mesa),
    );
  if (!dia) D.cuentas.forEach((c) => c.cerrada === null && fin(c) > desde && oc.add(c.mesa));
  return D.mesas.filter((m) => m.sillas >= g && !oc.has(m.numero)).sort((x, y) => x.sillas - y.sillas || x.numero - y.numero);
}
function estado(c) {
  const l = vivas(c),
    k = l.filter((x) => x.estado === "cocina");
  return l.some((x) => x.estado === "lista")
    ? "listo"
    : k.some((x) => min(x.mandada) > plato(x.plato).minutos + 5)
      ? "tarde"
      : k.length
        ? "esperando"
        : c.piden
          ? "cuenta"
          : l.some((x) => x.estado === "servida")
            ? "comiendo"
            : "nueva";
}
function escena(elegida = 0) {
  const M = m0(),
    voz = [],
    bloques = [],
    mesas = [];
  let gente = 0;
  for (const c of D.cuentas)
    if (c.cerrada !== null && aM(c.cerrada) >= 0) bloques.push([c.mesa, aM(c.abierta), aM(c.cerrada), c.gente]);
  for (const r of res()) if (!abierta(r.mesa) || r.desde > M) bloques.push([r.mesa, r.desde, r.hasta, r.personas]);
  for (const m of D.mesas) {
    const c = abierta(m.numero),
      e = c ? estado(c) : "libre",
      px = res().find((r) => r.mesa === m.numero),
      n = m.numero;
    let esp = 0;
    if (c) {
      const l = vivas(c),
        k = l.filter((x) => x.estado === "cocina"),
        f = fin(c);
      gente += c.gente;
      bloques.push([n, aM(c.abierta), f, c.gente]);
      esp = Math.max(0, ...k.map((x) => min(x.mandada)));
      if (e === "tarde" && !k.some((x) => x.prisa))
        voz.push([
          0,
          -esp,
          {
            antes: `La mesa ${n} lleva`,
            fuerte: `${esp} minutos`,
            despues: "esperando.",
            corta: `La mesa ${n} espera de más`,
            tipo: "mesa",
            mesa: n,
            accion: "prisa",
            boton: "Avisar a cocina",
          },
        ]);
      else if (e === "listo")
        voz.push([
          1,
          0,
          {
            antes: `Cocina tiene ${plural(l.filter((x) => x.estado === "lista").length, "plato listo", "platos listos")} para la mesa ${n}.`,
            corta: `Platos listos para la ${n}`,
            tipo: "mesa",
            mesa: n,
            accion: "servir",
            boton: "Ya los llevo",
          },
        ]);
      else if (e === "cuenta" && puede("cobrar"))
        voz.push([
          3,
          0,
          {
            antes: `La mesa ${n} pide la cuenta.`,
            corta: `La mesa ${n} pide la cuenta`,
            tipo: "ver",
            mesa: n,
            boton: "Ver la cuenta",
          },
        ]);
      if (px && px.desde < f) {
        const o = mesasPara(px.personas, px.desde, 0, px.id)[0];
        voz.push([
          2,
          0,
          {
            antes: `${px.nombre} llega a las ${hora(px.desde)} y su mesa no se libra hasta las ${hora(f)}.`,
            corta: `${px.nombre} se queda sin mesa`,
            tipo: o ? "mover" : "nada",
            reserva: px.id,
            mesa: o?.numero ?? 0,
            boton: o ? `Darle la mesa ${o.numero}` : "",
          },
        ]);
      }
    } else if (px && px.desde <= M + 5)
      voz.push([
        2,
        1,
        {
          antes: `${px.nombre} tiene reserva a las ${hora(px.desde)} en la mesa ${n}.`,
          corta: `${px.nombre} está al llegar`,
          tipo: "llega",
          reserva: px.id,
          mesa: n,
          boton: "Ya están aquí",
        },
      ]);
    const texto =
      !c && px
        ? hora(px.desde)
        : ({ tarde: `${esp} min`, esperando: `${esp} min`, listo: "Llevar", cuenta: "Cuenta", nueva: "Sin pedir" }[e] ?? "");
    mesas.push({
      numero: n,
      estado: e,
      texto,
      elegida: n == elegida,
      luz: !!c,
      leer: `Mesa ${n}, ${m.sillas} sillas. ${c ? plural(c.gente, "persona", "personas") + ". " : "Libre. "}${texto}`,
    });
  }
  voz.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  return {
    mesas,
    voz: voz.map((v) => v[2]),
    gente: gente ? plural(gente, "persona a la mesa", "personas a la mesa") : "La sala está vacía",
    hora: hora(M),
    minuto: Math.min(M, 300),
    bloques: JSON.stringify(bloques),
    cerrado: D.cerrado !== null,
  };
}
const FASE = ["servida", "lista"];
function mesa(n, aviso = "", abre = false) {
  const m = D.mesas.find((x) => x.numero == n),
    c = abierta(n),
    px = res().find((r) => r.mesa == n),
    base = {
      numero: +n,
      sillas: m.sillas,
      aviso,
      abierta: !!c,
      proxima: px ? `${px.nombre}, ${px.personas} a las ${hora(px.desde)}` : "",
      reserva: px?.id ?? 0,
    };
  if (!c) return { ...base, opciones: Array.from({ length: m.sillas }, (_, i) => i + 1) };
  const l = vivas(c),
    g = new Map(),
    carta = [];
  for (const x of l) {
    const k = FASE.includes(x.estado) ? [x.plato, x.estado, x.nota, x.mandada].join() : x.id;
    if (!g.has(k))
      g.set(k, {
        id: x.id,
        nombre: x.nombre,
        suma: 0,
        veces: 0,
        nota: x.nota,
        estado: x.estado,
        minutos: min(x.mandada ?? 0),
        tarde: x.estado === "cocina" && min(x.mandada) > plato(x.plato).minutos + 5,
      });
    const v = g.get(k);
    v.suma += x.precio;
    v.veces++;
    v.precio = dinero(v.suma);
  }
  for (const p of D.platos.filter((p) => p.en_carta)) {
    let q = carta.find((q) => q.nombre === p.grupo);
    if (!q) carta.push((q = { nombre: p.grupo, platos: [] }));
    const van = l.filter((x) => x.estado === "apuntada" && x.plato === p.id).length,
      hay = quedan(p) - van;
    q.platos.push({ ...p, precio: dinero(p.precio), agotado: hay <= 0, quedan: hay > 0 && hay <= 3 ? hay : 0, van });
  }
  const f = falta(c),
    s = f + sum(c.pagos, (p) => p.importe),
    de = (e) => [...g.values()].filter((x) => x.estado === e);
  return {
    ...base,
    nombre: c.nombre || "Sin reserva",
    gente: plural(c.gente, "persona", "personas"),
    desde: hora(aM(c.abierta)),
    atiende: c.atiende,
    piden: c.piden,
    apuntadas: de("apuntada"),
    en_cocina: de("cocina"),
    listas: de("lista"),
    servidas: de("servida"),
    prisa: l.some((x) => x.prisa && x.estado === "cocina"),
    carta,
    carta_abierta: abre || !l.length,
    total: dinero(s),
    falta: dinero(f),
    hay_pagos: c.pagos.length > 0,
    algo: s > 0,
    vacia: !l.length,
    puede_cobrar: puede("cobrar"),
    cobrable: l.length > 0 && l.every((x) => x.estado === "servida"),
    partes:
      f > 0
        ? [...new Set([1, 2, c.gente])]
            .sort((a, b) => a - b)
            .filter((n) => n <= c.gente)
            .map((n) => ({ n, texto: n === 1 ? "Todo" : `Entre ${n}`, importe: dinero(partes(f, n)[0]) }))
        : [],
  };
}
function cocina(partida = "") {
  const t = new Map(),
    cu = {},
    su = {},
    todas = D.cuentas
      .filter((c) => c.cerrada === null)
      .flatMap((c) =>
        vivas(c)
          .filter((x) => ["cocina", "lista"].includes(x.estado))
          .map((x) => ({ x, c, p: plato(x.plato) })),
      )
      .sort((a, b) => a.x.mandada - b.x.mandada || a.x.id - b.x.id);
  for (const { x, c, p } of todas) {
    const en = x.estado === "cocina";
    if (en) {
      cu[p.partida] = (cu[p.partida] ?? 0) + 1;
      cu[""] = (cu[""] ?? 0) + 1;
    }
    if (partida && p.partida !== partida) continue;
    const k = c.id + "-" + x.mandada;
    if (!t.has(k))
      t.set(k, {
        mesa: c.mesa,
        gente: c.gente,
        atiende: c.atiende,
        minutos: min(x.mandada),
        margen: 0,
        lineas: [],
        faltan: 0,
        prisa: false,
      });
    const q = t.get(k);
    q.lineas.push({ id: x.id, nombre: x.nombre, nota: x.nota, lista: !en });
    if (en) {
      q.faltan++;
      q.prisa ||= x.prisa;
      q.margen = Math.max(q.margen, q.minutos - p.minutos);
      su[x.nombre] = (su[x.nombre] ?? 0) + 1;
    }
  }
  const tickets = [...t.values()]
      .map((q) => ({ ...q, nivel: !q.faltan ? "hecho" : q.margen > 5 ? "tarde" : "bien" }))
      .sort((a, b) => !a.faltan - !b.faltan || !a.prisa - !b.prisa || b.minutos - a.minutos),
    n = sum(tickets, (q) => q.faltan);
  return {
    tickets,
    partida,
    hora: hora(m0()),
    frase: n ? `${plural(n, "plato", "platos")} por hacer.` : "Nada al fuego.",
    partidas: [
      ["", "Todo"],
      ["frios", "Fríos"],
      ["fuegos", "Fuegos"],
      ["postres", "Postres"],
      ["barra", "Barra"],
    ].map(([id, nombre]) => ({ id, nombre, cuantas: cu[id] ?? 0, activa: id === partida })),
    suma: Object.entries(su)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 5)
      .map(([nombre, veces]) => ({ nombre, veces })),
  };
}
function carta(aviso = "") {
  const g = [];
  let ag = 0;
  for (const p of D.platos) {
    let q = g.find((q) => q.nombre === p.grupo);
    if (!q) g.push((q = { nombre: p.grupo, platos: [] }));
    const coste = sum(p.receta, ([i, n]) => ing(i).coste * n),
      hay = quedan(p);
    ag += p.en_carta && !hay;
    q.platos.push({
      ...p,
      precio: (p.precio / 100).toFixed(2).replace(".", ","),
      precio_bonito: dinero(p.precio),
      estado: !p.en_carta ? "Fuera de la carta" : !hay ? "Agotado" : plural(hay, "ración", "raciones"),
      poco: p.en_carta && hay <= 5,
      margen: Math.round(((p.precio - coste) / p.precio) * 100),
      lleva: p.receta.map(([i]) => ing(i).nombre.toLowerCase()).join(", "),
    });
  }
  const despensa = D.ing
      .map((i) => ({ ...i, bajo: i.raciones <= i.minimo, nivel: Math.min(100, Math.round((i.raciones / (i.minimo * 4)) * 100)) }))
      .sort((a, b) => !a.bajo - !b.bajo || a.nombre.localeCompare(b.nombre)),
    bajos = despensa.filter((i) => i.bajo).length;
  return {
    grupos: g,
    despensa,
    bajos,
    aviso,
    precios: puede("precios"),
    frase: ag
      ? `${plural(ag, "plato agotado", "platos agotados")}.`
      : bajos
        ? `Hay que reponer ${plural(bajos, "ingrediente", "ingredientes")}.`
        : "La despensa está llena.",
  };
}
const entre = (v, a, b, d) => {
  const n = Number.parseInt(v);
  return Math.min(b, Math.max(a, Number.isNaN(n) ? d : n));
};
function reservas(q, aviso = "", elegida = null, nombre = "", hecha = null) {
  const dia = entre(q.dia, 0, 6, 0),
    gente = entre(q.gente, 1, 6, 2),
    desde = entre(q.desde, 0, 210, 180),
    a = desde + dia * 1440,
    b = a + dura(gente),
    M = m0(),
    el = elegida ?? (+q.mesa || 0),
    hoy = res(dia),
    orden = dia || desde >= M ? mesasPara(gente, desde, dia).map((m) => m.numero) : [],
    lib = new Set(orden),
    cuando = `${dia ? "el " + larga(fecha(dia)) : "hoy"} a las ${hora(desde)}`,
    oc = Object.fromEntries(hoy.filter((r) => r.desde < b && r.hasta > a).map((r) => [r.mesa, r.nombre]));
  return {
    mesas: D.mesas.map((m) => {
      const s = lib.has(m.numero);
      return {
        numero: m.numero,
        luz: s,
        elegida: s && m.numero === el,
        texto: s ? "" : (oc[m.numero] ?? (m.sillas < gente ? "Pequeña" : "Ocupada")),
        leer: `Mesa ${m.numero}, ${m.sillas} sillas. ${s ? "Libre" : "No disponible"}`,
      };
    }),
    dia,
    desde,
    hora: hora(desde),
    gente,
    dias: Array.from({ length: 7 }, (_, d) => {
      const f = fecha(d),
        n = DATOS.dias[(f.getDay() + 6) % 7];
      return {
        n: d,
        nombre: d ? n[0].toUpperCase() + n.slice(1) : "Hoy",
        numero: f.getDate(),
        activo: d === dia,
        cuantas: res(d).length,
      };
    }),
    horas: [0, 30, 60, 90, 120, 150, 180, 210]
      .filter((h) => dia || h >= M)
      .map((h) => ({ minuto: h, texto: hora(h), activa: h === desde })),
    personas: [1, 2, 3, 4, 5, 6],
    elegida: lib.has(el) ? el : 0,
    aviso,
    nombre,
    lista: hoy.map((r) => ({ ...r, hora: hora(r.desde) })),
    cuando,
    total: plural(
      sum(hoy, (r) => r.personas),
      "persona",
      "personas",
    ),
    frase: hecha
      ? `Mesa ${hecha.mesa} reservada para ${hecha.nombre}.`
      : lib.size
        ? `${plural(lib.size, "mesa libre", "mesas libres")} para ${gente}.`
        : `No queda mesa para ${gente}.`,
    detalle: hecha
      ? `${plural(gente, "persona", "personas")}, ${cuando}.`
      : lib.size
        ? "Las mesas encendidas están libres."
        : "Prueba a otra hora o con otro día.",
    propone: hecha ? 0 : (orden[0] ?? 0),
  };
}
const efectivo = () =>
  sum(
    D.cuentas.flatMap((c) => c.pagos).filter((p) => p.medio === "efectivo"),
    (p) => p.importe + p.propina,
  );
function caja(aviso = "") {
  const ps = D.cuentas.flatMap((c) => c.pagos.map((p) => ({ ...p, c }))).sort((a, b) => b.hecho - a.hecho),
    v = sum(ps, (p) => p.importe),
    cs = [...new Set(ps.map((p) => p.c))],
    g = sum(cs, (c) => c.gente),
    ab = D.cuentas.filter((c) => c.cerrada === null),
    df = D.cerrado !== null ? D.contado - efectivo() : 0,
    f = larga(fecha(0));
  return {
    vendido: dinero(v),
    tarjeta: dinero(
      sum(
        ps.filter((p) => p.medio === "tarjeta"),
        (p) => p.importe + p.propina,
      ),
    ),
    efectivo: dinero(efectivo()),
    propinas: dinero(sum(ps, (p) => p.propina)),
    cuentas: plural(cs.length, "mesa cobrada", "mesas cobradas"),
    por_persona: dinero(g ? Math.round(v / g) : 0),
    abiertas: dinero(
      sum(ab, (c) =>
        sum(
          vivas(c).filter((x) => x.estado !== "apuntada"),
          (x) => x.precio,
        ),
      ),
    ),
    mesas_abiertas: ab.length,
    faltan: plural(ab.length, "mesa por cobrar", "mesas por cobrar"),
    aviso,
    fecha: f[0].toUpperCase() + f.slice(1),
    cerrado: D.cerrado !== null ? hora(aM(D.cerrado)) : "",
    contado: dinero(D.contado),
    diferencia: dinero(Math.abs(df)),
    descuadre: !df ? "cuadra" : df > 0 ? "sobran" : "faltan",
    pagos: ps
      .slice(0, 12)
      .map((p) => ({ hora: hora(aM(p.hecho)), mesa: p.c.mesa, medio: p.medio, importe: dinero(p.importe + p.propina) })),
    sucesos: D.sucesos.slice(0, 12).map((s) => ({ ...s, hora: hora(aM(s.cuando)) })),
  };
}
// ── Lo que se puede hacer ──
const linea = (id) => {
  for (const c of D.cuentas) for (const x of c.lineas) if (x.id == id) return [c, x];
};
const libre = (c) => {
  c.cerrada = seg();
  apunta(`Mesa ${c.mesa}: libre`);
};
const EN_MESA = {
  sentar(n, q, _, nombre = "") {
    const m = D.mesas.find((x) => x.numero == n);
    if (D.cerrado !== null) no("La caja de esta noche ya está cerrada.");
    if (q.gente < 1 || q.gente > m.sillas) no(`En la mesa ${n} caben ${m.sillas}.`);
    D.cuentas.push({
      id: ++sig,
      mesa: +n,
      gente: +q.gente,
      nombre,
      atiende: P().nombre,
      abierta: seg(),
      cerrada: null,
      piden: false,
      pagos: [],
      lineas: [],
    });
    apunta(`Mesa ${n}: se sientan ${q.gente}`);
  },
  apuntar(n, q, c) {
    const p = plato(q.plato);
    c.lineas.push({
      id: ++sig,
      plato: p.id,
      nombre: p.nombre,
      precio: p.precio,
      nota: "",
      estado: "apuntada",
      prisa: false,
      mandada: null,
    });
  },
  mandar(n, q, c) {
    const l = c.lineas.filter((x) => x.estado === "apuntada"),
      g = {};
    if (!l.length) no("No hay nada apuntado.");
    l.forEach((x) => plato(x.plato).receta.forEach(([i, k]) => (g[i] = (g[i] ?? 0) + k)));
    for (const [i, k] of Object.entries(g))
      if (ing(i).raciones < k)
        no(
          `No llega ${ing(i).nombre.toLowerCase()}: ${ing(i).raciones ? `quedan ${ing(i).raciones} raciones` : "no queda nada"}. Quita algo y vuelve a mandar.`,
        );
    for (const [i, k] of Object.entries(g)) ing(i).raciones -= k;
    const t = seg();
    l.forEach((x) => {
      x.estado = "cocina";
      x.mandada = t;
    });
    c.piden = false;
    apunta(`Mesa ${n}: ${plural(l.length, "plato", "platos")} a cocina`);
  },
  servir(n, q, c) {
    const l = c.lineas.filter((x) => x.estado === "lista");
    l.forEach((x) => (x.estado = "servida"));
    if (l.length) apunta(`Mesa ${n}: ${plural(l.length, "plato servido", "platos servidos")}`);
  },
  prisa(n, q, c) {
    const l = c.lineas.filter((x) => x.estado === "cocina");
    if (!l.length) no("Cocina ya no tiene nada de esta mesa.");
    l.forEach((x) => (x.prisa = true));
    apunta(`Mesa ${n}: se avisa a cocina`);
  },
  pedir(n, q, c) {
    c.piden = !c.piden;
  },
  cobrar(n, q, c) {
    if (!puede("cobrar")) no("Cobrar le toca a la encargada.");
    if (vivas(c).some((x) => x.estado !== "servida")) no("Quedan platos por servir. Sírvelos o quítalos antes de cobrar.");
    let f = falta(c);
    if (f > 0) {
      const v = partes(f, +q.entre || 1)[0];
      c.pagos.push({ importe: v, propina: 0, medio: q.medio || "tarjeta", hecho: seg() });
      apunta(`Mesa ${n}: cobrados ${dinero(v)}`);
      f -= v;
    }
    if (f <= 0) libre(c);
  },
};
const env = new nunjucks.Environment(null, { autoescape: true }),
  R = (t, x) => env.render(`sala/${t}.html`, x);
/** Los informes se volcaron una noche concreta. Se corren semanas enteras para que acaben en la última sin mover los lunes de sitio. */
function informes() {
  const d0 = new Date(`${DATOS.fecha}T12:00`),
    semanas = Math.max(0, Math.floor((fecha(0) - d0) / 6048e5)),
    noches = DATOS.informes.noches.map((n, i, l) => {
      const f = new Date(d0);
      f.setDate(f.getDate() + semanas * 7 + i - l.length);
      return { ...n, fecha: larga(f) };
    });
  return { ...DATOS.informes, noches };
}
const PAG = {
  sala: ["sala", (n) => ({ e: escena(+n || 0), m: n ? mesa(n) : null })],
  reservas: ["reservas", (_, q) => ({ r: reservas(q) })],
  cocina: ["cocina", (_, q) => ({ k: cocina(q.partida), cocina_quien: puede("cocinar") })],
  carta: ["carta", () => ({ c: carta() })],
  caja: ["caja", () => ({ j: caja() })],
  informes: ["informes", () => ({ i: informes() })],
};
const cab = () => ({
  papel: P(),
  secciones: DATOS.secciones.filter(([k]) => puede(k)).map(([clave, nombre]) => ({ clave, nombre })),
  papeles: Object.entries(DATOS.papeles).map(([clave, p]) => ({ clave, titulo: p.titulo })),
});
/** Hace de servidor: recibe lo que pediría HTMX y devuelve el trozo de página. */
function sirve(metodo, url, q) {
  const u = new URL(url, "http://x"),
    [a, b, c] = u.pathname.split("/").filter(Boolean),
    Q = { ...Object.fromEntries(u.searchParams), ...q };
  let cambia = false,
    html;
  const papelito = (n, aviso, abre) => {
      cambia = true;
      return R("partes/mesa", { m: mesa(n, aviso, abre) });
    },
    prueba = (f) => {
      try {
        f();
        return "";
      } catch (e) {
        if (e instanceof No) return e.message;
        throw e;
      }
    };
  if (a === "sala" && b === "escena")
    html = R("partes/escena", { e: escena(+(document.querySelector("#cuenta [data-mesa]")?.dataset.mesa ?? 0)) });
  else if (a === "sala" && !c) html = papelito(b);
  else if (a === "sala")
    html = papelito(
      b,
      prueba(() => {
        const k = abierta(b);
        if (c !== "sentar" && !k) no("Esta mesa ya está libre.");
        EN_MESA[c](b, Q, k);
      }),
      c === "apuntar",
    );
  else if (a === "linea" && c === "lista") {
    const [, x] = linea(b);
    if (x.estado === "cocina") x.estado = "lista";
    html = R("partes/comandas", { k: cocina(Q.partida), cocina_quien: puede("cocinar") });
  } else if (a === "linea") {
    const [k, x] = linea(b);
    html = papelito(
      k.mesa,
      prueba(() => {
        if (c === "nota") x.nota = (Q.nota ?? "").trim().slice(0, 60);
        else if (x.estado === "apuntada") k.lineas.splice(k.lineas.indexOf(x), 1);
        else if (x.estado === "cocina") {
          x.estado = "anulada";
          plato(x.plato).receta.forEach(([i, n]) => (ing(i).raciones += n));
          apunta(`Mesa ${k.mesa}: se anula ${x.nombre}`);
        }
      }),
    );
  } else if (a === "reservas" && !b) html = R("partes/reservas", { r: reservas(Q) });
  else if (a === "reservas" && b === "nueva") {
    let hecha;
    const e = prueba(() => {
      const n = (Q.nombre ?? "").trim();
      if (n.length < 2) no("Escribe a nombre de quién va.");
      if (!mesasPara(+Q.gente, +Q.desde, +Q.dia).some((m) => m.numero == Q.mesa))
        no(`La mesa ${Q.mesa} no estará libre a las ${hora(+Q.desde)}.`);
      const t = +Q.desde + Q.dia * 1440;
      hecha = {
        id: ++sig,
        mesa: +Q.mesa,
        nombre: n,
        personas: +Q.gente,
        desde: t,
        hasta: t + dura(+Q.gente),
        nota: Q.nota ?? "",
        estado: "pendiente",
      };
      D.reservas.push(hecha);
      apunta(`Reserva de ${n}, ${Q.gente} a las ${hora(+Q.desde)}`);
    });
    html = R("partes/reservas", { r: e ? reservas(Q, e, null, Q.nombre) : reservas(Q, "", 0, "", hecha) });
  } else if (a === "reservas") {
    const r = D.reservas.find((r) => r.id == b),
      e = prueba(() => {
        if (r.estado !== "pendiente") no("Esa reserva ya no está pendiente.");
        if (c === "mover") {
          r.mesa = +Q.mesa;
          apunta(`${r.nombre} pasa a la mesa ${r.mesa}`);
        } else if (c === "llega") {
          if (abierta(r.mesa)) no(`La mesa ${r.mesa} ya está ocupada.`);
          EN_MESA.sentar(r.mesa, { gente: r.personas }, null, r.nombre);
          r.estado = "sentada";
        } else {
          r.estado = "anulada";
          apunta(`Se anula la reserva de ${r.nombre}`);
        }
      });
    html = Q.dia !== undefined ? R("partes/reservas", { r: reservas(Q, e) }) : papelito(r.mesa, e);
  } else if (a === "cocina") html = R("partes/comandas", { k: cocina(Q.partida), cocina_quien: puede("cocinar") });
  else if (a === "carta") {
    const p = plato(b);
    let e = "";
    if ("en_carta" in Q) {
      p.en_carta = Q.en_carta === "1";
      apunta(`${p.nombre} ${p.en_carta ? "vuelve a la carta" : "sale de la carta"}`);
    }
    if ("precio" in Q) {
      const v = Math.round(parseFloat(Q.precio.replace(",", ".")) * 100);
      if (!(v > 0 && v <= 1e5)) e = "Escribe un precio mayor que cero.";
      else if (v !== p.precio) {
        apunta(`${p.nombre} pasa de ${dinero(p.precio)} a ${dinero(v)}`);
        p.precio = v;
      }
    }
    html = R("partes/carta", { c: carta(e) });
  } else if (a === "despensa") {
    ing(b).raciones += 10;
    apunta(`Entran 10 raciones de ${ing(b).nombre.toLowerCase()}`);
    html = R("partes/carta", { c: carta() });
  } else if (a === "caja")
    html = R("partes/caja", {
      j: caja(
        prueba(() => {
          const v = Math.round(parseFloat((Q.contado ?? "").replace(",", ".")) * 100);
          if (!(v >= 0)) no("Escribe cuánto efectivo has contado.");
          D.cerrado = seg();
          D.contado = v;
          apunta("Caja cerrada");
        }),
      ),
    });
  return { html, cambia };
}
window.XMLHttpRequest = class extends EventTarget {
  upload = new EventTarget();
  status = 0;
  response = "";
  responseText = "";
  readyState = 0;
  h = {};
  open(m, u) {
    this.m = m;
    this.u = u;
    this.responseURL = "http://x" + u;
  }
  overrideMimeType() {}
  setRequestHeader() {}
  abort() {}
  getAllResponseHeaders() {
    return Object.entries(this.h)
      .map(([k, v]) => `${k}: ${v}`)
      .join("\r\n");
  }
  getResponseHeader(k) {
    return this.h[Object.keys(this.h).find((x) => x.toLowerCase() === k.toLowerCase())] ?? null;
  }
  send(b) {
    setTimeout(() => {
      const q =
          b instanceof FormData || b instanceof URLSearchParams
            ? Object.fromEntries(b)
            : typeof b === "string"
              ? Object.fromEntries(new URLSearchParams(b))
              : {},
        r = sirve(this.m, this.u, q);
      this.status = 200;
      this.readyState = 4;
      this.response = this.responseText = r.html;
      if (r.cambia) this.h["HX-Trigger"] = "sala-cambia";
      this.onload?.();
      this.dispatchEvent(new Event("loadend"));
    }, 30);
  }
};
history.pushState = history.replaceState = () => {};
htmx.config.historyEnabled = false;
htmx.config.allowEval = false;
function pagina(ruta) {
  const u = new URL(ruta, "http://x");
  let [a, b] = u.pathname.split("/").filter(Boolean);
  if (!a) a = cab().secciones[0].clave;
  const [t, f] = PAG[a];
  document.body.className = "en-" + a;
  document.body.innerHTML = puede(a)
    ? R(t, { ...cab(), seccion: a, ...f(b, Object.fromEntries(u.searchParams)) })
    : R("no", { ...cab(), seccion: "" });
  htmx.process(document.body);
  window.vistaNueva?.();
  scrollTo(0, 0);
}
document.addEventListener("click", (e) => {
  const l = e.target.closest("a[href]");
  if (!l || e.defaultPrevented || /^http/.test(l.getAttribute("href"))) return;
  e.preventDefault();
  if (!l.hasAttribute("hx-get") && !l.hasAttribute("data-cierra") && l.getAttribute("href")[0] !== "#")
    pagina(l.getAttribute("href"));
});
document.addEventListener("submit", (e) => {
  const a = e.target.getAttribute("action") ?? "";
  if (e.target.hasAttribute("hx-post")) return;
  e.preventDefault();
  if (a === "/papel/") {
    papel = new FormData(e.target).get("papel");
    pagina("/");
  } else if (a === "/reiniciar/") {
    nace();
    pagina("/");
  }
});
nace();
setInterval(() => m0() > 300 && (nace(), pagina("/")), 3e4);
pagina("/");
