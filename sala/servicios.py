"""Lo que puede pasar en el restaurante. Las vistas solo traducen; las reglas viven aquí."""

from collections import Counter

from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.utils import timezone

from .models import Cuenta, Ingrediente, Linea, Mesa, Pago, Plato, Receta, Reserva, Suceso
from .reloj import FIN, ahora, hora, minuto, momento


class NoSePuede(Exception):
    """Mensaje pensado para quien está trabajando."""


def _apunta(local, texto):
    Suceso.objects.create(local=local, cuando=timezone.now(), quien=getattr(local, "quien", ""), texto=texto)


def dinero(c):
    entero, resto = divmod(c, 100)
    if entero >= 10_000:
        entero = f"{entero:,}".replace(",", "\u00a0")
    return f"{entero}{f',{resto:02}' if resto else ''}\u00a0$"


def sentar(mesa: Mesa, comensales: int, nombre: str = "") -> Cuenta:
    if not 1 <= comensales <= mesa.sillas:
        raise NoSePuede(f"En la mesa {mesa.numero} caben {mesa.sillas}.")
    if mesa.local.cerrado:
        raise NoSePuede("La caja de esta noche ya está cerrada.")
    try:
        with transaction.atomic():
            cuenta = Cuenta.objects.create(mesa=mesa, comensales=comensales, nombre=nombre, atiende=getattr(mesa.local, "quien", ""), abierta=timezone.now())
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
def cobrar(local, cuenta_id, entre: int = 1, propina: int = 0, medio: str = Pago.Medio.TARJETA) -> Cuenta:
    """Cobra una parte de lo que queda. Cuando no queda nada, la mesa se libera."""
    cuenta = _abierta(cuenta_id, local)
    if cuenta.lineas.filter(estado__in=[Linea.Estado.APUNTADA, Linea.Estado.COCINA, Linea.Estado.LISTA]).exists():
        raise NoSePuede("Quedan platos por servir. Sírvelos o quítalos antes de cobrar.")
    queda = pendiente(cuenta)
    if queda > 0:
        importe = partes(queda, max(1, min(entre, 12)))[0]
        Pago.objects.create(cuenta=cuenta, importe=importe, propina=max(0, propina), medio=medio if medio in Pago.Medio.values else Pago.Medio.TARJETA, hecho=timezone.now())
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


@transaction.atomic
def servir(local, cuenta_id) -> int:
    """Lleva a la mesa todo lo que cocina ha dejado listo."""
    cuenta = _abierta(cuenta_id, local)
    n = cuenta.lineas.filter(estado=Linea.Estado.LISTA).update(estado=Linea.Estado.SERVIDA)
    if n:
        _apunta(local, f"Mesa {cuenta.mesa.numero}: {n} {'platos servidos' if n > 1 else 'plato servido'}")
    return n


@transaction.atomic
def meter_prisa(local, cuenta_id):
    """Pone delante en la cocina lo que esta mesa lleva esperando."""
    cuenta = _abierta(cuenta_id, local)
    if not cuenta.lineas.filter(estado=Linea.Estado.COCINA).update(prisa=True):
        raise NoSePuede("Cocina ya no tiene nada de esta mesa.")
    _apunta(local, f"Mesa {cuenta.mesa.numero}: se avisa a cocina")
    return cuenta


# ── Reservas ──


def dura(personas: int) -> int:
    """Minutos que suele durar una mesa. Los grupos grandes se alargan."""
    return 95 if personas <= 2 else 115 if personas <= 4 else 135


def fin_previsto(local, cuenta) -> int:
    """A qué minuto de la noche se librará la mesa. Si ya se ha pasado de su hora, se le dan diez minutos más."""
    return max(minuto(local, cuenta.abierta) + dura(cuenta.comensales), ahora(local) + 10)


def mesas_para(local, personas: int, desde: int, dia: int = 0, sin=None) -> list[Mesa]:
    """Mesas donde caben y que estarán libres. Primero la más pequeña, para no gastar una de seis en una pareja."""
    a, b = momento(local, desde, dia), momento(local, desde + dura(personas), dia)
    ocupadas = set(Reserva.objects.filter(mesa__local=local, estado=Reserva.Estado.PENDIENTE, desde__lt=b, hasta__gt=a).exclude(pk=sin).values_list("mesa_id", flat=True))
    if dia == 0:
        ocupadas |= {c.mesa_id for c in Cuenta.objects.filter(mesa__local=local, cerrada__isnull=True) if fin_previsto(local, c) > desde}
    return sorted((m for m in local.mesas.all() if m.sillas >= personas and m.pk not in ocupadas), key=lambda m: (m.sillas, m.numero))


def reservar(local, numero: int, nombre: str, personas: int, desde: int, dia: int = 0, nota: str = "") -> Reserva:
    nombre = nombre.strip()[:40]
    mesa = local.mesas.filter(numero=numero).first()
    if mesa is None:
        raise NoSePuede("Esa mesa no existe.")
    if len(nombre) < 2:
        raise NoSePuede("Escribe a nombre de quién va.")
    if not 1 <= personas <= mesa.sillas:
        raise NoSePuede(f"En la mesa {numero} caben {mesa.sillas}.")
    if not 0 <= dia <= 13 or not 0 <= desde <= FIN - 60 or (dia == 0 and desde < ahora(local)):
        raise NoSePuede("Esa hora ya ha pasado o el restaurante está cerrado.")
    if mesa not in mesas_para(local, personas, desde, dia):
        raise NoSePuede(f"La mesa {numero} no estará libre a las {hora(desde)}.")
    try:
        with transaction.atomic():
            r = Reserva.objects.create(mesa=mesa, nombre=nombre, personas=personas, desde=momento(local, desde, dia), hasta=momento(local, desde + dura(personas), dia), nota=nota.strip()[:80])
    except IntegrityError:
        raise NoSePuede(f"Alguien acaba de reservar la mesa {numero} a esa hora.") from None
    _apunta(local, f"Reserva de {nombre}, {personas} a las {hora(desde)}")
    return r


def _reserva(local, pk) -> Reserva:
    r = Reserva.objects.select_for_update(of=("self",)).select_related("mesa").filter(pk=pk, mesa__local=local, estado=Reserva.Estado.PENDIENTE).first()
    if r is None:
        raise NoSePuede("Esa reserva ya no está pendiente.")
    return r


@transaction.atomic
def mover_reserva(local, pk, numero: int) -> Reserva:
    r = _reserva(local, pk)
    dia = (r.desde - local.creado).days if r.desde > momento(local, FIN) else 0
    libre = next((m for m in mesas_para(local, r.personas, minuto(local, r.desde) - dia * 1440, dia, sin=r.pk) if m.numero == numero), None)
    if libre is None:
        raise NoSePuede(f"La mesa {numero} no estará libre a esa hora.")
    r.mesa = libre
    r.save(update_fields=["mesa"])
    _apunta(local, f"{r.nombre} pasa a la mesa {numero}")
    return r


@transaction.atomic
def anular_reserva(local, pk):
    r = _reserva(local, pk)
    r.estado = Reserva.Estado.ANULADA
    r.save(update_fields=["estado"])
    _apunta(local, f"Se anula la reserva de {r.nombre}")


@transaction.atomic
def llega_reserva(local, pk) -> Cuenta:
    r = _reserva(local, pk)
    if r.desde > momento(local, FIN):
        raise NoSePuede("Esa reserva es de otro día.")
    mesa = local.mesas.get(pk=r.mesa_id)
    cuenta = sentar(mesa, r.personas, r.nombre)
    r.estado = Reserva.Estado.SENTADA
    r.save(update_fields=["estado"])
    return cuenta


# ── Cierre ──


def efectivo(local) -> int:
    return Pago.objects.filter(cuenta__mesa__local=local, medio=Pago.Medio.EFECTIVO).aggregate(s=Sum(F("importe") + F("propina")))["s"] or 0


@transaction.atomic
def cerrar_noche(local, contado: int) -> int:
    """Cierra la caja y devuelve la diferencia entre lo contado y lo que debería haber."""
    bloqueado = type(local).objects.select_for_update().get(pk=local.pk)
    if bloqueado.cerrado:
        raise NoSePuede("La caja ya está cerrada.")
    abiertas = Cuenta.objects.filter(mesa__local=local, cerrada__isnull=True).count()
    if abiertas:
        raise NoSePuede(f"{'Queda 1 mesa' if abiertas == 1 else f'Quedan {abiertas} mesas'} por cobrar.")
    if not 0 <= contado <= 10_000_000:
        raise NoSePuede("Escribe cuánto efectivo has contado.")
    local.cerrado, local.contado = timezone.now(), contado
    local.save(update_fields=["cerrado", "contado"])
    _apunta(local, "Caja cerrada")
    return contado - efectivo(local)
