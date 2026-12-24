"""Un viernes a media cena: mesas a medio comer, la cocina con trabajo y el turno anterior ya cobrado."""

import random
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import Cuenta, Ingrediente, Linea, Local, Mesa, Pago, Plato, Receta, Suceso

DESPENSA = {  # nombre: (raciones, coste, mínimo)
    "Boniato": (26, 40, 6), "Tomate": (30, 55, 8), "Queso fresco": (14, 80, 5), "Anchoa": (22, 60, 6), "Pulpo": (5, 520, 4), "Patata": (40, 25, 8), "Setas": (12, 180, 5), "Arroz": (34, 45, 8),
    "Pollo": (16, 240, 5), "Limón": (38, 15, 10), "Berenjena": (13, 90, 4), "Lubina": (3, 610, 3), "Café": (30, 30, 6), "Huevo": (36, 25, 10), "Piña": (9, 110, 4), "Vino": (24, 160, 6),
}
CARTA = [  # nombre, grupo, partida, precio, minutos, dibujo, ingredientes
    ("Croquetas de boniato", "Para picar", "fuegos", 750, 7, "croquetas", {"Boniato": 1, "Huevo": 1}),
    ("Tomate con queso fresco", "Para picar", "frios", 820, 4, "tomate", {"Tomate": 2, "Queso fresco": 1}),
    ("Gildas", "Para picar", "frios", 540, 3, "gildas", {"Anchoa": 1}),
    ("Pulpo a la brasa", "Platos", "fuegos", 1950, 12, "pulpo", {"Pulpo": 1, "Patata": 1}),
    ("Arroz de setas", "Platos", "fuegos", 1480, 18, "arroz", {"Arroz": 1, "Setas": 1}),
    ("Pollo al limón", "Platos", "fuegos", 1350, 15, "pollo", {"Pollo": 1, "Limón": 1, "Patata": 1}),
    ("Berenjena lacada", "Platos", "fuegos", 1180, 11, "berenjena", {"Berenjena": 1}),
    ("Lubina entera", "Platos", "fuegos", 2300, 16, "lubina", {"Lubina": 1, "Limón": 1}),
    ("Flan de café", "Postres", "postres", 580, 2, "flan", {"Café": 1, "Huevo": 1}),
    ("Piña asada", "Postres", "postres", 640, 6, "pina", {"Piña": 1}),
    ("Limonada", "Bebidas", "barra", 380, 2, "limonada", {"Limón": 1}),
    ("Vino de la casa", "Bebidas", "barra", 450, 1, "vino", {"Vino": 1}),
]
SILLAS = [2, 4, 4, 2, 6, 4, 2, 4, 8, 2, 4, 4]


@transaction.atomic
def nuevo_local() -> Local:
    ahora, r = timezone.now(), random.Random(8)
    Local.objects.filter(pk__in=Local.objects.filter(creado__lt=ahora - timedelta(days=3)).values("pk")[:5]).delete()
    local = Local.objects.create()
    ing = {i.nombre: i for i in Ingrediente.objects.bulk_create(Ingrediente(local=local, nombre=n, raciones=a, coste=c, minimo=m) for n, (a, c, m) in DESPENSA.items())}
    platos = Plato.objects.bulk_create(Plato(local=local, nombre=n, grupo=g, partida=p, precio=c, minutos=m, dibujo=d, orden=i) for i, (n, g, p, c, m, d, _) in enumerate(CARTA))
    Receta.objects.bulk_create(Receta(plato=p, ingrediente=ing[k], cantidad=n) for p, x in zip(platos, CARTA) for k, n in x[6].items())
    mesas = Mesa.objects.bulk_create(Mesa(local=local, numero=i + 1, sillas=s) for i, s in enumerate(SILLAS))
    E = Linea.Estado

    def cuenta(mesa, hace, gente, lineas, cierra=None, pide=False):
        c = Cuenta.objects.create(mesa=mesas[mesa - 1], comensales=gente, abierta=ahora - timedelta(minutes=hace), cerrada=cierra and ahora - timedelta(minutes=cierra), piden_cuenta=pide)
        Linea.objects.bulk_create(Linea(cuenta=c, plato=platos[p], nombre=platos[p].nombre, precio=platos[p].precio, estado=e, nota=nota, mandada=None if e == E.APUNTADA else ahora - timedelta(minutes=m), lista=ahora - timedelta(minutes=max(0, m - platos[p].minutos - 1)) if e in (E.LISTA, E.SERVIDA) else None) for p, e, m, nota in lineas)
        return c

    s, k = E.SERVIDA, E.COCINA
    cuenta(2, 48, 3, [(0, s, 44, ""), (2, s, 44, ""), (4, k, 21, ""), (5, k, 14, "sin patata"), (6, k, 14, ""), (11, s, 44, ""), (11, s, 44, "")])
    cuenta(5, 26, 5, [(1, s, 22, ""), (1, s, 22, ""), (0, s, 22, ""), (3, k, 9, ""), (3, k, 9, ""), (4, k, 9, "muy hecho"), (7, E.LISTA, 18, ""), (10, s, 22, ""), (10, s, 22, "")])
    cuenta(7, 74, 2, [(2, s, 70, ""), (6, s, 58, ""), (5, s, 58, ""), (8, s, 20, ""), (11, s, 70, "")], pide=True)
    cuenta(9, 11, 7, [(0, k, 6, ""), (0, k, 6, ""), (1, E.LISTA, 6, ""), (2, E.LISTA, 6, ""), (11, s, 8, ""), (10, s, 8, ""), (10, s, 8, "")])
    cuenta(12, 4, 2, [(10, E.APUNTADA, 0, ""), (6, E.APUNTADA, 0, "")])
    for i in range(17):  # lo que ya se ha cobrado hoy
        cierra = 50 + i * 22 + r.randrange(12)
        gente = r.choice([2, 2, 3, 4])
        pedidos = [(r.choice([0, 1, 2]), s, cierra + 40, "") for _ in range(gente // 2 + 1)] + [(r.choice([3, 4, 5, 5, 6, 6, 7]), s, cierra + 30, "") for _ in range(gente)] + [(r.choice([8, 9]), s, cierra + 10, "") for _ in range(r.randrange(gente + 1))] + [(r.choice([10, 11]), s, cierra + 40, "") for _ in range(gente)]
        c = cuenta([1, 3, 4, 6, 8, 10, 11][i % 7], cierra + 45, gente, pedidos, cierra)
        importe = sum(platos[p].precio for p, *_ in pedidos)
        Pago.objects.create(cuenta=c, importe=importe, propina=round(importe * r.choice([0, 0.05, 0.1]) / 50) * 50, hecho=c.cerrada)
    Suceso.objects.create(local=local, cuando=ahora - timedelta(minutes=4), texto="Mesa 12: se sientan 2")
    return local
