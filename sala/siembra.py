"""Una cena a medias: mesas a medio comer, la cocina con trabajo, reservas por llegar y un mes de historia."""

import random
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import Cuenta, Dia, Ingrediente, Linea, Local, Mesa, Pago, Plato, Receta, Reserva, Suceso, VentaDia
from .reloj import momento

DESPENSA = {  # nombre: (raciones, coste, mínimo)
    "Boniato": (26, 40, 6), "Tomate": (30, 55, 8), "Queso fresco": (14, 80, 5), "Anchoa": (22, 60, 6), "Pulpo": (5, 520, 4), "Patata": (40, 25, 8), "Setas": (12, 180, 5), "Arroz": (34, 45, 8),
    "Pollo": (16, 240, 5), "Limón": (38, 15, 10), "Berenjena": (13, 90, 4), "Lubina": (3, 610, 3), "Café": (30, 30, 6), "Huevo": (36, 25, 10), "Piña": (9, 110, 4), "Vino": (24, 160, 6),
}
CARTA = [  # nombre, grupo, partida, precio, minutos, foto, ingredientes
    ("Croquetas de boniato", "Para empezar", "fuegos", 750, 7, "croquetas", {"Boniato": 1, "Huevo": 1}),
    ("Tomate con queso fresco", "Para empezar", "frios", 820, 4, "tomate", {"Tomate": 2, "Queso fresco": 1}),
    ("Gildas", "Para empezar", "frios", 540, 3, "gildas", {"Anchoa": 1}),
    ("Pulpo a la brasa", "Segundos", "fuegos", 1950, 12, "pulpo", {"Pulpo": 1, "Patata": 1}),
    ("Arroz de setas", "Segundos", "fuegos", 1480, 18, "arroz", {"Arroz": 1, "Setas": 1}),
    ("Pollo al limón", "Segundos", "fuegos", 1350, 15, "pollo", {"Pollo": 1, "Limón": 1, "Patata": 1}),
    ("Berenjena lacada", "Segundos", "fuegos", 1180, 11, "berenjena", {"Berenjena": 1}),
    ("Lubina entera", "Segundos", "fuegos", 2300, 16, "lubina", {"Lubina": 1, "Limón": 1}),
    ("Flan de café", "Postres", "postres", 580, 2, "flan", {"Café": 1, "Huevo": 1}),
    ("Piña asada", "Postres", "postres", 640, 6, "pina", {"Piña": 1}),
    ("Limonada", "Bebidas", "barra", 380, 2, "limonada", {"Limón": 1}),
    ("Vino de la casa", "Bebidas", "barra", 450, 1, "vino", {"Vino": 1}),
]
SILLAS = [2, 4, 4, 6, 2, 4, 2, 2, 4, 4, 4, 6]
GUSTO = [8, 9, 7, 4, 8, 9, 5, 3, 7, 4, 10, 14]  # cuánto se pide cada plato
SEMANA = [0.62, 0.68, 0.74, 0.7, 1.12, 1.3, 0.98]  # de lunes a domingo
S, K, L, A = Linea.Estado.SERVIDA, Linea.Estado.COCINA, Linea.Estado.LISTA, Linea.Estado.APUNTADA
ABIERTAS = [  # mesa, se sentaron hace, personas, nombre, atiende, piden la cuenta, [(plato, estado, mandado hace, nota)]
    (1, 30, 2, "Lago", "Iván", False, [(11, S, 27, ""), (11, S, 27, ""), (6, K, 9, ""), (4, K, 9, "")]),
    (2, 60, 4, "Quintana", "Marta", False, [(2, S, 55, ""), (1, S, 55, ""), (11, S, 55, ""), (11, S, 55, ""), (10, S, 55, ""), (5, S, 34, ""), (5, S, 34, ""), (3, S, 34, ""), (6, S, 34, "")]),
    (4, 75, 6, "Castaño", "Marta", False, [(0, S, 68, ""), (0, S, 68, ""), (1, S, 68, ""), (2, S, 68, ""), (11, S, 70, ""), (11, S, 70, ""), (11, S, 70, ""), (10, S, 70, ""), (4, K, 26, ""), (4, K, 26, "Sin queso"), (5, K, 26, ""), (3, K, 26, "")]),
    (5, 95, 2, "Vidal", "Iván", True, [(2, S, 90, ""), (6, S, 70, ""), (5, S, 70, ""), (8, S, 25, ""), (11, S, 90, "")]),
    (6, 40, 4, "", "Marta", False, [(0, S, 34, ""), (1, S, 34, ""), (10, S, 36, ""), (10, S, 36, ""), (11, S, 36, ""), (5, A, 0, ""), (4, A, 0, "Sin queso"), (6, A, 0, "")]),
    (7, 10, 2, "Bravo", "Iván", False, [(11, K, 3, ""), (10, K, 3, "Poco hielo")]),
    (8, 50, 2, "Otero", "Iván", False, [(1, S, 46, ""), (5, S, 32, ""), (6, S, 32, ""), (8, S, 9, ""), (9, S, 9, "")]),
    (10, 65, 4, "Vega", "Marta", False, [(0, S, 60, ""), (2, S, 60, ""), (4, S, 40, ""), (4, S, 40, ""), (5, S, 40, ""), (3, S, 40, ""), (11, S, 60, ""), (11, S, 60, ""), (8, L, 6, ""), (9, L, 6, "")]),
    (11, 20, 3, "Ibarra", "Iván", False, [(10, S, 18, ""), (11, S, 18, ""), (5, K, 12, ""), (4, K, 12, ""), (6, K, 12, "")]),
]
RESERVAS = [  # día, mesa, minuto, personas, nombre, nota
    (0, 2, 180, 3, "Ferrer", ""), (0, 3, 165, 4, "Roig", ""), (0, 5, 195, 2, "Soler", ""), (0, 8, 210, 2, "Salas", "Aniversario"), (0, 10, 195, 4, "Rey", ""), (0, 12, 150, 6, "Montes", "Cumpleaños. Traen su tarta"),
    (1, 4, 120, 6, "Pastor", ""), (1, 2, 90, 4, "Luque", ""), (1, 1, 150, 2, "Navas", "Ventana, si se puede"), (1, 9, 150, 4, "Barrios", ""), (1, 12, 165, 5, "Oliva", ""), (2, 3, 120, 4, "Cano", ""), (2, 4, 150, 6, "Zafra", "Una silla alta"), (2, 7, 60, 2, "Gil", ""),
    (2, 10, 180, 3, "Prieto", ""), (3, 6, 90, 4, "Arce", ""), (3, 5, 120, 2, "Mora", ""), (4, 2, 120, 3, "Sanz", ""), (5, 12, 135, 6, "Bernal", ""), (6, 1, 120, 2, "Pardo", ""),
]


@transaction.atomic
def nuevo_local(vacio=False) -> Local:
    """Monta un restaurante entero. Con `vacio`, sin nadie dentro ni reservas: así parten las pruebas."""
    ahora, r = timezone.now(), random.Random(8)
    Local.objects.filter(pk__in=Local.objects.filter(creado__lt=ahora - timedelta(days=3)).values("pk")[:5]).delete()
    local = Local.objects.create()
    ahora = local.creado
    ing = {i.nombre: i for i in Ingrediente.objects.bulk_create(Ingrediente(local=local, nombre=n, raciones=a, coste=c, minimo=m) for n, (a, c, m) in DESPENSA.items())}
    platos = Plato.objects.bulk_create(Plato(local=local, nombre=n, grupo=g, partida=p, precio=c, minutos=m, dibujo=d, orden=i) for i, (n, g, p, c, m, d, _) in enumerate(CARTA))
    Receta.objects.bulk_create(Receta(plato=p, ingrediente=ing[k], cantidad=n) for p, x in zip(platos, CARTA) for k, n in x[6].items())
    mesas = Mesa.objects.bulk_create(Mesa(local=local, numero=i + 1, sillas=s) for i, s in enumerate(SILLAS))
    if vacio:
        return local
    hace = lambda m: ahora - timedelta(minutes=m)

    def cuenta(mesa, sentados, gente, nombre, atiende, pide, lineas, cierra=None):
        c = Cuenta.objects.create(mesa=mesas[mesa - 1], comensales=gente, nombre=nombre, atiende=atiende, abierta=hace(sentados), cerrada=hace(cierra) if cierra else None, piden_cuenta=pide)
        Linea.objects.bulk_create(Linea(cuenta=c, plato=platos[p], nombre=platos[p].nombre, precio=platos[p].precio, estado=e, nota=nota, mandada=None if e == A else hace(m), lista=hace(max(0, m - platos[p].minutos - 1)) if e in (L, S) else None) for p, e, m, nota in lineas)
        return c

    for x in ABIERTAS:
        cuenta(*x)
    # Lo ya cobrado: primero la comida del mediodía y después las primeras mesas de la cena.
    antes = [(1, 135, 45, 2, "Pardo"), (3, 110, 15, 3, ""), (7, 125, 25, 2, "Luque"), (9, 120, 20, 4, "Etxeberria"), (11, 138, 35, 3, "Cid"), (12, 130, 28, 5, "")]
    antes += [(m, s, s - 75, g, "") for m, s, g in [(2, 480, 4), (4, 470, 5), (6, 460, 3), (1, 455, 2), (8, 440, 2), (10, 430, 4), (5, 400, 2), (3, 390, 4)]]
    for mesa, sentados, cierra, gente, nombre in antes:
        q = [(r.choice([0, 1, 2]), S, sentados - 8, "") for _ in range(gente // 2 + 1)] + [(r.choice([3, 4, 5, 5, 6, 6, 7]), S, sentados - 25, "") for _ in range(gente)] + [(r.choice([8, 9]), S, cierra + 12, "") for _ in range(r.randrange(gente + 1))] + [(r.choice([10, 11]), S, sentados - 5, "") for _ in range(gente)]
        c = cuenta(mesa, sentados, gente, nombre, r.choice(["Iván", "Marta"]), False, q, cierra)
        importe = sum(platos[p].precio for p, *_ in q)
        Pago.objects.create(cuenta=c, importe=importe, propina=round(importe * r.choice([0, 0.05, 0.1]) / 50) * 50, hecho=c.cerrada, medio=r.choice(["tarjeta", "tarjeta", "efectivo"]))
    from .servicios import dura

    Reserva.objects.bulk_create(Reserva(mesa=mesas[m - 1], nombre=n, personas=p, desde=momento(local, t, d), hasta=momento(local, t + dura(p), d), nota=nota) for d, m, t, p, n, nota in RESERVAS)
    # Cuatro semanas de noches ya cerradas, con sus platos.
    costes = [sum(ing[k].coste * n for k, n in x[6].items()) for x in CARTA]
    hoy, filas = timezone.localdate(ahora), []
    dias = [Dia(local=local, fecha=hoy - timedelta(days=d), ventas=0, personas=0) for d in range(28, 0, -1)]
    for i, d in enumerate(dias):
        d.personas = round(74 * SEMANA[d.fecha.weekday()] * (0.94 + i * 0.004) * r.uniform(0.9, 1.1))
        for p, g in enumerate(GUSTO):
            n = max(1, round(d.personas * g / 30 * r.uniform(0.75, 1.25)))
            filas.append((d, VentaDia(plato=platos[p], unidades=n, importe=n * platos[p].precio, coste=n * costes[p])))
            d.ventas += n * platos[p].precio
    Dia.objects.bulk_create(dias)
    for d, f in filas:
        f.dia = d
    VentaDia.objects.bulk_create(f for _, f in filas)
    Suceso.objects.bulk_create(Suceso(local=local, cuando=hace(m), quien=q, texto=t) for m, q, t in [(45, "Iván", "Mesa 1: libre"), (35, "Marta", "Mesa 11: libre"), (26, "Marta", "Mesa 4: 4 platos a cocina"), (25, "Iván", "Mesa 7: libre"), (20, "Nora", "Mesa 9: cobrada"), (15, "Nora", "Mesa 3: cobrada"), (12, "Iván", "Mesa 11: 3 platos a cocina"), (10, "Iván", "Mesa 7: se sientan 2"), (6, "Rosa", "Postres de la mesa 10, listos"), (4, "Iván", "Mesa 5: piden la cuenta"), (3, "Iván", "Mesa 7: 2 platos a cocina")])
    return local
