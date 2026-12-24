from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import IntegrityError, connection, transaction

from sala import servicios as s
from sala.models import Cuenta, Ingrediente, Linea, Pago, Plato, Reserva, Suceso
from sala.siembra import nuevo_local


@pytest.fixture
def local(db):
    return nuevo_local(vacio=True)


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
    otro = nuevo_local(vacio=True)
    c = s.sentar(libre(local), 1)
    with pytest.raises(s.NoSePuede):
        s.apuntar(otro, c.pk, plato(otro, "Gildas").pk)
    with pytest.raises(s.NoSePuede):
        s.apuntar(local, c.pk, plato(otro, "Gildas").pk)
    pide(local, c, "Gildas")
    assert s.quitar(otro, Linea.objects.filter(cuenta__mesa__local=local).first().pk) is None


@pytest.mark.django_db(transaction=True)
class TestALaVez:
    def test_diez_camareros_y_una_mesa(self):
        local = nuevo_local(vacio=True)
        r = a_la_vez([lambda: s.sentar(libre(local), 2)] * 10)
        assert sum(isinstance(x, Cuenta) for x in r) == 1

    def test_la_ultima_lubina_no_se_vende_dos_veces(self):
        local = nuevo_local(vacio=True)  # hay tres lubinas
        cuentas = [s.sentar(libre(local, n), 1) for n in (1, 3, 4, 6, 8, 10, 11)]
        for c in cuentas:
            pide(local, c, "Lubina entera")
        r = a_la_vez([lambda c=c: s.mandar(local, c.pk) for c in cuentas])
        assert r.count(1) == 3 and hay(local, "Lubina") == 0

    def test_ingredientes_cruzados_no_se_bloquean(self):
        local = nuevo_local(vacio=True)
        cuentas = [s.sentar(libre(local, n), 1) for n in (1, 3, 4, 6, 8, 10)]
        for i, c in enumerate(cuentas):
            pide(local, c, *(["Pollo al limón", "Croquetas de boniato"] if i % 2 else ["Croquetas de boniato", "Pollo al limón"]))
        assert a_la_vez([lambda c=c: s.mandar(local, c.pk) for c in cuentas]) == [2] * 6

    def test_cobrar_dos_veces_a_la_vez_cobra_una(self):
        local = nuevo_local(vacio=True)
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

    reciente = nuevo_local(vacio=True)
    Local.objects.filter(pk=local.pk).update(creado=timezone.now() - timedelta(days=4))
    nuevo_local(vacio=True)
    assert not Local.objects.filter(pk=local.pk).exists() and Local.objects.filter(pk=reciente.pk).exists()


def test_un_plato_ya_pedido_no_se_puede_borrar(local):
    from django.db.models import RestrictedError

    pide(local, s.sentar(libre(local), 1), "Vino de la casa")
    with pytest.raises(RestrictedError):
        plato(local, "Vino de la casa").delete()


# ── Reservas ──


def test_dos_reservas_a_la_vez_para_la_misma_mesa_solo_entra_una(transactional_db):
    local = nuevo_local(vacio=True)
    r = a_la_vez([lambda n=n: s.reservar(local, 9, f"Grupo {n}", 4, 180) for n in range(8)])
    assert sum(isinstance(x, Reserva) for x in r) == 1


def test_la_base_impide_solapar_aunque_se_salte_el_codigo(local):
    r = s.reservar(local, 9, "Ana", 4, 180)
    with pytest.raises(IntegrityError), transaction.atomic():
        Reserva.objects.create(mesa=r.mesa, nombre="Leo", personas=2, desde=r.desde, hasta=r.hasta)
    s.anular_reserva(local, r.pk)
    s.reservar(local, 9, "Leo", 2, 180)  # al anular, el hueco vuelve a estar libre


def test_una_reserva_detras_de_otra_si_cabe(local):
    s.reservar(local, 1, "Ana", 2, 60, dia=1)
    with pytest.raises(s.NoSePuede, match="no estará libre"):
        s.reservar(local, 1, "Leo", 2, 60 + 94, dia=1)
    s.reservar(local, 1, "Leo", 2, 60 + 95, dia=1)
    assert Reserva.objects.filter(mesa__local=local).count() == 2


def test_se_ofrece_la_mesa_mas_pequena_que_sirva(local):
    assert [m.numero for m in s.mesas_para(local, 5, 180)] == [4, 12]
    assert s.mesas_para(local, 2, 180)[0].sillas == 2
    s.sentar(libre(local, 1), 2)  # seguirá ocupada a las 22:00
    assert 1 not in [m.numero for m in s.mesas_para(local, 2, 180)]
    assert 1 in [m.numero for m in s.mesas_para(local, 2, 180, dia=1)]


def test_mover_una_reserva_solo_a_una_mesa_libre(local):
    r = s.reservar(local, 2, "Ana", 3, 180)
    s.reservar(local, 3, "Leo", 4, 165)
    with pytest.raises(s.NoSePuede):
        s.mover_reserva(local, r.pk, 3)
    with pytest.raises(s.NoSePuede):
        s.mover_reserva(local, r.pk, 1)  # no caben
    assert s.mover_reserva(local, r.pk, 9).mesa.numero == 9
    otro_dia = s.reservar(local, 2, "Eva", 4, 60, dia=2)
    assert s.mover_reserva(local, otro_dia.pk, 3).mesa.numero == 3


def test_quien_llega_se_sienta_en_su_mesa_y_la_reserva_se_cierra(local):
    r = s.reservar(local, 9, "Ana", 4, 180)
    c = s.llega_reserva(local, r.pk)
    assert (c.mesa.numero, c.nombre, c.comensales) == (9, "Ana", 4)
    with pytest.raises(s.NoSePuede, match="pendiente"):
        s.llega_reserva(local, r.pk)


@pytest.mark.parametrize("datos", [("", 2, 180, 0), ("Ana", 0, 180, 0), ("Ana", 9, 180, 0), ("Ana", 2, 20, 0), ("Ana", 2, 290, 1), ("Ana", 2, 180, 40)])
def test_reservas_absurdas(local, datos):
    nombre, personas, desde, dia = datos
    with pytest.raises(s.NoSePuede):
        s.reservar(local, 1, nombre, personas, desde, dia)


# ── Prisa y cierre ──


def test_meter_prisa_pone_la_mesa_delante_en_cocina(local):
    from sala.presenta import cocina

    primera, segunda = s.sentar(libre(local, 2), 2), s.sentar(libre(local, 3), 2)
    for c in (primera, segunda):
        pide(local, c, "Arroz de setas")
        s.mandar(local, c.pk)
    s.meter_prisa(local, segunda.pk)
    assert [t["mesa"] for t in cocina(local)["tickets"]] == [3, 2]
    sirve(local, segunda)
    with pytest.raises(s.NoSePuede):
        s.meter_prisa(local, segunda.pk)


def test_no_se_cierra_la_caja_con_mesas_abiertas(local):
    c = s.sentar(libre(local), 1)
    pide(local, c, "Gildas")
    s.mandar(local, c.pk)
    sirve(local, c)
    with pytest.raises(s.NoSePuede, match="Queda 1 mesa"):
        s.cerrar_noche(local, 0)
    s.cobrar(local, c.pk, medio="efectivo")
    assert s.cerrar_noche(local, 500) == -40  # había 5,40 y se han contado 5,00
    with pytest.raises(s.NoSePuede, match="ya está cerrada"):
        s.cerrar_noche(local, 540)
    with pytest.raises(s.NoSePuede, match="cerrada"):
        s.sentar(libre(local, 2), 2)


def test_queda_escrito_quien_lo_hizo(local):
    local.quien = "Iván"
    s.reservar(local, 1, "Ana", 2, 180)
    assert Suceso.objects.filter(local=local, quien="Iván").count() == 1
