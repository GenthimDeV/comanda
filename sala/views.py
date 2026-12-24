from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from . import presenta, servicios
from .models import Linea, Plato
from .siembra import nuevo_local


def entero(texto, defecto=0):
    try:
        return int(texto)
    except (TypeError, ValueError):
        return defecto


def parcial(request):
    """htmx pide solo un trozo, salvo al volver atrás en el historial, que necesita la página entera."""
    return request.headers.get("HX-Request") == "true" and request.headers.get("HX-History-Restore-Request") != "true"


def _panel(request, numero, aviso=""):
    """Panel de una mesa. Avisa al plano para que se repinte en el acto."""
    m = presenta.mesa(request.local, numero, aviso)
    if m is None:
        raise Http404
    r = render(request, "sala/partes/mesa.html", {"m": m})
    r["HX-Trigger"] = "sala-cambia"
    return r


def inicio(request):
    return redirect("sala")


@require_GET
def sala(request, numero=None):
    m = presenta.mesa(request.local, numero) if numero else None
    if numero and m is None:
        raise Http404
    if numero and parcial(request):
        return _panel(request, numero)
    return render(request, "sala/sala.html", {"seccion": "sala", "p": presenta.plano(request.local, numero), "m": m, "numero": numero or 0})


@require_GET
def plano(request):
    numero = entero(request.GET.get("mesa"))
    return render(request, "sala/partes/plano.html", {"p": presenta.plano(request.local, numero), "numero": numero})


@require_POST
def en_mesa(request, numero, accion):
    local, aviso = request.local, ""
    m = local.mesas.filter(numero=numero).first()
    if m is None:
        raise Http404
    cuenta = m.cuentas.filter(cerrada__isnull=True).first()
    try:
        if accion == "sentar":
            servicios.sentar(m, entero(request.POST.get("gente"), 1))
        elif cuenta is None:
            aviso = "Esta mesa ya está libre."
        elif accion == "apuntar":
            servicios.apuntar(local, cuenta.pk, entero(request.POST.get("plato")))
        elif accion == "mandar":
            servicios.mandar(local, cuenta.pk)
        elif accion == "pedir":
            servicios.pedir_cuenta(local, cuenta.pk)
        elif accion == "cobrar":
            servicios.cobrar(local, cuenta.pk, entre=entero(request.POST.get("entre"), 1))
        else:
            raise Http404
    except servicios.NoSePuede as e:
        aviso = str(e)
    return _panel(request, numero, aviso)


@require_POST
def en_linea(request, pk, accion):
    linea = Linea.objects.filter(pk=pk, cuenta__mesa__local=request.local).select_related("cuenta__mesa").first()
    if linea is None:
        raise Http404
    numero, aviso = linea.cuenta.mesa.numero, ""
    try:
        if accion == "quitar":
            servicios.quitar(request.local, pk)
        elif accion == "nota":
            servicios.anotar(request.local, pk, request.POST.get("nota", ""))
        elif accion == "servir":
            servicios.pasar(request.local, pk, Linea.Estado.LISTA)
        else:
            raise Http404
    except servicios.NoSePuede as e:
        aviso = str(e)
    return _panel(request, numero, aviso)


def _partida(valor):
    return valor if valor in Plato.Partida.values else ""


@require_GET
def cocina(request):
    ctx = {"seccion": "cocina", "k": presenta.cocina(request.local, _partida(request.GET.get("partida")))}
    return render(request, "sala/partes/comandas.html" if parcial(request) else "sala/cocina.html", ctx)


@require_POST
def lista(request, pk):
    servicios.pasar(request.local, pk, Linea.Estado.COCINA)
    return render(request, "sala/partes/comandas.html", {"k": presenta.cocina(request.local, _partida(request.POST.get("partida")))})


@require_GET
def carta(request):
    return render(request, "sala/carta.html", {"seccion": "carta", "c": presenta.carta(request.local)})


@require_POST
def plato(request, pk):
    aviso, precio, en_carta = "", None, None
    if "precio" in request.POST:
        try:
            precio = round(float(request.POST["precio"].replace(",", ".")) * 100)
        except (ValueError, OverflowError):
            precio = 0
    if "en_carta" in request.POST:
        en_carta = request.POST["en_carta"] == "1"
    try:
        servicios.cambiar_plato(request.local, pk, precio, en_carta)
    except servicios.NoSePuede as e:
        aviso = str(e)
    return render(request, "sala/partes/carta.html", {"c": presenta.carta(request.local, aviso)})


@require_POST
def reponer(request, pk):
    servicios.reponer(request.local, pk, 10)
    return render(request, "sala/partes/carta.html", {"c": presenta.carta(request.local)})


@require_GET
def caja(request):
    return render(request, "sala/caja.html", {"seccion": "caja", "j": presenta.caja(request.local)})


@require_POST
def reiniciar(request):
    request.session["local"] = str(nuevo_local().pk)
    return HttpResponse(headers={"HX-Redirect": "/sala/"})
