# Comanda

Panel de un restaurante inventado. La sala, la cocina, la carta y la caja son la misma información vista desde cuatro sitios.

![La sala con una mesa abierta](docs/sala.webp)

## Qué hace

- **Sala**: cada mesa lleva un mantel que dice cómo va. Amarillo, hay platos por llevar. Rojo, esperan de más. Sin mantel, está libre.
- **Comanda**: se sienta a la gente, se apuntan platos con notas y se manda todo junto a cocina.
- **Cocina**: los tickets cuelgan por orden de llegada, separados por partida, y avisan cuando un plato se pasa de su tiempo.
- **Carta y despensa**: cada comanda gasta ingredientes. Un plato se agota solo cuando no queda con qué hacerlo.
- **Caja**: cobrar entero o por partes, ventas por hora, lo que más deja y quién hizo qué.

![La cocina con los tickets colgados](docs/cocina.webp)

## Tecnologías

Python 3.13, Django 6.1, PostgreSQL 16, HTMX 2 y pytest. El HTML sale del servidor. El único JavaScript propio son seis líneas para bajar hasta la mesa en el móvil.

## Lo difícil, y cómo se resolvió

**La última ración no se vende dos veces.** Siete mesas piden lubina a la vez y solo quedan tres. Al mandar una comanda se bloquean sus ingredientes en la base, se comprueba que hay para todo y se descuenta todo o nada. Una prueba lo hace con siete conexiones reales en paralelo. → [`sala/servicios.py`](sala/servicios.py)

**Que dos comandas no se bloqueen entre sí.** Si una coge el limón y espera al huevo mientras la otra hace lo contrario, se quedan paradas para siempre. Los ingredientes se bloquean siempre en el mismo orden, y así la segunda espera y ya está.

**Lo que no puede pasar, lo impide la base.** Una mesa con dos cuentas abiertas o una despensa en negativo son restricciones de PostgreSQL, no un `if` que alguien pueda olvidar. → [`sala/models.py`](sala/models.py)

**Dos personas pulsan el mismo plato.** El botón dice en qué estado lo vio quien pulsó. Si otra persona se adelantó, el plato no avanza dos pasos.

**Refrescar sin molestar.** La sala y la cocina se actualizan cada cinco segundos. HTMX modifica solo lo que cambia (idiomorph), así que se puede estar escribiendo una nota mientras llega un refresco, o tocar seis veces una limonada y que salgan seis.

**Dividir la cuenta sin perder un centavo.** El dinero se guarda en centavos enteros. 10,00 entre tres son 3,34, 3,33 y 3,33.

## Decisiones y límites

- Cada visita recibe su propio restaurante, a mitad de una cena, y se borra a los tres días. Así cualquiera puede tocarlo todo sin estropeárselo a otro.
- No hay usuarios ni roles: quien entra lo ve todo. En un local de verdad harían falta.
- Se consulta cada cinco segundos en vez de usar WebSockets. Para una sala basta y se aloja en cualquier sitio.
- El cobro es de mentira: apunta el pago, no lo hace.

## Ponerlo en marcha

Hace falta PostgreSQL con una base y un usuario llamados `comanda` (clave `local`), o las variables `PGHOST`, `PGUSER`, `PGPASSWORD` y `PGDATABASE`.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py runserver
pytest
```

En producción, con `DEBUG=0`, `SECRET_KEY` y `ALLOWED_HOSTS` ya definidas: `python manage.py collectstatic` y `gunicorn nucleo.wsgi`.
