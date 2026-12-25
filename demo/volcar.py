"""Saca de Django la noche de partida de la demo. Desde la raíz: python demo/volcar.py"""

import json, os, sys
from pathlib import Path
import django

AQUI = Path(__file__).parent
sys.path.insert(0, str(AQUI.parent))
os.environ["DJANGO_SETTINGS_MODULE"] = "nucleo.settings"
django.setup()
from sala.models import *
from sala.siembra import nuevo_local
from sala import presenta, papeles
from sala.reloj import minuto, fecha, DIAS, MESES

l = nuevo_local()
a = lambda t: t and round((t - l.creado).total_seconds())
o = {
    "fecha": str(fecha(l)),
    "ing": [
        dict(id=i.id, nombre=i.nombre, raciones=i.raciones, minimo=i.minimo, coste=i.coste)
        for i in l.ingredientes.all()
    ],
    "platos": [
        dict(
            id=p.id,
            nombre=p.nombre,
            grupo=p.grupo,
            partida=p.partida,
            precio=p.precio,
            minutos=p.minutos,
            dibujo=p.dibujo,
            en_carta=True,
            receta=[[r.ingrediente_id, r.cantidad] for r in p.receta.all()],
        )
        for p in l.platos.all()
    ],
    "mesas": [dict(numero=m.numero, sillas=m.sillas) for m in l.mesas.all()],
    "cuentas": [
        dict(
            id=c.id,
            mesa=c.mesa.numero,
            gente=c.comensales,
            nombre=c.nombre,
            atiende=c.atiende,
            abierta=a(c.abierta),
            cerrada=a(c.cerrada),
            piden=c.piden_cuenta,
            pagos=[dict(importe=p.importe, propina=p.propina, hecho=a(p.hecho), medio=p.medio) for p in c.pagos.all()],
            lineas=[
                dict(
                    id=x.id,
                    plato=x.plato_id,
                    nombre=x.nombre,
                    precio=x.precio,
                    nota=x.nota,
                    estado=x.estado,
                    prisa=False,
                    mandada=a(x.mandada),
                )
                for x in c.lineas.all()
            ],
        )
        for c in Cuenta.objects.filter(mesa__local=l)
    ],
    "reservas": [
        dict(
            id=r.id,
            mesa=r.mesa.numero,
            nombre=r.nombre,
            personas=r.personas,
            desde=minuto(l, r.desde),
            hasta=minuto(l, r.hasta),
            nota=r.nota,
            estado=r.estado,
        )
        for r in Reserva.objects.filter(mesa__local=l).select_related("mesa")
    ],
    "sucesos": [dict(cuando=a(s.cuando), quien=s.quien, texto=s.texto) for s in l.sucesos.all()],
    "informes": presenta.informes(l),
    "papeles": {k: v | {"clave": k, "puede": sorted(v["puede"])} for k, v in papeles.PAPELES.items()},
    "secciones": papeles.SECCIONES,
    "dias": DIAS,
    "meses": MESES,
}
l.delete()
json.dump(o, (AQUI / "datos.json").open("w"), ensure_ascii=False)
