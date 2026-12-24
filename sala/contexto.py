from .papeles import PAPELES, secciones


def quien(request):
    """Lo que necesita la cabecera en todas las páginas."""
    papel = getattr(request, "papel", None)
    return {"papel": papel, "secciones": secciones(papel), "papeles": [{"clave": k, "titulo": p["titulo"]} for k, p in PAPELES.items()]} if papel else {}
