// En pantallas estrechas la mesa queda debajo del plano: al elegir una, se baja hasta ella.
document.addEventListener("htmx:afterSettle", (e) => {
  const desde = e.detail.requestConfig?.elt;
  if (desde?.classList.contains("mesa") && matchMedia("(max-width: 1080px)").matches) document.getElementById("mesa").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
});
