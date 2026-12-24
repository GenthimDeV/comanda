"""Prepara lo que se ve. Las plantillas reciben diccionarios ya cocinados y no consultan la base."""

from collections import Counter, defaultdict
from datetime import timedelta

from django.db.models import Count, Prefetch, Q, Sum
from django.utils import timezone

from .models import Cuenta, Ingrediente, Linea, Pago, Plato
from .servicios import dinero, partes

E = Linea.Estado
ETIQUETA = {"libre": "Libre", "nueva": "Sin pedir", "esperando": "Esperando", "tarde": "Esperan de más", "listo": "Para servir", "comiendo": "Comiendo", "cuenta": "Piden la cuenta"}


def _minutos(desde, ahora):
    return max(0, int((ahora - desde).total_seconds() // 60)) if desde else 0


def _abiertas(local):
    return Cuenta.objects.filter(mesa__local=local, cerrada__isnull=True).select_related("mesa").prefetch_related(Prefetch("lineas", Linea.objects.exclude(estado=E.ANULADA).select_related("plato")), "pagos")


def _estado(cuenta, lineas, ahora):
    en_cocina = [x for x in lineas if x.estado == E.COCINA]
    if any(x.estado == E.LISTA for x in lineas):
        return "listo"
    if any(_minutos(x.mandada, ahora) > x.plato.minutos + 5 for x in en_cocina):
        return "tarde"
    if en_cocina:
        return "esperando"
    if cuenta.piden_cuenta:
        return "cuenta"
    return "comiendo" if any(x.estado == E.SERVIDA for x in lineas) else "nueva"


def plano(local, elegida=None):
    ahora, abiertas = timezone.now(), {c.mesa_id: c for c in _abiertas(local)}
    mesas, avisos = [], Counter()
    for m in local.mesas.all():
        c = abiertas.get(m.pk)
        lineas = list(c.lineas.all()) if c else []
        estado = _estado(c, lineas, ahora) if c else "libre"
        avisos[estado] += 1
        mesas.append({
            "numero": m.numero, "sillas": m.sillas, "estado": estado, "etiqueta": ETIQUETA[estado], "elegida": m.numero == elegida, "gente": c.comensales if c else 0,
            "minutos": _minutos(c.abierta, ahora) if c else 0, "platos": [x.plato.dibujo for x in lineas if x.estado == E.SERVIDA][-6 if m.sillas > 4 else -4:],
        })
    return {"mesas": mesas, "libres": avisos["libre"], "por_servir": avisos["listo"], "tarde": avisos["tarde"], "piden": avisos["cuenta"]}


def disponibles(local):
    """Cuántas raciones se pueden hacer de cada plato con lo que hay."""
    return {p.pk: min((r.ingrediente.raciones // r.cantidad for r in p.receta.all()), default=99) for p in Plato.objects.filter(local=local).prefetch_related("receta__ingrediente")}


def mesa(local, numero, aviso=""):
    m = local.mesas.filter(numero=numero).first()
    if m is None:
        return None
    ahora, c = timezone.now(), next((c for c in _abiertas(local) if c.mesa_id == m.pk), None)
    base = {"numero": numero, "sillas": m.sillas, "aviso": aviso, "abierta": c is not None}
    if c is None:
        return base | {"opciones": list(range(1, m.sillas + 1))}
    lineas, quedan, usados = list(c.lineas.all()), disponibles(local), Counter()
    for x in lineas:
        if x.estado == E.APUNTADA:
            usados[x.plato_id] += 1
    vista = [{"id": x.pk, "nombre": x.nombre, "precio": dinero(x.precio), "nota": x.nota, "estado": x.estado, "etiqueta": x.get_estado_display(), "minutos": _minutos(x.mandada, ahora), "dibujo": x.plato.dibujo} for x in lineas]
    carta = defaultdict(list)
    for p in Plato.objects.filter(local=local, en_carta=True):
        hay = quedan[p.pk] - usados[p.pk]
        carta[p.grupo].append({"id": p.pk, "nombre": p.nombre, "precio": dinero(p.precio), "dibujo": p.dibujo, "agotado": hay <= 0, "quedan": hay if 0 < hay <= 3 else 0, "van": usados[p.pk]})
    suma = sum(x.precio for x in lineas if x.estado != E.APUNTADA)
    falta = suma - sum(p.importe for p in c.pagos.all())
    pendientes = any(x.estado in (E.APUNTADA, E.COCINA, E.LISTA) for x in lineas)
    return base | {
        "cuenta": c.pk, "gente": c.comensales, "minutos": _minutos(c.abierta, ahora), "piden": c.piden_cuenta,
        "apuntadas": [x for x in vista if x["estado"] == E.APUNTADA], "resto": [x for x in vista if x["estado"] != E.APUNTADA], "carta": [{"nombre": g, "platos": ps} for g, ps in carta.items()],
        "total": dinero(suma), "falta": dinero(falta), "hay_pagos": falta != suma, "cobrable": bool(lineas) and not pendientes, "vacia": not lineas,
        "partes": [{"n": n, "texto": "Todo" if n == 1 else f"Entre {n}", "importe": dinero(partes(falta, n)[0])} for n in sorted({1, 2, 3, c.comensales}) if n <= max(c.comensales, 1)] if falta > 0 else [],
    }


PARTIDAS = [("", "Todo"), *Plato.Partida.choices]


def cocina(local, partida=""):
    ahora, tickets, suma = timezone.now(), {}, Counter()
    lineas = Linea.objects.filter(cuenta__mesa__local=local, cuenta__cerrada__isnull=True, estado__in=[E.COCINA, E.LISTA]).select_related("plato", "cuenta__mesa").order_by("mandada", "id")
    cuantas = Counter(x.plato.partida for x in lineas if x.estado == E.COCINA)
    for x in lineas:
        if partida and x.plato.partida != partida:
            continue
        t = tickets.setdefault((x.cuenta_id, x.mandada), {"mesa": x.cuenta.mesa.numero, "gente": x.cuenta.comensales, "minutos": _minutos(x.mandada, ahora), "margen": 0, "lineas": [], "faltan": 0})
        t["lineas"].append({"id": x.pk, "nombre": x.nombre, "nota": x.nota, "dibujo": x.plato.dibujo, "lista": x.estado == E.LISTA})
        if x.estado == E.COCINA:
            t["faltan"] += 1
            t["margen"] = max(t["margen"], t["minutos"] - x.plato.minutos)
            suma[x.nombre] += 1
    vista = [t | {"nivel": "hecho" if not t["faltan"] else "tarde" if t["margen"] > 5 else "justo" if t["margen"] > 0 else "bien"} for t in tickets.values()]
    vista.sort(key=lambda t: t["faltan"] == 0)
    return {"tickets": vista, "partida": partida, "partidas": [{"id": k, "nombre": n, "cuantas": cuantas[k] if k else sum(cuantas.values()), "activa": k == partida} for k, n in PARTIDAS], "suma": [{"nombre": n, "veces": v} for n, v in suma.most_common(6)]}


def carta(local, aviso=""):
    quedan, platos, bajos = disponibles(local), [], 0
    for p in Plato.objects.filter(local=local).prefetch_related("receta__ingrediente"):
        coste = sum(r.ingrediente.coste * r.cantidad for r in p.receta.all())
        platos.append({"id": p.pk, "nombre": p.nombre, "dibujo": p.dibujo, "precio": f"{p.precio / 100:.2f}".replace(".", ","), "en_carta": p.en_carta, "quedan": quedan[p.pk], "coste": dinero(coste), "margen": round((p.precio - coste) / p.precio * 100), "lleva": ", ".join(r.ingrediente.nombre.lower() for r in p.receta.all())})
    despensa = []
    for i in Ingrediente.objects.filter(local=local):
        bajo = i.raciones <= i.minimo
        bajos += bajo
        despensa.append({"id": i.pk, "nombre": i.nombre, "raciones": i.raciones, "bajo": bajo, "nivel": min(100, round(i.raciones / (i.minimo * 4) * 100))})
    despensa.sort(key=lambda i: (not i["bajo"], i["nombre"]))
    return {"platos": platos, "despensa": despensa, "bajos": bajos, "aviso": aviso}


def caja(local):
    ahora = timezone.localtime()
    desde = ahora - timedelta(hours=12)
    pagos = list(Pago.objects.filter(cuenta__mesa__local=local, hecho__gte=desde).select_related("cuenta"))
    vendido, propinas, cuentas = sum(p.importe for p in pagos), sum(p.propina for p in pagos), {p.cuenta_id: p.cuenta.comensales for p in pagos}
    horas = Counter()
    for p in pagos:
        horas[timezone.localtime(p.hecho).replace(minute=0, second=0, microsecond=0)] += p.importe
    tramo = [ahora.replace(minute=0, second=0, microsecond=0) - timedelta(hours=h) for h in range(7, -1, -1)]
    techo = max([horas[h] for h in tramo] + [1])
    ranking = Linea.objects.filter(cuenta__mesa__local=local, estado=E.SERVIDA, mandada__gte=desde).values("nombre", "plato__dibujo").annotate(veces=Count("id"), total=Sum("precio")).order_by("-total")[:6]
    mejor = ranking[0]["total"] if ranking else 1
    abiertas = Linea.objects.filter(cuenta__mesa__local=local, cuenta__cerrada__isnull=True).exclude(Q(estado=E.ANULADA) | Q(estado=E.APUNTADA)).aggregate(s=Sum("precio"))["s"] or 0
    gente = sum(cuentas.values())
    return {
        "vendido": dinero(vendido), "propinas": dinero(propinas), "cuentas": len(cuentas), "por_persona": dinero(round(vendido / gente)) if gente else dinero(0), "abiertas": dinero(abiertas),
        "horas": [{"hora": f"{h.hour} h", "importe": dinero(round(horas[h], -2)), "alto": round(horas[h] / techo * 100)} for h in tramo],
        "ranking": [{"nombre": r["nombre"], "dibujo": r["plato__dibujo"], "veces": r["veces"], "total": dinero(r["total"]), "ancho": round(r["total"] / mejor * 100)} for r in ranking],
        "sucesos": [{"hora": f"{timezone.localtime(s.cuando):%H:%M}".lstrip("0"), "texto": s.texto} for s in local.sucesos.all()[:14]],
    }
