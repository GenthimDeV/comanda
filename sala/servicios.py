"""Lo que puede pasar en el restaurante. Las vistas solo traducen; las reglas viven aquí."""

from collections import Counter

from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.utils import timezone

from .models import Cuenta, Ingrediente, Linea, Mesa, Pago, Plato, Receta, Suceso


class NoSePuede(Exception):
    """Mensaje pensado para quien está trabajando."""


def _apunta(local, texto):
    Suceso.objects.create(local=local, cuando=timezone.now(), texto=texto)


def dinero(c):
    entero, resto = divmod(c, 100)
    return f"{entero}{f',{resto:02}' if resto else ''}\u00a0$"


def sentar(mesa: Mesa, comensales: int) -> Cuenta:
    if not 1 <= comensales <= mesa.sillas:
        raise NoSePuede(f"En la mesa {mesa.numero} caben {mesa.sillas}.")
    try:
        with transaction.atomic():
            cuenta = Cuenta.objects.create(mesa=mesa, comensales=comensales, abierta=timezone.now())
    except IntegrityError:
        raise NoSePuede(f"La mesa {mesa.numero} ya está ocupada.") from None
    _apunta(mesa.local, f"Mesa {mesa.numero}: se sientan {comensales}")
    return cuenta


def _abierta(cuenta_id, local) -> Cuenta:
    """Bloquea la cuenta mientras se trabaja con ella. Llamar siempre dentro de una transacción."""
    cuenta = Cuenta.objects.select_for_update(of=("self",)).select_related("mesa__local").filter(pk=cuenta_id, mesa__local=local).first()
    if cuenta is None or cuenta.cerrada:
        raise NoSePuede("Esa cuenta ya está cerrada.")
    return cuenta


@transaction.atomic
def apuntar(local, cuenta_id, plato_id) -> Linea:
    cuenta = _abierta(cuenta_id, local)
    plato = Plato.objects.filter(pk=plato_id, local=local, en_carta=True).first()
    if plato is None:
        raise NoSePuede("Ese plato ya no está en la carta.")
    return Linea.objects.create(cuenta=cuenta, plato=plato, nombre=plato.nombre, precio=plato.precio)


@transaction.atomic
def quitar(local, linea_id):
    linea = Linea.objects.select_for_update(of=("self",)).filter(pk=linea_id, cuenta__mesa__local=local).select_related("cuenta__mesa").first()
    if linea is None:
        return None
    if linea.estado == Linea.Estado.APUNTADA:
        cuenta = linea.cuenta
        linea.delete()
        return cuenta
    if linea.estado != Linea.Estado.COCINA:
        raise NoSePuede("Ese plato ya ha salido de cocina. No se puede quitar.")
    # Si aún no se ha terminado, los ingredientes vuelven a la despensa.
    for r in linea.plato.receta.order_by("ingrediente_id"):
        Ingrediente.objects.filter(pk=r.ingrediente_id).update(raciones=F("raciones") + r.cantidad)
    linea.estado = Linea.Estado.ANULADA
    linea.save(update_fields=["estado"])
    _apunta(local, f"Mesa {linea.cuenta.mesa.numero}: se anula {linea.nombre}")
    return linea.cuenta


@transaction.atomic
def anotar(local, linea_id, nota):
    linea = Linea.objects.select_related("cuenta").filter(pk=linea_id, cuenta__mesa__local=local, estado=Linea.Estado.APUNTADA).first()
    if linea is None:
        raise NoSePuede("Ese plato ya está en cocina.")
    linea.nota = nota.strip()[:60]
    linea.save(update_fields=["nota"])
    return linea.cuenta


@transaction.atomic
def mandar(local, cuenta_id) -> int:
    """
    Manda a cocina lo apuntado y gasta sus ingredientes, todo o nada.

    Los ingredientes se bloquean siempre por orden de identificador: dos comandas que comparten
    tomate y pulpo esperan su turno en lugar de quedarse bloqueadas una a la otra.
    """
    cuenta = _abierta(cuenta_id, local)
    lineas = list(cuenta.lineas.filter(estado=Linea.Estado.APUNTADA).select_related("plato"))
    if not lineas:
        raise NoSePuede("No hay nada apuntado.")
    platos = Counter(x.plato_id for x in lineas)
    gasto = Counter()
    for r in Receta.objects.filter(plato_id__in=platos):
        gasto[r.ingrediente_id] += r.cantidad * platos[r.plato_id]
    despensa = {i.pk: i for i in Ingrediente.objects.select_for_update().filter(pk__in=gasto).order_by("pk")}
    faltan = [despensa[k] for k, n in gasto.items() if despensa[k].raciones < n]
    if faltan:
        i = faltan[0]
        raise NoSePuede(f"No llega {i.nombre.lower()}: {'no queda nada' if i.raciones == 0 else f'quedan {i.raciones} raciones'}. Quita algo y vuelve a mandar.")
    for k, n in gasto.items():
        Ingrediente.objects.filter(pk=k).update(raciones=F("raciones") - n)
    ahora = timezone.now()
    Linea.objects.filter(pk__in=[x.pk for x in lineas]).update(estado=Linea.Estado.COCINA, mandada=ahora)
    if cuenta.piden_cuenta:
        Cuenta.objects.filter(pk=cuenta.pk).update(piden_cuenta=False)
    _apunta(local, f"Mesa {cuenta.mesa.numero}: {len(lineas)} {'platos' if len(lineas) > 1 else 'plato'} a cocina")
    return len(lineas)


PASO = {Linea.Estado.COCINA: Linea.Estado.LISTA, Linea.Estado.LISTA: Linea.Estado.SERVIDA}


@transaction.atomic
def pasar(local, linea_id, desde) -> Linea | None:
    """Avanza un plato. `desde` es lo que veía quien pulsó: si otra persona se adelantó, no se avanza dos veces."""
    linea = Linea.objects.select_for_update(of=("self",)).select_related("cuenta__mesa").filter(pk=linea_id, cuenta__mesa__local=local).first()
    if linea is None or linea.estado != desde or desde not in PASO:
        return linea
    linea.estado = PASO[linea.estado]
    if linea.estado == Linea.Estado.LISTA:
        linea.lista = timezone.now()
    linea.save(update_fields=["estado", "lista"])
    return linea


def total(cuenta) -> int:
    return cuenta.lineas.exclude(estado__in=[Linea.Estado.ANULADA, Linea.Estado.APUNTADA]).aggregate(s=Sum("precio"))["s"] or 0


def pendiente(cuenta) -> int:
    return total(cuenta) - (cuenta.pagos.aggregate(s=Sum("importe"))["s"] or 0)


def partes(importe: int, n: int) -> list[int]:
    """Reparte sin perder centavos: 10,00 entre tres son 3,34, 3,33 y 3,33."""
    base, resto = divmod(importe, n)
    return [base + (i < resto) for i in range(n)]


@transaction.atomic
def cobrar(local, cuenta_id, entre: int = 1, propina: int = 0) -> Cuenta:
    """Cobra una parte de lo que queda. Cuando no queda nada, la mesa se libera."""
    cuenta = _abierta(cuenta_id, local)
    if cuenta.lineas.filter(estado__in=[Linea.Estado.APUNTADA, Linea.Estado.COCINA, Linea.Estado.LISTA]).exists():
        raise NoSePuede("Quedan platos por servir. Sírvelos o quítalos antes de cobrar.")
    queda = pendiente(cuenta)
    if queda > 0:
        importe = partes(queda, max(1, min(entre, 12)))[0]
        Pago.objects.create(cuenta=cuenta, importe=importe, propina=max(0, propina), hecho=timezone.now())
        _apunta(local, f"Mesa {cuenta.mesa.numero}: cobrados {dinero(importe)}")
        queda -= importe
    if queda <= 0:
        cuenta.cerrada = timezone.now()
        cuenta.save(update_fields=["cerrada"])
        _apunta(local, f"Mesa {cuenta.mesa.numero}: libre")
    return cuenta


@transaction.atomic
def pedir_cuenta(local, cuenta_id):
    cuenta = _abierta(cuenta_id, local)
    cuenta.piden_cuenta = not cuenta.piden_cuenta
    cuenta.save(update_fields=["piden_cuenta"])
    return cuenta


def reponer(local, ingrediente_id, n):
    hechos = Ingrediente.objects.filter(pk=ingrediente_id, local=local).update(raciones=F("raciones") + n)
    if hechos:
        _apunta(local, f"Entran {n} raciones de {Ingrediente.objects.get(pk=ingrediente_id).nombre.lower()}")


def cambiar_plato(local, plato_id, precio=None, en_carta=None):
    plato = Plato.objects.filter(pk=plato_id, local=local).first()
    if plato is None:
        raise NoSePuede("Ese plato no existe.")
    if precio is not None:
        if not 0 < precio <= 100_000:
            raise NoSePuede("Escribe un precio mayor que cero.")
        if precio != plato.precio:
            _apunta(local, f"{plato.nombre} pasa de {dinero(plato.precio)} a {dinero(precio)}")
        plato.precio = precio
    if en_carta is not None:
        plato.en_carta = en_carta
        _apunta(local, f"{plato.nombre} {'vuelve a la carta' if en_carta else 'sale de la carta'}")
    plato.save()
    return plato
