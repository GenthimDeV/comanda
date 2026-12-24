import uuid

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeBoundary, RangeOperators
from django.db import models
from django.db.models import F, Func, Q


class Local(models.Model):
    """Cada visita tiene su propio restaurante: nadie le vacía la despensa a nadie."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    creado = models.DateTimeField(auto_now_add=True, db_index=True)
    cerrado = models.DateTimeField(null=True, blank=True, help_text="Cuándo se hizo el cierre de caja")
    contado = models.PositiveIntegerField(null=True, blank=True, help_text="Efectivo contado al cerrar, en centavos")


class Ingrediente(models.Model):
    local = models.ForeignKey(Local, models.CASCADE, related_name="ingredientes")
    nombre = models.CharField(max_length=40)
    raciones = models.PositiveIntegerField()
    minimo = models.PositiveIntegerField(default=4)
    coste = models.PositiveIntegerField(help_text="Centavos por ración")

    class Meta:
        ordering = ["nombre"]
        constraints = [
            models.UniqueConstraint(fields=["local", "nombre"], name="ingrediente_unico"),
            models.CheckConstraint(condition=Q(raciones__gte=0), name="despensa_nunca_negativa"),
        ]


class Plato(models.Model):
    class Partida(models.TextChoices):
        FRIOS = "frios", "Fríos"
        FUEGOS = "fuegos", "Fuegos"
        POSTRES = "postres", "Postres"
        BARRA = "barra", "Barra"

    local = models.ForeignKey(Local, models.CASCADE, related_name="platos")
    nombre = models.CharField(max_length=60)
    grupo = models.CharField(max_length=20)
    partida = models.CharField(max_length=10, choices=Partida)
    precio = models.PositiveIntegerField(help_text="Centavos")
    minutos = models.PositiveSmallIntegerField(help_text="Lo que se tarda en hacerlo")
    dibujo = models.CharField(max_length=20)
    en_carta = models.BooleanField(default=True)
    orden = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["orden"]
        constraints = [models.CheckConstraint(condition=Q(precio__gt=0), name="precio_positivo")]


class Receta(models.Model):
    plato = models.ForeignKey(Plato, models.CASCADE, related_name="receta")
    ingrediente = models.ForeignKey(Ingrediente, models.CASCADE, related_name="usos")
    cantidad = models.PositiveSmallIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["plato", "ingrediente"], name="un_ingrediente_por_plato")]


class Mesa(models.Model):
    local = models.ForeignKey(Local, models.CASCADE, related_name="mesas")
    numero = models.PositiveSmallIntegerField()
    sillas = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["numero"]
        constraints = [models.UniqueConstraint(fields=["local", "numero"], name="mesa_unica")]


class Cuenta(models.Model):
    mesa = models.ForeignKey(Mesa, models.CASCADE, related_name="cuentas")
    comensales = models.PositiveSmallIntegerField()
    abierta = models.DateTimeField()
    cerrada = models.DateTimeField(null=True, blank=True)
    piden_cuenta = models.BooleanField(default=False)
    nombre = models.CharField(max_length=40, blank=True)
    atiende = models.CharField(max_length=20, blank=True)

    class Meta:
        # Lo garantiza la base, no el código: dos camareros no pueden sentar a dos grupos en la misma mesa.
        constraints = [models.UniqueConstraint(fields=["mesa"], condition=Q(cerrada__isnull=True), name="una_cuenta_abierta_por_mesa")]


class Rango(Func):
    function = "TSTZRANGE"
    output_field = DateTimeRangeField()


class Reserva(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Por llegar"
        SENTADA = "sentada", "Ya sentada"
        ANULADA = "anulada", "Anulada"

    mesa = models.ForeignKey(Mesa, models.CASCADE, related_name="reservas")
    nombre = models.CharField(max_length=40)
    personas = models.PositiveSmallIntegerField()
    desde = models.DateTimeField()
    hasta = models.DateTimeField()
    nota = models.CharField(max_length=80, blank=True)
    estado = models.CharField(max_length=10, choices=Estado, default=Estado.PENDIENTE)

    class Meta:
        ordering = ["desde", "id"]
        constraints = [
            # Dos reservas de la misma mesa no pueden solaparse. Lo comprueba PostgreSQL al guardar,
            # así que da igual que dos personas reserven en el mismo instante.
            ExclusionConstraint(name="reservas_sin_solaparse", expressions=[("mesa", RangeOperators.EQUAL), (Rango("desde", "hasta", RangeBoundary()), RangeOperators.OVERLAPS)], condition=Q(estado="pendiente")),
            models.CheckConstraint(condition=Q(hasta__gt=F("desde")), name="reserva_con_duracion"),
        ]


class Linea(models.Model):
    class Estado(models.TextChoices):
        APUNTADA = "apuntada", "Sin mandar"
        COCINA = "cocina", "En cocina"
        LISTA = "lista", "Lista"
        SERVIDA = "servida", "Servida"
        ANULADA = "anulada", "Anulada"

    cuenta = models.ForeignKey(Cuenta, models.CASCADE, related_name="lineas")
    plato = models.ForeignKey(Plato, models.RESTRICT)
    nombre = models.CharField(max_length=60)
    precio = models.PositiveIntegerField()
    nota = models.CharField(max_length=60, blank=True)
    estado = models.CharField(max_length=10, choices=Estado, default=Estado.APUNTADA)
    mandada = models.DateTimeField(null=True, blank=True)
    lista = models.DateTimeField(null=True, blank=True)
    prisa = models.BooleanField(default=False, help_text="La sala ha pedido que salga antes")

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["cuenta", "estado"])]


class Pago(models.Model):
    class Medio(models.TextChoices):
        TARJETA = "tarjeta", "Tarjeta"
        EFECTIVO = "efectivo", "Efectivo"

    cuenta = models.ForeignKey(Cuenta, models.CASCADE, related_name="pagos")
    importe = models.PositiveIntegerField()
    propina = models.PositiveIntegerField(default=0)
    hecho = models.DateTimeField()
    medio = models.CharField(max_length=10, choices=Medio, default=Medio.TARJETA)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(importe__gt=0), name="pago_positivo")]


class Suceso(models.Model):
    """Quién hizo qué. Sirve para resolver el «yo no fui»."""

    local = models.ForeignKey(Local, models.CASCADE, related_name="sucesos")
    cuando = models.DateTimeField()
    quien = models.CharField(max_length=20, blank=True)
    texto = models.CharField(max_length=140)

    class Meta:
        ordering = [F("cuando").desc(), "-id"]


class Dia(models.Model):
    """Una noche ya cerrada, resumida. Los informes leen de aquí y no recorren miles de platos."""

    local = models.ForeignKey(Local, models.CASCADE, related_name="dias")
    fecha = models.DateField()
    ventas = models.PositiveIntegerField()
    personas = models.PositiveIntegerField()

    class Meta:
        ordering = ["fecha"]
        constraints = [models.UniqueConstraint(fields=["local", "fecha"], name="un_resumen_por_dia")]


class VentaDia(models.Model):
    dia = models.ForeignKey(Dia, models.CASCADE, related_name="platos")
    plato = models.ForeignKey(Plato, models.CASCADE, related_name="ventas")
    unidades = models.PositiveSmallIntegerField()
    importe = models.PositiveIntegerField()
    coste = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["dia", "plato"], name="un_plato_por_dia")]
