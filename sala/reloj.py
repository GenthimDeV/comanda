"""
El reloj del restaurante. Quien abre la demo llega siempre a las 21:20 de una cena, sea la hora que sea,
y desde ahí el tiempo corre de verdad. La noche se mide en minutos desde las 19:00.
"""

from datetime import timedelta

from django.utils import timezone

LLEGADA, FIN = 140, 300


def minuto(local, cuando) -> int:
    return LLEGADA + int((cuando - local.creado).total_seconds() // 60)


def ahora(local) -> int:
    return minuto(local, timezone.now())


def momento(local, m: int, dia: int = 0):
    return local.creado + timedelta(days=dia, minutes=m - LLEGADA)


def hora(m: int) -> str:
    h, resto = divmod((19 * 60 + m) % 1440, 60)
    return f"{h}:{resto:02}"


def desde_hora(texto: str) -> int | None:
    """«22:30» → 210. Nada si no es una hora de la noche."""
    try:
        h, m = (int(x) for x in texto.split(":"))
    except ValueError:
        return None
    total = (h - 19) * 60 + m
    return total if 0 <= total <= FIN and 0 <= m < 60 else None


DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def fecha(local, dia: int = 0):
    return timezone.localdate(local.creado) + timedelta(days=dia)


def larga(f) -> str:
    return f"{DIAS[f.weekday()]} {f.day} de {MESES[f.month - 1]}"
