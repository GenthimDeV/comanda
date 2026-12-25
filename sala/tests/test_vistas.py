import pytest

from sala.models import Linea, Local

pytestmark = pytest.mark.django_db
HX = {"HX-Request": "true"}


def test_todas_las_pantallas_abren(client):
    for ruta in ("/sala/", "/sala/2/", "/sala/9/", "/sala/escena/?mesa=x", "/reservas/", "/reservas/?dia=99&desde=x&gente=-4&mesa=3", "/cocina/", "/cocina/?partida=inventada", "/carta/", "/caja/"):
        assert client.get(ruta).status_code == 200
    assert client.get("/sala/99/").status_code == 404


def test_un_trozo_para_htmx_y_la_pagina_entera_al_volver_atras(client):
    assert b"<html" not in client.get("/sala/2/", headers=HX).content
    assert b"<html" in client.get("/sala/2/", headers=HX | {"HX-History-Restore-Request": "true"}).content


def test_un_visitante_no_ve_ni_toca_lo_de_otro(client):
    from django.test import Client

    otro = Client()
    client.get("/sala/")
    otro.get("/sala/")
    ajena = Linea.objects.filter(cuenta__mesa__local=Local.objects.get(pk=otro.session["local"]), estado="cocina").first()
    assert client.post(f"/linea/{ajena.pk}/quitar/").status_code == 404
    client.post(f"/linea/{ajena.pk}/lista/")
    ajena.refresh_from_db()
    assert ajena.estado == "cocina"


def test_la_nota_se_escribe_como_texto(client):
    client.get("/sala/")
    x = Linea.objects.get(cuenta__mesa__local_id=client.session["local"], cuenta__mesa__numero=6, estado="apuntada", nombre="Pollo al limón")
    r = client.post(f"/linea/{x.pk}/nota/", {"nota": '"><script>alert(1)</script>'})
    assert b"<script>alert" not in r.content


def test_el_plano_no_multiplica_consultas(client, django_assert_max_num_queries):
    client.get("/sala/")
    with django_assert_max_num_queries(16):
        client.get("/sala/escena/")
    with django_assert_max_num_queries(8):
        client.get("/cocina/", headers=HX)


@pytest.mark.parametrize("precio", ["nan", "inf", "-3", "", "1e9", "hola"])
def test_precios_absurdos(client, precio):
    client.get("/carta/")
    p = Local.objects.get(pk=client.session["local"]).platos.first()
    r = client.post(f"/carta/{p.pk}/", {"precio": precio})
    assert r.status_code == 200 and "mayor que cero" in r.content.decode()


ENTRA = {
    "encargada": {"/sala/", "/reservas/", "/cocina/", "/carta/", "/caja/"},
    "camarero": {"/sala/", "/reservas/"},
    "cocina": {"/cocina/", "/carta/"},
    "duena": {"/sala/", "/reservas/", "/cocina/", "/carta/", "/caja/", "/informes/"},
}


@pytest.mark.parametrize("papel", ENTRA)
def test_cada_papel_entra_solo_donde_debe(client, papel):
    r = client.post("/papel/", {"papel": papel}, follow=True)
    assert r.status_code == 200
    for ruta in ENTRA["duena"]:
        assert client.get(ruta).status_code == (200 if ruta in ENTRA[papel] else 403), ruta


def test_esconder_el_boton_no_basta(client):
    """Un camarero que escriba la dirección a mano tampoco cobra, ni cambia precios, ni cierra la caja."""
    from sala.models import Cuenta, Plato

    client.get("/sala/")
    local = Local.objects.get(pk=client.session["local"])
    client.post("/papel/", {"papel": "camarero"})
    assert "encargada" in client.post("/sala/5/cobrar/").content.decode()
    assert Cuenta.objects.filter(mesa__local=local, mesa__numero=5, cerrada__isnull=True).exists()
    assert client.post("/caja/cerrar/", {"contado": "0"}).status_code == 403
    p = Plato.objects.filter(local=local).first()
    assert client.post(f"/carta/{p.pk}/", {"precio": "1"}).status_code == 403
    client.post("/papel/", {"papel": "cocina"})
    client.post(f"/carta/{p.pk}/", {"precio": "1"})
    p.refresh_from_db()
    assert p.precio == 750


def test_la_sala_dice_lo_que_corre_prisa_y_se_resuelve(client):
    from sala.models import Reserva

    html = client.get("/sala/").content.decode()
    assert "26 minutos" in html and "Darle la mesa 9" in html
    ferrer = Reserva.objects.get(mesa__local_id=client.session["local"], nombre="Ferrer")
    client.post(f"/reservas/{ferrer.pk}/mover/", {"mesa": 9})
    client.post("/sala/4/prisa/")
    html = client.get("/sala/escena/").content.decode()
    assert "26 minutos" not in html and "Ferrer llega" not in html


def test_reservar_desde_la_web_y_avisar_si_falta_el_nombre(client):
    from sala.models import Reserva

    client.get("/reservas/")
    datos = {"dia": 3, "desde": 120, "gente": 4, "mesa": 2, "nombre": ""}
    assert "a nombre de quién" in client.post("/reservas/nueva/", datos, headers=HX).content.decode()
    client.post("/reservas/nueva/", datos | {"nombre": "<b>Eva</b>"}, headers=HX)
    assert Reserva.objects.filter(mesa__local_id=client.session["local"], nombre="<b>Eva</b>").count() == 1
    assert b"<b>Eva" not in client.get("/reservas/?dia=3&desde=120&gente=4").content


def test_reservas_propone_la_mesa_justa_y_dice_cual_ha_quedado(client):
    client.get("/reservas/")
    assert "Reservar la mesa 1<" in client.get("/reservas/?dia=6&desde=0&gente=2", headers=HX).content.decode()
    r = client.post("/reservas/nueva/", {"dia": 6, "desde": 0, "gente": 2, "mesa": 1, "nombre": "Eva"}, headers=HX).content.decode()
    assert "Mesa 1 reservada para Eva." in r and "Reservar la mesa" not in r


def test_pasadas_las_doce_empieza_otra_noche(client):
    from datetime import timedelta

    client.get("/sala/")
    viejo = client.session["local"]
    Local.objects.filter(pk=viejo).update(creado=Local.objects.get(pk=viejo).creado - timedelta(hours=3))
    client.get("/sala/")
    assert client.session["local"] != viejo
