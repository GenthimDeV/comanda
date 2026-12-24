from .models import Local
from .siembra import nuevo_local


class LocalMiddleware:
    """Busca el restaurante de esta visita, o se lo monta la primera vez."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith("/static/"):
            clave = request.session.get("local")
            local = Local.objects.filter(pk=clave).first() if clave else None
            if local is None:
                local = nuevo_local()
                request.session["local"] = str(local.pk)
            request.local = local
        return self.get_response(request)
