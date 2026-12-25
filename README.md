# Comanda

La noche de un restaurante inventado, vista desde arriba. Las mesas ocupadas están encendidas, la que espera de más se pone roja y la noche entera se puede mover hacia delante y hacia atrás.

**Demo en línea:** <https://gdv-comanda.pages.dev>

Forma parte del [portfolio de GenthimDeV](https://gdv-portfolio.pages.dev). La demo se publica sola con cada cambio en `main`.

> La demo en línea funciona en el navegador, sin servidor ni base de datos. La versión completa, con Django y PostgreSQL, es la de este repositorio.

![La sala con una mesa que espera de más](docs/sala.webp)
![Reservar mesa sobre la misma sala](docs/reservas.webp)
![La cocina, con las comandas colgadas](docs/cocina.webp)
![Informes de la dueña](docs/informes.webp)

## Qué hace

- **Sala**: dice en una frase qué corre prisa y ofrece cómo resolverlo. La barra de abajo enseña cómo estaba la sala hace una hora y cómo estará dentro de otra.
- **Cuenta**: se sienta a la gente, se apuntan platos con notas, se mandan a cocina y se cobra entero o por partes, con tarjeta o efectivo.
- **Reservas**: se elige día, hora y cuántos son, se encienden las mesas donde caben y propone la más justa. Si una mesa va a tardar en librarse, avisa y propone otra.
- **Cocina**: las comandas cuelgan por orden de llegada, separadas por partida. La sala puede pedir que una salga antes.
- **Carta y despensa**: cada comanda gasta ingredientes. Un plato se agota solo cuando no queda con qué hacerlo.
- **Caja**: el cierre de la noche, con lo que debería haber en el cajón y lo que hay.
- **Informes**: ventas por noche, el día más flojo y lo que deja cada plato.
- **Cuatro papeles**: encargada, camarero, jefa de cocina y dueña. Cada uno entra solo donde debe.

## Tecnologías

Python 3.13, Django 6.1, PostgreSQL 16, HTMX 2 y pytest. El HTML sale del servidor. El JavaScript propio solo mueve la noche y cierra la cuenta.

## Lo difícil, y cómo se resolvió

**La última ración no se vende dos veces.** Siete mesas piden lubina a la vez y solo quedan tres. Al mandar una comanda se bloquean sus ingredientes, se comprueba que hay para todo y se descuenta todo o nada. Los ingredientes se bloquean siempre en el mismo orden, para que dos comandas cruzadas no se queden esperándose. Una prueba lo hace con siete conexiones reales. → [`sala/servicios.py`](sala/servicios.py)

**Dos reservas no se pisan.** Lo garantiza PostgreSQL con una restricción de exclusión sobre intervalos de tiempo, no un `if`: aunque ocho personas reserven la misma mesa en el mismo instante, solo entra una. → [`sala/models.py`](sala/models.py)

**Esconder un botón no basta.** Los permisos están en un solo fichero y se comprueban en cada vista. Las pruebas escriben a mano las direcciones que cada papel no debería abrir. → [`sala/papeles.py`](sala/papeles.py)

**Refrescar sin molestar.** La sala y la cocina se actualizan cada cinco segundos. HTMX modifica solo lo que cambia, así que se puede estar escribiendo una nota mientras llega un refresco.

**Dividir la cuenta sin perder un centavo.** El dinero se guarda en centavos enteros. 10,00 entre tres son 3,34, 3,33 y 3,33.

**Encender una sola mesa.** La sala son dos imágenes de la misma escena 3D, a oscuras y encendida. Cada mesa enseña su trozo de la segunda con una máscara, y Blender exporta las posiciones a una hoja de estilos. Entre las dos pesan unos 90 KB.

## Decisiones y límites

- Siempre se llega a las 21:20 de una cena, sea la hora que sea, y desde ahí el tiempo corre de verdad. Al pasar de las 24:00 empieza otra noche.
- Cada visita recibe su propio restaurante y se borra a los tres días. Así cualquiera puede tocarlo todo sin estropeárselo a otro.
- El papel se elige en un desplegable, sin contraseña, porque es una demo. En un local de verdad haría falta que cada persona entrase con la suya.
- La hora a la que se libra una mesa es una estimación según cuántos son.
- Se consulta cada cinco segundos en vez de usar WebSockets. Para una sala basta y se aloja en cualquier sitio.
- El cobro es de mentira: apunta el pago, no lo hace.
- Las imágenes se hicieron con Blender para este proyecto. Los guiones no están en el repositorio.

## Ponerlo en marcha

Hace falta PostgreSQL con una base y un usuario llamados `comanda` (clave `local`), o las variables `PGHOST`, `PGUSER`, `PGPASSWORD` y `PGDATABASE`. El usuario tiene que ser dueño de la base, porque la migración activa la extensión `btree_gist`.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py runserver
pytest
```

### La demo en línea

```bash
cd demo && npm install && npm run build   # la deja en demo/dist
```

Usa las plantillas, los estilos y el JavaScript de esta aplicación. Lo único distinto es quién contesta: `demo/servidor.js` hace de Django dentro del navegador, con sus mismas reglas escritas aparte. Si cambia una regla en `sala/servicios.py`, hay que cambiarla también ahí. La primera pantalla se calcula al construirla y va escrita en el HTML, para que con mala conexión la sala se vea enseguida. Cloudflare Pages la publica con cada cambio en `main`.

### En producción

Con `DEBUG=0`, `SECRET_KEY` y `ALLOWED_HOSTS` ya definidas: `python manage.py collectstatic` y `gunicorn nucleo.wsgi`.
