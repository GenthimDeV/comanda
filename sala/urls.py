from django.urls import path

from . import views

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("sala/", views.sala, name="sala"),
    path("sala/plano/", views.plano, name="plano"),
    path("sala/<int:numero>/", views.sala, name="mesa"),
    path("sala/<int:numero>/<slug:accion>/", views.en_mesa, name="en_mesa"),
    path("linea/<int:pk>/lista/", views.lista, name="lista"),
    path("linea/<int:pk>/<slug:accion>/", views.en_linea, name="en_linea"),
    path("cocina/", views.cocina, name="cocina"),
    path("carta/", views.carta, name="carta"),
    path("carta/<int:pk>/", views.plato, name="plato"),
    path("despensa/<int:pk>/", views.reponer, name="reponer"),
    path("caja/", views.caja, name="caja"),
    path("reiniciar/", views.reiniciar, name="reiniciar"),
]
