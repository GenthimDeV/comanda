"""Prepara lo que se ve. Las plantillas reciben diccionarios ya cocinados y no consultan la base."""

import json
from collections import Counter, defaultdict

from django.db.models import Count, Prefetch, Q, Sum
from django.utils import timezone

from .models import Cuenta, Ingrediente, Linea, Pago, Plato, Reserva, VentaDia
from .reloj import FIN, ahora as minuto_actual, fecha, hora, larga, minuto, momento
from .servicios import dinero, dura, efectivo, fin_previsto, mesas_para, partes

E = Linea.Estado


def plural(n, uno, varios):
    return f"{n} {uno if n == 1 else varios}"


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


def _reservas(local, dia=0):
    return list(Reserva.objects.filter(mesa__local=local, estado=Reserva.Estado.PENDIENTE, desde__gte=momento(local, 0, dia), desde__lte=momento(local, FIN, dia)).select_related("mesa"))


def escena(local, papel, elegida=0):
    """La sala ahora mismo: qué mesas están encendidas, qué corre prisa y cómo va la noche."""
    ahora, m0 = timezone.now(), minuto_actual(local)
    abiertas, reservas = {c.mesa_id: c for c in _abiertas(local)}, _reservas(local)
    mesas, voz, gente, bloques = [], [], 0, []
    for c in Cuenta.objects.filter(mesa__local=local, cerrada__gte=momento(local, 0)).select_related("mesa"):
        bloques.append([c.mesa.numero, minuto(local, c.abierta), minuto(local, c.cerrada), c.comensales])
    for r in reservas:
        if r.mesa_id not in abiertas or minuto(local, r.desde) > m0:
            bloques.append([r.mesa.numero, minuto(local, r.desde), minuto(local, r.hasta), r.personas])
    for m in local.mesas.all():
        c, espera = abiertas.get(m.pk), 0
        lineas = list(c.lineas.all()) if c else []
        estado = _estado(c, lineas, ahora) if c else "libre"
        proxima = next((r for r in reservas if r.mesa_id == m.pk), None)
        if c:
            gente += c.comensales
            fin = fin_previsto(local, c)
            bloques.append([m.numero, minuto(local, c.abierta), fin, c.comensales])
            espera = max((_minutos(x.mandada, ahora) for x in lineas if x.estado == E.COCINA), default=0)
            prisa = any(x.prisa for x in lineas if x.estado == E.COCINA)
            if estado == "tarde" and not prisa:
                voz.append((0, -espera, {"antes": f"La mesa {m.numero} lleva", "fuerte": f"{espera} minutos", "despues": "esperando.", "corta": f"La mesa {m.numero} espera de más", "tipo": "mesa", "mesa": m.numero, "accion": "prisa", "boton": "Avisar a cocina"}))
            elif estado == "listo":
                n = sum(x.estado == E.LISTA for x in lineas)
                voz.append((1, 0, {"antes": f"Cocina tiene {plural(n, 'plato listo', 'platos listos')} para la mesa {m.numero}.", "corta": f"Platos listos para la {m.numero}", "tipo": "mesa", "mesa": m.numero, "accion": "servir", "boton": "Ya los llevo"}))
            elif estado == "cuenta" and "cobrar" in papel["puede"]:
                voz.append((3, 0, {"antes": f"La mesa {m.numero} pide la cuenta.", "corta": f"La mesa {m.numero} pide la cuenta", "tipo": "ver", "mesa": m.numero, "boton": "Ver la cuenta"}))
            if proxima and minuto(local, proxima.desde) < fin:
                otras = mesas_para(local, proxima.personas, minuto(local, proxima.desde), sin=proxima.pk)
                voz.append((2, 0, {"antes": f"{proxima.nombre} llega a las {hora(minuto(local, proxima.desde))} y su mesa no se libra hasta las {hora(fin)}.", "corta": f"{proxima.nombre} se queda sin mesa", "tipo": "mover" if otras else "nada", "reserva": proxima.pk, "mesa": otras[0].numero if otras else 0, "boton": f"Darle la mesa {otras[0].numero}" if otras else ""}))
        elif proxima and minuto(local, proxima.desde) <= m0 + 5:
            voz.append((2, 1, {"antes": f"{proxima.nombre} tiene reserva a las {hora(minuto(local, proxima.desde))} en la mesa {m.numero}.", "corta": f"{proxima.nombre} está al llegar", "tipo": "llega", "reserva": proxima.pk, "mesa": m.numero, "boton": "Ya están aquí"}))
        texto = {"tarde": f"{espera} min", "esperando": f"{espera} min", "listo": "Llevar", "cuenta": "Cuenta", "nueva": "Sin pedir"}.get(estado, "")
        if not c and proxima:
            texto = hora(minuto(local, proxima.desde))
        mesas.append({"numero": m.numero, "sillas": m.sillas, "estado": estado, "texto": texto, "elegida": m.numero == elegida, "luz": c is not None, "leer": f"Mesa {m.numero}, {m.sillas} sillas. " + (f"{plural(c.comensales, 'persona', 'personas')}. " if c else "Libre. ") + texto})
    voz.sort(key=lambda v: v[:2])
    return {"mesas": mesas, "voz": [v[2] for v in voz], "gente": plural(gente, "persona a la mesa", "personas a la mesa") if gente else "La sala está vacía", "hora": hora(m0), "minuto": min(m0, FIN), "bloques": json.dumps(bloques), "cerrado": local.cerrado is not None}


def disponibles(local):
    """Cuántas raciones se pueden hacer de cada plato con lo que hay."""
    return {p.pk: min((r.ingrediente.raciones // r.cantidad for r in p.receta.all()), default=99) for p in Plato.objects.filter(local=local).prefetch_related("receta__ingrediente")}


def mesa(local, numero, papel, aviso="", carta_abierta=False):
    m = local.mesas.filter(numero=numero).first()
    if m is None:
        return None
    ahora, c = timezone.now(), next((c for c in _abiertas(local) if c.mesa_id == m.pk), None)
    proxima = next((r for r in _reservas(local) if r.mesa_id == m.pk), None)
    base = {"numero": numero, "sillas": m.sillas, "aviso": aviso, "abierta": c is not None, "proxima": f"{proxima.nombre}, {proxima.personas} a las {hora(minuto(local, proxima.desde))}" if proxima else "", "reserva": proxima.pk if proxima else 0}
    if c is None:
        return base | {"opciones": list(range(1, m.sillas + 1))}
    lineas, quedan, usados = list(c.lineas.all()), disponibles(local), Counter()
    for x in lineas:
        if x.estado == E.APUNTADA:
            usados[x.plato_id] += 1
    # Los platos iguales, en el mismo punto y sin nota, se juntan en una línea.
    grupos = {}
    for x in lineas:
        g = grupos.setdefault((x.plato_id, x.estado, x.nota, x.mandada) if x.estado in (E.SERVIDA, E.LISTA) else x.pk, {"id": x.pk, "nombre": x.nombre, "suma": 0, "veces": 0, "nota": x.nota, "estado": x.estado, "minutos": _minutos(x.mandada, ahora), "tarde": x.estado == E.COCINA and _minutos(x.mandada, ahora) > x.plato.minutos + 5, "dibujo": x.plato.dibujo})
        g["suma"] += x.precio
        g["veces"] += 1
    vista = [g | {"precio": dinero(g["suma"])} for g in grupos.values()]
    carta = defaultdict(list)
    for p in Plato.objects.filter(local=local, en_carta=True):
        hay = quedan[p.pk] - usados[p.pk]
        carta[p.grupo].append({"id": p.pk, "nombre": p.nombre, "precio": dinero(p.precio), "dibujo": p.dibujo, "agotado": hay <= 0, "quedan": hay if 0 < hay <= 3 else 0, "van": usados[p.pk]})
    suma = sum(x.precio for x in lineas if x.estado != E.APUNTADA)
    falta = suma - sum(p.importe for p in c.pagos.all())
    pendientes = any(x.estado in (E.APUNTADA, E.COCINA, E.LISTA) for x in lineas)
    de = lambda *e: [x for x in vista if x["estado"] in e]
    return base | {
        "cuenta": c.pk, "nombre": c.nombre or "Sin reserva", "gente": plural(c.comensales, "persona", "personas"), "desde": hora(minuto(local, c.abierta)), "atiende": c.atiende, "piden": c.piden_cuenta,
        "apuntadas": de(E.APUNTADA), "en_cocina": de(E.COCINA), "listas": de(E.LISTA), "servidas": de(E.SERVIDA), "prisa": any(x.prisa for x in lineas if x.estado == E.COCINA),
        "carta": [{"nombre": g, "platos": ps} for g, ps in carta.items()], "carta_abierta": carta_abierta or not lineas,
        "total": dinero(suma), "falta": dinero(falta), "hay_pagos": falta != suma, "algo": suma > 0, "vacia": not lineas, "puede_cobrar": "cobrar" in papel["puede"], "cobrable": bool(lineas) and not pendientes,
        "partes": [{"n": n, "texto": "Todo" if n == 1 else f"Entre {n}", "importe": dinero(partes(falta, n)[0])} for n in sorted({1, 2, c.comensales}) if n <= max(c.comensales, 1)] if falta > 0 else [],
    }


PARTIDAS = [("", "Todo"), *Plato.Partida.choices]


def cocina(local, partida=""):
    ahora, tickets, suma = timezone.now(), {}, Counter()
    lineas = Linea.objects.filter(cuenta__mesa__local=local, cuenta__cerrada__isnull=True, estado__in=[E.COCINA, E.LISTA]).select_related("plato", "cuenta__mesa").order_by("mandada", "id")
    cuantas = Counter(x.plato.partida for x in lineas if x.estado == E.COCINA)
    for x in lineas:
        if partida and x.plato.partida != partida:
            continue
        t = tickets.setdefault((x.cuenta_id, x.mandada), {"mesa": x.cuenta.mesa.numero, "gente": x.cuenta.comensales, "atiende": x.cuenta.atiende, "minutos": _minutos(x.mandada, ahora), "margen": 0, "lineas": [], "faltan": 0, "prisa": False})
        t["lineas"].append({"id": x.pk, "nombre": x.nombre, "nota": x.nota, "lista": x.estado == E.LISTA})
        if x.estado == E.COCINA:
            t["faltan"] += 1
            t["prisa"] = t["prisa"] or x.prisa
            t["margen"] = max(t["margen"], t["minutos"] - x.plato.minutos)
            suma[x.nombre] += 1
    vista = [t | {"nivel": "hecho" if not t["faltan"] else "tarde" if t["margen"] > 5 else "bien"} for t in tickets.values()]
    vista.sort(key=lambda t: (t["faltan"] == 0, not t["prisa"], -t["minutos"]))
    pendientes = sum(t["faltan"] for t in vista)
    return {"tickets": vista, "partida": partida, "hora": hora(minuto_actual(local)), "frase": f"{plural(pendientes, 'plato', 'platos')} por hacer." if pendientes else "Nada al fuego.", "partidas": [{"id": k, "nombre": n, "cuantas": cuantas[k] if k else sum(cuantas.values()), "activa": k == partida} for k, n in PARTIDAS], "suma": [{"nombre": n, "veces": v} for n, v in suma.most_common(5)]}


def carta(local, papel, aviso=""):
    quedan, grupos, bajos, agotados = disponibles(local), defaultdict(list), 0, 0
    for p in Plato.objects.filter(local=local).prefetch_related("receta__ingrediente"):
        coste, hay = sum(r.ingrediente.coste * r.cantidad for r in p.receta.all()), quedan[p.pk]
        agotados += p.en_carta and hay == 0
        grupos[p.grupo].append({"id": p.pk, "nombre": p.nombre, "dibujo": p.dibujo, "precio": f"{p.precio / 100:.2f}".replace(".", ","), "precio_bonito": dinero(p.precio), "en_carta": p.en_carta, "quedan": hay, "estado": "Fuera de la carta" if not p.en_carta else "Agotado" if not hay else plural(hay, "ración", "raciones"), "poco": p.en_carta and hay <= 5, "margen": round((p.precio - coste) / p.precio * 100), "lleva": ", ".join(r.ingrediente.nombre.lower() for r in p.receta.all())})
    despensa = []
    for i in Ingrediente.objects.filter(local=local):
        bajo = i.raciones <= i.minimo
        bajos += bajo
        despensa.append({"id": i.pk, "nombre": i.nombre, "raciones": i.raciones, "bajo": bajo, "nivel": min(100, round(i.raciones / (i.minimo * 4) * 100))})
    despensa.sort(key=lambda i: (not i["bajo"], i["nombre"]))
    frase = f"{plural(agotados, 'plato agotado', 'platos agotados')}." if agotados else f"Hay que reponer {plural(bajos, 'ingrediente', 'ingredientes')}." if bajos else "La despensa está llena."
    return {"grupos": [{"nombre": g, "platos": ps} for g, ps in grupos.items()], "despensa": despensa, "bajos": bajos, "aviso": aviso, "frase": frase, "precios": "precios" in papel["puede"]}


# ── Reservas ──


def reservas(local, dia, desde, gente, elegida=0, aviso="", nombre="", hecha=None):
    m0, a, b = minuto_actual(local), desde, desde + dura(gente)
    del_dia = _reservas(local, dia)
    orden = [m.numero for m in mesas_para(local, gente, desde, dia)] if dia or desde >= m0 else []
    libres = set(orden)
    ocupan = {r.mesa.numero: r.nombre for r in del_dia if minuto(local, r.desde) - dia * 1440 < b and minuto(local, r.hasta) - dia * 1440 > a}
    mesas = []
    for m in local.mesas.all():
        libre = m.numero in libres
        mesas.append({"numero": m.numero, "luz": libre, "estado": "si" if libre else "libre", "elegida": libre and m.numero == elegida, "texto": "" if libre else ocupan.get(m.numero, "Pequeña" if m.sillas < gente else "Ocupada"), "leer": f"Mesa {m.numero}, {m.sillas} sillas. {'Libre' if libre else 'No disponible'}"})
    cuantas = Counter((minuto(local, d) + 0) // 1440 if minuto(local, d) >= 0 else 0 for d in Reserva.objects.filter(mesa__local=local, estado=Reserva.Estado.PENDIENTE).values_list("desde", flat=True))
    dias = []
    for d in range(7):
        f = fecha(local, d)
        dias.append({"n": d, "nombre": "Hoy" if d == 0 else larga(f).split()[0].capitalize(), "numero": f.day, "activo": d == dia, "cuantas": cuantas[d]})
    horas = [{"minuto": h, "texto": hora(h), "activa": h == desde} for h in range(0, 211, 30) if dia or h >= m0]
    lista = [{"id": r.pk, "hora": hora(minuto(local, r.desde)), "nombre": r.nombre, "personas": r.personas, "mesa": r.mesa.numero, "nota": r.nota} for r in del_dia]
    cuando, n = f"{'hoy' if dia == 0 else 'el ' + larga(fecha(local, dia))} a las {hora(desde)}", len(orden)
    if hecha:
        frase, detalle = f"Mesa {hecha.mesa.numero} reservada para {hecha.nombre}.", f"{plural(gente, 'persona', 'personas')}, {cuando}."
    elif n:
        frase, detalle = f"{plural(n, 'mesa libre', 'mesas libres')} para {gente}.", "Las mesas encendidas están libres."
    else:
        frase, detalle = f"No queda mesa para {gente}.", "Prueba a otra hora o con otro día."
    return {
        "mesas": mesas, "dia": dia, "desde": desde, "hora": hora(desde), "gente": gente, "dias": dias, "horas": horas, "personas": list(range(1, 7)), "elegida": elegida if elegida in libres else 0, "aviso": aviso, "nombre": nombre, "lista": lista,
        "cuando": cuando, "total": plural(sum(r.personas for r in del_dia), "persona", "personas"),
        "frase": frase, "detalle": detalle, "propone": orden[0] if orden and not hecha else 0,
    }


# ── Caja ──


def caja(local, aviso=""):
    pagos = list(Pago.objects.filter(cuenta__mesa__local=local).select_related("cuenta__mesa").order_by("-hecho"))
    vendido, propinas, cuentas = sum(p.importe for p in pagos), sum(p.propina for p in pagos), {p.cuenta_id: p.cuenta.comensales for p in pagos}
    abiertas = Linea.objects.filter(cuenta__mesa__local=local, cuenta__cerrada__isnull=True).exclude(Q(estado=E.ANULADA) | Q(estado=E.APUNTADA)).aggregate(s=Sum("precio"), n=Count("cuenta", distinct=True))
    mesas, gente, en_caja = local.mesas.filter(cuentas__cerrada__isnull=True, cuentas__isnull=False).count(), sum(cuentas.values()), efectivo(local)
    diferencia = local.contado - en_caja if local.cerrado else 0
    return {
        "vendido": dinero(vendido), "tarjeta": dinero(sum(p.importe + p.propina for p in pagos if p.medio == "tarjeta")), "efectivo": dinero(en_caja), "propinas": dinero(propinas), "cuentas": plural(len(cuentas), "mesa cobrada", "mesas cobradas"), "por_persona": dinero(round(vendido / gente)) if gente else dinero(0),
        "abiertas": dinero(abiertas["s"] or 0), "mesas_abiertas": mesas, "faltan": plural(mesas, "mesa por cobrar", "mesas por cobrar"), "aviso": aviso, "fecha": larga(fecha(local)).capitalize(),
        "cerrado": hora(minuto(local, local.cerrado)) if local.cerrado else "", "contado": dinero(local.contado or 0), "diferencia": dinero(abs(diferencia)), "descuadre": "cuadra" if diferencia == 0 else "sobran" if diferencia > 0 else "faltan",
        "pagos": [{"hora": hora(minuto(local, p.hecho)), "mesa": p.cuenta.mesa.numero, "medio": p.get_medio_display().lower(), "importe": dinero(p.importe + p.propina)} for p in pagos[:12]],
        "sucesos": [{"hora": hora(minuto(local, s.cuando)), "quien": s.quien, "texto": s.texto} for s in local.sucesos.all()[:12]],
    }


# ── Informes ──

SEMANA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def informes(local):
    dias = list(local.dias.all())
    if len(dias) < 28:
        return None
    ultimas, previas = dias[-14:], dias[-28:-14]
    ventas, antes = sum(d.ventas for d in ultimas), sum(d.ventas for d in previas)
    techo = max(d.ventas for d in dias)
    paso = next(p for p in (50_000, 100_000, 200_000, 250_000, 500_000, 1_000_000) if techo / p <= 4)
    tope = -(-techo // paso) * paso
    media = {i: round(sum(d.ventas for d in dias if d.fecha.weekday() == i) / max(1, sum(d.fecha.weekday() == i for d in dias))) for i in range(7)}
    floja, fuerte = min(media, key=media.get), max(media, key=media.get)
    platos = [p | {"deja": p["importe"] - p["coste"]} for p in VentaDia.objects.filter(dia__local=local, dia__in=ultimas).values("plato__nombre", "plato__dibujo").annotate(unidades=Sum("unidades"), importe=Sum("importe"), coste=Sum("coste"))]
    platos.sort(key=lambda p: -p["deja"])
    mayor = platos[0]["deja"]
    cambio = round((ventas - antes) / antes * 100)
    return {
        "frase": f"El {SEMANA[floja]} es tu noche más floja.", "detalle": f"Deja un {round((1 - media[floja] / media[fuerte]) * 100)} % menos que el {SEMANA[fuerte]}. Dos semanas suman {dinero(round(ventas, -2))}, un {abs(cambio)} % {'más' if cambio >= 0 else 'menos'} que las dos anteriores.",
        "noches": [{"alto": round(d.ventas / tope * 100), "fecha": larga(d.fecha), "corta": f"{d.fecha.day}/{d.fecha.month}", "ventas": dinero(round(d.ventas, -2)), "personas": plural(d.personas, "persona", "personas"), "vieja": i < 14} for i, d in enumerate(dias)],
        "marcas": [{"alto": round(k * paso / tope * 100), "texto": dinero(k * paso)} for k in range(tope // paso + 1)],
        "semana": [{"dia": SEMANA[i].capitalize(), "ancho": round(media[i] / media[fuerte] * 100), "ventas": dinero(round(media[i], -2)), "floja": i == floja} for i in range(7)],
        "platos": [{"nombre": p["plato__nombre"], "dibujo": p["plato__dibujo"], "unidades": p["unidades"], "deja": dinero(round(p["deja"], -2)), "margen": round(p["deja"] / p["importe"] * 100), "ancho": round(p["deja"] / mayor * 100)} for p in platos],
    }
