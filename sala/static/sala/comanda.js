// Lo único que no hace el servidor: mover la noche con la barra y cerrar el papel sin recargar.
(() => {
  const $ = (id) => document.getElementById(id), FIN = 300;
  // La sala se enseña cuando sus dos fotos están enteras (la página las pide con «preload»). Si tardan demasiado, se enseña lo que haya.
  const fotos = [...document.querySelectorAll('link[as="image"]')].filter((l) => matchMedia(l.media).matches).map((l) => Object.assign(new Image(), { src: l.href }).decode().catch(() => {}));
  Promise.race([Promise.all(fotos), new Promise((r) => setTimeout(r, 12000))]).then(() => document.documentElement.classList.remove("espera"));
  let vistos = null; // el aviso que se está leyendo, si no es el primero
  let mirando = null; // la hora elegida en la barra, o nada si se mira el presente
  const datos = () => $("datos")?.dataset, bloques = () => JSON.parse(datos().bloques);
  const hora = (m) => `${(19 + Math.floor(m / 60)) % 24}:${String(m % 60).padStart(2, "0")}`.replace(/^0:/, "24:");

  function curva() {
    const b = bloques(), ahora = +datos().minuto, n = Array.from({ length: 60 }, (_, i) => b.filter((x) => x[1] <= i * 5 && i * 5 < x[2]).reduce((s, x) => s + x[3], 0));
    $("curva").innerHTML = n.map((v, i) => `<rect x="${i * 5 + 0.6}" y="${42 - Math.max(1, v * 0.95)}" width="3.8" height="${Math.max(1, v * 0.95)}" class="${i * 5 <= ahora ? "ya" : ""}"/>`).join("");
    if (mirando === null) $("t").value = ahora;
    $("agu").style.left = `${$("t").value / 3}%`;
  }
  /** Enciende las mesas que había, o que habrá, a la hora elegida. El presente lo pinta el servidor. */
  function pinta() {
    const b = bloques();
    let gente = 0;
    document.querySelectorAll(".mesa[data-n]").forEach((m) => {
      const esta = b.find((x) => x[0] === +m.dataset.n && x[1] <= mirando && mirando < x[2]), luego = b.filter((x) => x[0] === +m.dataset.n && x[1] > mirando).sort((x, y) => x[1] - y[1])[0];
      gente += esta?.[3] ?? 0;
      m.classList.remove("tarde", "esperando", "listo", "cuenta", "nueva", "comiendo", "libre");
      m.classList.add(esta ? "comiendo" : "libre");
      m.querySelector(".t").textContent = !esta && luego ? hora(luego[1]) : "";
      const luz = document.querySelector(`[data-luz="${m.dataset.n}"]`);
      luz.classList.remove("tarde");
      luz.classList.toggle("si", Boolean(esta));
    });
    const antes = mirando < +datos().minuto;
    $("hora").textContent = hora(mirando);
    $("dice").innerHTML = `<div class="aviso"><p class="g">${antes ? "Así estaba la sala." : "Así estará, si nadie se alarga."}</p><p class="p">${gente ? `${gente} personas a la mesa` : "La sala, vacía"}</p></div>`;
    $("gente").textContent = antes ? "Mirando atrás" : "Previsión";
  }
  function vuelve() { mirando = vistos = null; $("ahora").hidden = true; htmx.trigger(document.body, "sala-cambia"); }
  /** Con varios avisos se ve uno y se ofrece el siguiente: así manda siempre lo más urgente. */
  function avisos() {
    const l = [...document.querySelectorAll("#dice .aviso[data-corta]")];
    l.forEach((a, i) => {
      a.hidden = i > 0;
      if (l.length > 1 && !a.querySelector(".otra")) {
        const otro = document.createElement("button"), sig = l[(i + 1) % l.length];
        otro.className = "otra"; otro.type = "button"; otro.textContent = sig.dataset.corta; otro.onclick = () => { a.hidden = true; sig.hidden = false; vistos = sig.dataset.corta; };
        a.querySelector(".fila").append(otro);
      }
    });
    const visto = l.find((a) => a.dataset.corta === vistos);
    if (visto) l.forEach((a) => (a.hidden = a !== visto));
  }
  function repasa() {
    document.body.classList.toggle("con-papel", Boolean(document.querySelector(".papelito .hoja")));
    if (!$("datos")) return;
    if (mirando === null) { $("gente").textContent = datos().gente; avisos(); } else pinta();
    curva();
  }
  document.addEventListener("input", (e) => {
    if (e.target.id !== "t") return;
    const v = +e.target.value;
    if (Math.abs(v - datos().minuto) <= 5) { if (mirando !== null) vuelve(); $("agu").style.left = `${datos().minuto / 3}%`; return; }
    // El texto de arriba guarda el sitio que tenía: así la sala no sube y baja mientras se arrastra. Al volver, el servidor lo pinta de nuevo.
    if (mirando === null) { const voz = document.querySelector(".voz"); voz.style.minHeight = `${voz.offsetHeight}px`; }
    mirando = Math.min(v, FIN); $("ahora").hidden = false; $("agu").style.left = `${v / 3}%`; pinta();
  });
  document.addEventListener("change", (e) => e.target.id === "papel" && e.target.form.requestSubmit());
  document.addEventListener("click", (e) => {
    if (e.target.id === "ahora") vuelve();
    const fuera = matchMedia("(max-width: 760px)").matches && document.body.classList.contains("con-papel") && !e.target.closest(".papelito, .mesa, .boton");
    if (!e.target.closest("[data-cierra]") && !(fuera && $("cuenta"))) return;
    e.preventDefault(); $("cuenta").innerHTML = ""; history.pushState({}, "", "/sala/"); repasa(); htmx.trigger(document.body, "sala-cambia");
  });
  document.addEventListener("keydown", (e) => e.key === "Escape" && document.querySelector(".papelito .cerrar")?.click());
  const dice = (e) => { const n = e.target.closest?.("[data-dice]"); if (n) $("noche-dice").textContent = n.dataset.dice; };
  document.addEventListener("pointerover", dice); document.addEventListener("focusin", dice);
  // Al refrescar no se toca lo que tiene el foco, para no borrar lo que se escribe. En un botón, eso dejaba el texto viejo sobre la acción nueva.
  Idiomorph.defaults.callbacks.beforeNodeMorphed = (viejo, nuevo) => { if (viejo === document.activeElement && viejo.matches("button, a")) viejo.replaceChildren(...nuevo.cloneNode(true).childNodes); };
  // Nada más cambiar el contenido, antes de que se pinte: si no, en cada refresco se veían todos los avisos a la vez y la sala daba un salto.
  document.addEventListener("htmx:afterSwap", repasa);
  document.addEventListener("htmx:afterSettle", repasa);
  document.addEventListener("htmx:beforeRequest", (e) => { if (mirando !== null && e.detail.requestConfig.path.includes("escena")) e.preventDefault(); });
  document.addEventListener("htmx:beforeSwap", (e) => { if (e.detail.xhr.status === 403) location.reload(); });
  repasa();
})();
