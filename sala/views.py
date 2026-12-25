from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from . import papeles, presenta, servicios
from .models import Linea, Plato, Reserva
from .papeles import solo
from .siembra import nuevo_local


def entero(texto, defecto=0):
    try:
        return int(texto)
    except (TypeError, ValueError):
        return defecto


def parcial(request):
    """htmx pide solo un trozo, salvo al volver atrás en el historial, que necesita la página entera."""
    return request.headers.get("HX-Request") == "true" and request.headers.get("HX-History-Restore-Request") != "true"


def _papel(request, numero, aviso="", carta=False):
    """La cuenta de una mesa. Avisa a la sala para que se repinte en el acto."""
    m = presenta.mesa(request.local, numero, request.papel, aviso, carta)
    if m is None:
        raise Http404
    r = render(request, "sala/partes/mesa.html", {"m": m})
    r["HX-Trigger"] = "sala-cambia"
    return r


def _entre(valor, menos, mas, defecto):
    return min(mas, max(menos, entero(valor, defecto)))


def inicio(request):
    return redirect(papeles.secciones(request.papel)[0]["clave"])


@require_POST
def cambiar_papel(request):
    request.session["papel"] = papeles.quien(request.POST.get("papel"))["clave"]
    return redirect("inicio")


# ── Sala ──


@require_GET
@solo("sala")
def sala(request, numero=None):
    m = presenta.mesa(request.local, numero, request.papel) if numero else None
    if numero and m is None:
        raise Http404
    if numero and parcial(request):
        return _papel(request, numero)
    return render(request, "sala/sala.html", {"seccion": "sala", "e": presenta.escena(request.local, request.papel, numero or 0), "m": m})


@require_GET
@solo("sala")
def escena(request):
    return render(request, "sala/partes/escena.html", {"e": presenta.escena(request.local, request.papel, entero(request.GET.get("mesa")))})


@require_POST
@solo("atender")
def en_mesa(request, numero, accion):
    local, aviso, carta = request.local, "", False
    m = local.mesas.filter(numero=numero).first()
    if m is None:
        raise Http404
    if accion == "cobrar" and "cobrar" not in request.papel["puede"]:
        return _papel(request, numero, "Cobrar le toca a la encargada.")
    cuenta = m.cuentas.filter(cerrada__isnull=True).first()
    try:
        if accion == "sentar":
            servicios.sentar(m, entero(request.POST.get("gente"), 1))
        elif cuenta is None:
            aviso = "Esta mesa ya está libre."
        elif accion == "apuntar":
            carta = True
            servicios.apuntar(local, cuenta.pk, entero(request.POST.get("plato")))
        elif accion == "mandar":
            servicios.mandar(local, cuenta.pk)
        elif accion == "servir":
            servicios.servir(local, cuenta.pk)
        elif accion == "prisa":
            servicios.meter_prisa(local, cuenta.pk)
        elif accion == "pedir":
            servicios.pedir_cuenta(local, cuenta.pk)
        elif accion == "cobrar":
            servicios.cobrar(local, cuenta.pk, entre=entero(request.POST.get("entre"), 1), medio=request.POST.get("medio", ""))
        else:
            raise Http404
    except servicios.NoSePuede as e:
        aviso = str(e)
    return _papel(request, numero, aviso, carta)


@require_POST
@solo("atender")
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
        else:
            raise Http404
    except servicios.NoSePuede as e:
        aviso = str(e)
    return _papel(request, numero, aviso)


@require_POST
@solo("reservas")
def en_reserva(request, pk, accion):
    """Mover o sentar una reserva desde la sala, o anularla desde el calendario."""
    r = Reserva.objects.filter(pk=pk, mesa__local=request.local).select_related("mesa").first()
    if r is None:
        raise Http404
    aviso, numero = "", r.mesa.numero
    try:
        if accion == "mover":
            numero = servicios.mover_reserva(request.local, pk, entero(request.POST.get("mesa"))).mesa.numero
        elif accion == "llega":
            servicios.llega_reserva(request.local, pk)
        elif accion == "anular":
            servicios.anular_reserva(request.local, pk)
        else:
            raise Http404
    except servicios.NoSePuede as e:
        aviso = str(e)
    if request.POST.get("dia") is not None:
        return _reservas(request, request.POST, aviso)
    return _papel(request, numero, aviso)


# ── Reservas ──


def _reservas(request, datos, aviso="", elegida=None, nombre="", hecha=None):
    dia, gente = _entre(datos.get("dia"), 0, 6, 0), _entre(datos.get("gente"), 1, 6, 2)
    desde = _entre(datos.get("desde"), 0, 210, 180)
    ctx = {"seccion": "reservas", "r": presenta.reservas(request.local, dia, desde, gente, entero(datos.get("mesa")) if elegida is None else elegida, aviso, nombre, hecha)}
    return render(request, "sala/partes/reservas.html" if parcial(request) else "sala/reservas.html", ctx)


@require_GET
@solo("reservas")
def reservas(request):
    return _reservas(request, request.GET)


@require_POST
@solo("reservas")
def reservar(request):
    d = request.POST
    try:
        hecha = servicios.reservar(request.local, entero(d.get("mesa")), d.get("nombre", ""), entero(d.get("gente")), entero(d.get("desde"), -1), entero(d.get("dia"), -1), d.get("nota", ""))
    except servicios.NoSePuede as e:
        return _reservas(request, d, str(e), nombre=d.get("nombre", "")[:40])
    return _reservas(request, d, elegida=0, hecha=hecha)


# ── Cocina, carta, caja e informes ──


def _partida(valor):
    return valor if valor in Plato.Partida.values else ""


def _cocina(request, valor, plantilla="sala/partes/comandas.html"):
    return render(request, plantilla, {"seccion": "cocina", "k": presenta.cocina(request.local, _partida(valor)), "cocina_quien": "cocinar" in request.papel["puede"]})


@require_GET
@solo("cocina")
def cocina(request):
    return _cocina(request, request.GET.get("partida"), "sala/partes/comandas.html" if parcial(request) else "sala/cocina.html")


@require_POST
@solo("cocinar")
def lista(request, pk):
    servicios.pasar(request.local, pk, Linea.Estado.COCINA)
    return _cocina(request, request.POST.get("partida"))


@require_GET
@solo("carta")
def carta(request):
    return render(request, "sala/carta.html", {"seccion": "carta", "c": presenta.carta(request.local, request.papel)})


@require_POST
@solo("carta")
def plato(request, pk):
    aviso, precio, en_carta = "", None, None
    if "precio" in request.POST:
        if "precios" not in request.papel["puede"]:
            return render(request, "sala/partes/carta.html", {"c": presenta.carta(request.local, request.papel, "Los precios los cambia la encargada.")})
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
    return render(request, "sala/partes/carta.html", {"c": presenta.carta(request.local, request.papel, aviso)})


@require_POST
@solo("carta")
def reponer(request, pk):
    servicios.reponer(request.local, pk, 10)
    return render(request, "sala/partes/carta.html", {"c": presenta.carta(request.local, request.papel)})


@require_GET
@solo("caja")
def caja(request):
    return render(request, "sala/caja.html", {"seccion": "caja", "j": presenta.caja(request.local)})


@require_POST
@solo("caja")
def cerrar(request):
    aviso = ""
    try:
        servicios.cerrar_noche(request.local, round(float(request.POST.get("contado", "").replace(",", ".")) * 100))
    except (ValueError, OverflowError):
        aviso = "Escribe cuánto efectivo has contado."
    except servicios.NoSePuede as e:
        aviso = str(e)
    return render(request, "sala/partes/caja.html", {"j": presenta.caja(request.local, aviso)})


@require_GET
@solo("informes")
def informes(request):
    return render(request, "sala/informes.html", {"seccion": "informes", "i": presenta.informes(request.local)})


@require_POST
def reiniciar(request):
    request.session["local"] = str(nuevo_local().pk)
    return redirect("inicio")
