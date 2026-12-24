import pytest

from sala.models import Linea, Local

pytestmark = pytest.mark.django_db
HX = {"HX-Request": "true"}


def test_todas_las_pantallas_abren(client):
    for ruta in ("/sala/", "/sala/2/", "/sala/plano/?mesa=x", "/cocina/", "/cocina/?partida=inventada", "/carta/", "/caja/"):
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
    x = Linea.objects.get(cuenta__mesa__local_id=client.session["local"], cuenta__mesa__numero=12, nombre="Limonada")
    r = client.post(f"/linea/{x.pk}/nota/", {"nota": '"><script>alert(1)</script>'})
    assert b"<script>alert" not in r.content


def test_el_plano_no_multiplica_consultas(client, django_assert_max_num_queries):
    client.get("/sala/")
    with django_assert_max_num_queries(9):
        client.get("/sala/plano/")
    with django_assert_max_num_queries(8):
        client.get("/cocina/", headers=HX)


@pytest.mark.parametrize("precio", ["nan", "inf", "-3", "", "1e9", "hola"])
def test_precios_absurdos(client, precio):
    client.get("/carta/")
    p = Local.objects.get(pk=client.session["local"]).platos.first()
    r = client.post(f"/carta/{p.pk}/", {"precio": precio})
    assert r.status_code == 200 and "mayor que cero" in r.content.decode()
