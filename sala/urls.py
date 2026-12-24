from django.urls import path

from . import views

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("papel/", views.cambiar_papel, name="papel"),
    path("sala/", views.sala, name="sala"),
    path("sala/escena/", views.escena, name="escena"),
    path("sala/<int:numero>/", views.sala, name="mesa"),
    path("sala/<int:numero>/<slug:accion>/", views.en_mesa, name="en_mesa"),
    path("linea/<int:pk>/lista/", views.lista, name="lista"),
    path("linea/<int:pk>/<slug:accion>/", views.en_linea, name="en_linea"),
    path("reservas/", views.reservas, name="reservas"),
    path("reservas/nueva/", views.reservar, name="reservar"),
    path("reservas/<int:pk>/<slug:accion>/", views.en_reserva, name="en_reserva"),
    path("cocina/", views.cocina, name="cocina"),
    path("carta/", views.carta, name="carta"),
    path("carta/<int:pk>/", views.plato, name="plato"),
    path("despensa/<int:pk>/", views.reponer, name="reponer"),
    path("caja/", views.caja, name="caja"),
    path("caja/cerrar/", views.cerrar, name="cerrar"),
    path("informes/", views.informes, name="informes"),
    path("reiniciar/", views.reiniciar, name="reiniciar"),
]
