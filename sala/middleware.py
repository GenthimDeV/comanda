from django.shortcuts import redirect

from . import papeles
from .models import Local
from .reloj import FIN, ahora
from .siembra import nuevo_local


class LocalMiddleware:
    """Busca el restaurante de esta visita, o se lo monta la primera vez, y apunta con qué papel ha entrado."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith("/static/"):
            clave = request.session.get("local")
            local = Local.objects.filter(pk=clave).first() if clave else None
            caducado = local is not None and ahora(local) > FIN
            if local is None or caducado:
                local = nuevo_local()  # si la noche ya ha terminado, empieza otra
                request.session["local"] = str(local.pk)
                if caducado and request.method == "POST":
                    return redirect("inicio")
            request.papel = papeles.quien(request.session.get("papel"))
            local.quien = request.papel["nombre"]
            request.local = local
        return self.get_response(request)
