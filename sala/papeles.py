"""Quién puede hacer qué. Un solo sitio para mirarlo y para cambiarlo."""

from functools import wraps

from django.shortcuts import render

PAPELES = {
    "encargada": {"nombre": "Nora", "titulo": "Encargada", "puede": {"sala", "atender", "reservas", "cocina", "cocinar", "carta", "precios", "cobrar", "caja"}},
    "camarero": {"nombre": "Iván", "titulo": "Camarero", "puede": {"sala", "atender", "reservas"}},
    "cocina": {"nombre": "Rosa", "titulo": "Jefa de cocina", "puede": {"cocina", "cocinar", "carta"}},
    "duena": {"nombre": "Carmen", "titulo": "Dueña", "puede": {"sala", "atender", "reservas", "cocina", "carta", "precios", "cobrar", "caja", "informes"}},
}
SECCIONES = [("sala", "Sala"), ("reservas", "Reservas"), ("cocina", "Cocina"), ("carta", "Carta"), ("caja", "Caja"), ("informes", "Informes")]
DEFECTO = "encargada"


def quien(clave):
    clave = clave if clave in PAPELES else DEFECTO
    return {"clave": clave} | PAPELES[clave]


def secciones(papel):
    return [{"clave": k, "nombre": n} for k, n in SECCIONES if k in papel["puede"]]


def solo(permiso):
    """Cierra una vista a quien no tenga el permiso. Esconder un botón no basta: la dirección se puede escribir a mano."""

    def decora(vista):
        @wraps(vista)
        def envuelta(request, *a, **k):
            if permiso not in request.papel["puede"]:
                return render(request, "sala/no.html", {"seccion": ""}, status=403)
            return vista(request, *a, **k)

        return envuelta

    return decora
