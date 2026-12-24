from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import IntegrityError, connection, transaction

from sala import servicios as s
from sala.models import Cuenta, Ingrediente, Linea, Pago, Plato
from sala.siembra import nuevo_local


@pytest.fixture
def local(db):
    return nuevo_local()


def libre(local, n=1):
    return local.mesas.get(numero=n)


def plato(local, nombre):
    return Plato.objects.get(local=local, nombre=nombre)


def hay(local, nombre):
    return Ingrediente.objects.get(local=local, nombre=nombre).raciones


def pide(local, cuenta, *nombres):
    for n in nombres:
        s.apuntar(local, cuenta.pk, plato(local, n).pk)


def sirve(local, cuenta):
    for x in cuenta.lineas.filter(estado__in=["cocina", "lista"]):
        s.pasar(local, x.pk, "cocina")
        s.pasar(local, x.pk, "lista")


def a_la_vez(tareas):
    """Ejecuta de verdad en paralelo, cada tarea con su conexión."""

    def corre(f):
        try:
            return f()
        except (s.NoSePuede, IntegrityError) as e:
            return e
        finally:
            connection.close()

    with ThreadPoolExecutor(len(tareas)) as ex:
        return list(ex.map(corre, tareas))


def test_mandar_gasta_la_despensa_una_vez(local):
    c = s.sentar(libre(local), 2)
    pide(local, c, "Pollo al limón", "Pollo al limón", "Limonada")
    antes = hay(local, "Limón"), hay(local, "Pollo")
    assert s.mandar(local, c.pk) == 3
    assert (hay(local, "Limón"), hay(local, "Pollo")) == (antes[0] - 3, antes[1] - 2)
    with pytest.raises(s.NoSePuede, match="nada apuntado"):
        s.mandar(local, c.pk)


def test_si_falta_algo_no_se_manda_nada(local):
    c = s.sentar(libre(local), 2)
    pide(local, c, "Limonada", *["Lubina entera"] * 4)
    limones = hay(local, "Limón")
    with pytest.raises(s.NoSePuede, match="No llega lubina: quedan 3"):
        s.mandar(local, c.pk)
    assert hay(local, "Limón") == limones and hay(local, "Lubina") == 3
    assert c.lineas.filter(estado="apuntada").count() == 5


def test_anular_en_cocina_devuelve_los_ingredientes_y_servido_ya_no(local):
    c = s.sentar(libre(local), 2)
    pide(local, c, "Pulpo a la brasa")
    s.mandar(local, c.pk)
    x = c.lineas.get()
    s.quitar(local, x.pk)
    assert hay(local, "Pulpo") == 5 and s.total(c) == 0
    pide(local, c, "Pulpo a la brasa")
    s.mandar(local, c.pk)
    sirve(local, c)
    with pytest.raises(s.NoSePuede):
        s.quitar(local, c.lineas.get(estado="servida").pk)


def test_dos_toques_a_la_vez_no_avanzan_dos_pasos(local):
    c = s.sentar(libre(local), 1)
    pide(local, c, "Gildas")
    s.mandar(local, c.pk)
    x = c.lineas.get()
    s.pasar(local, x.pk, "cocina")
    s.pasar(local, x.pk, "cocina")
    x.refresh_from_db()
    assert x.estado == "lista"


@pytest.mark.parametrize("importe,n", [(1000, 3), (1, 2), (9999, 7), (500, 1)])
def test_dividir_no_pierde_centavos(importe, n):
    p = s.partes(importe, n)
    assert sum(p) == importe and max(p) - min(p) <= 1


def test_pagar_a_medias_cierra_justo_al_final(local):
    c = s.sentar(libre(local, 3), 3)
    pide(local, c, "Gildas", "Limonada", "Flan de café")
    s.mandar(local, c.pk)
    with pytest.raises(s.NoSePuede, match="por servir"):
        s.cobrar(local, c.pk)
    sirve(local, c)
    for quedan in (3, 2, 1):
        assert Cuenta.objects.get(pk=c.pk).cerrada is None
        s.cobrar(local, c.pk, entre=quedan)
    assert Cuenta.objects.get(pk=c.pk).cerrada and sum(Pago.objects.filter(cuenta=c).values_list("importe", flat=True)) == 540 + 380 + 580
    s.sentar(libre(local, 3), 2)


def test_cambiar_un_precio_no_toca_lo_ya_pedido(local):
    c = s.sentar(libre(local), 1)
    pide(local, c, "Gildas")
    s.cambiar_plato(local, plato(local, "Gildas").pk, precio=990)
    s.mandar(local, c.pk)
    assert s.total(c) == 540


def test_cada_visita_solo_toca_su_restaurante(local):
    otro = nuevo_local()
    c = s.sentar(libre(local), 1)
    with pytest.raises(s.NoSePuede):
        s.apuntar(otro, c.pk, plato(otro, "Gildas").pk)
    with pytest.raises(s.NoSePuede):
        s.apuntar(local, c.pk, plato(otro, "Gildas").pk)
    assert s.quitar(otro, Linea.objects.filter(cuenta__mesa__local=local).first().pk) is None


@pytest.mark.django_db(transaction=True)
class TestALaVez:
    def test_diez_camareros_y_una_mesa(self):
        local = nuevo_local()
        r = a_la_vez([lambda: s.sentar(libre(local), 2)] * 10)
        assert sum(isinstance(x, Cuenta) for x in r) == 1

    def test_la_ultima_lubina_no_se_vende_dos_veces(self):
        local = nuevo_local()  # hay tres lubinas
        cuentas = [s.sentar(libre(local, n), 1) for n in (1, 3, 4, 6, 8, 10, 11)]
        for c in cuentas:
            pide(local, c, "Lubina entera")
        r = a_la_vez([lambda c=c: s.mandar(local, c.pk) for c in cuentas])
        assert r.count(1) == 3 and hay(local, "Lubina") == 0

    def test_ingredientes_cruzados_no_se_bloquean(self):
        local = nuevo_local()
        cuentas = [s.sentar(libre(local, n), 1) for n in (1, 3, 4, 6, 8, 10)]
        for i, c in enumerate(cuentas):
            pide(local, c, *(["Pollo al limón", "Croquetas de boniato"] if i % 2 else ["Croquetas de boniato", "Pollo al limón"]))
        assert a_la_vez([lambda c=c: s.mandar(local, c.pk) for c in cuentas]) == [2] * 6

    def test_cobrar_dos_veces_a_la_vez_cobra_una(self):
        local = nuevo_local()
        c = s.sentar(libre(local), 1)
        pide(local, c, "Gildas")
        s.mandar(local, c.pk)
        sirve(local, c)
        a_la_vez([lambda: s.cobrar(local, c.pk)] * 6)
        assert Pago.objects.filter(cuenta=c).count() == 1


def test_la_base_impide_una_despensa_negativa(local):
    with pytest.raises(IntegrityError), transaction.atomic():
        Ingrediente.objects.filter(local=local, nombre="Pulpo").update(raciones=-1)


def test_a_los_tres_dias_se_borra_el_restaurante_pero_no_los_recientes(local):
    from datetime import timedelta

    from django.utils import timezone

    from sala.models import Local

    reciente = nuevo_local()
    Local.objects.filter(pk=local.pk).update(creado=timezone.now() - timedelta(days=4))
    nuevo_local()
    assert not Local.objects.filter(pk=local.pk).exists() and Local.objects.filter(pk=reciente.pk).exists()


def test_un_plato_ya_pedido_no_se_puede_borrar(local):
    from django.db.models import RestrictedError

    with pytest.raises(RestrictedError):
        plato(local, "Vino de la casa").delete()
