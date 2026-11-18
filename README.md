# AM Belleza — E-commerce de productos de belleza

Tienda en línea para una PYME chilena de productos de belleza. Permite publicar un
catálogo por categorías, mostrar el stock disponible y recibir pedidos con despacho a
domicilio o retiro en tienda, con o sin registro previo del cliente. Incluye un panel de
administración con dos roles: **administradora** (acceso total) y **ayudante** (solo
productos y precios).

> **Estado:** base del proyecto. El esquema de datos, los modelos, el panel de
> administración, los roles, el acceso de clientes y el carrito están listos y probados.
> El checkout, los pagos y el cálculo de despacho todavía **no** están implementados (ver [Próximos pasos](#7-estado-actual-y-próximos-pasos)).

---

## 1. Objetivo del proyecto

Hoy la venta se gestiona de forma manual (mensajería y planillas), lo que provoca errores
de stock y pérdida de pedidos. El objetivo es tener una tienda web donde:

- La clienta vea el catálogo y el stock real, y compre sin estar obligada a registrarse.
- La administradora gestione productos, precios, stock y pedidos desde un solo panel.
- Quede registro de cada movimiento de inventario y de los ingresos y egresos.

## 2. Tecnologías

| Herramienta | Versión | Para qué |
|---|---|---|
| Python | 3.12+ (probado en 3.14) | Lenguaje base |
| Django | 5.2 LTS | Framework web, ORM y panel de administración |
| PostgreSQL | 14+ | Base de datos |
| psycopg | 3.x | Conector entre Django y PostgreSQL |
| django-environ | 0.11+ | Lee la configuración desde un archivo `.env` |
| Pillow | 11+ | Procesa las imágenes de los productos |

## 3. Cómo funciona

### Arquitectura

El proyecto sigue el patrón **MVT** (Modelo – Vista – Template) de Django:

```
Navegador  ──►  URLs  ──►  Vista  ──►  Modelo  ──►  PostgreSQL
                                │
                                ▼
                            Template (HTML)
```

- **Modelo:** clases de Python que representan las tablas. Nunca se escribe SQL a mano:
  el ORM de Django lo genera.
- **Vista:** recibe la petición, consulta los modelos y elige qué mostrar.
- **Template:** el HTML que ve la clienta.
- **Migraciones:** archivos versionados que llevan la base de datos desde un estado al
  siguiente. Son la fuente de verdad del esquema (ver [nota sobre el `.sql`](#sobre-el-archivo-sql)).

### Las apps y su responsabilidad

El código se divide en tres apps, cada una dueña de una parte del dominio:

| App | Responsabilidad | Modelos |
|---|---|---|
| **`clientes`** | Quién usa el sistema: clientes registrados y personal, con sus roles y direcciones. | `Usuario`, `Direccion` |
| **`catalogo`** | Qué se vende: categorías, productos, precios, stock y su historial. | `Categoria`, `Producto`, `Recomendacion`, `HistorialInventario` |
| **`pedidos`** | La transacción: carrito, pedidos y plata. | `Carrito`, `DetalleCarrito`, `Pedido`, `DetallePedido`, `MovimientoFinanciero` |

`config/` no es una app: contiene la configuración del proyecto (`settings.py`, `urls.py`).

### Flujo básico

**Lado clienta**

1. Entra al catálogo y filtra por categoría. Solo ve productos con `activo=True`.
2. Agrega productos a un carrito. Si está registrada, el carrito se asocia a su
   `usuario`; si es invitada, a un `token_sesion` del navegador. **Esto permite comprar
   sin registrarse.**
3. Al pagar elige **retiro en tienda** o **despacho** (`metodo_envio`) y deja sus datos
   de contacto, que se guardan en el propio `Pedido` (`nombre_comprador`,
   `email_comprador`, `telefono_comprador`). Por eso `Pedido.usuario` puede quedar vacío.
4. El pedido nace con `estado_pedido = pendiente` y `estado_pago = pendiente`.

**Lado administradora**

5. Ve el pedido en `/admin/`, confirma el pago y avanza el estado
   (`pendiente → pagado → preparando → enviado → entregado`).
6. Al mover stock queda un registro en `HistorialInventario` con quién lo hizo y por qué.
7. La **ayudante** entra al mismo panel, pero solo puede ver y editar productos y
   precios: los pedidos, los clientes y las finanzas le aparecen bloqueados.

**Detalle importante:** `DetallePedido` guarda `precio_unitario` y `costo_unitario`
copiados al momento de la compra. Así, si mañana sube el precio del producto, los pedidos
antiguos conservan el precio que la clienta pagó de verdad.

### Sobre el archivo `.sql`

El esquema original del equipo está en `database/schema.sql` y se conserva como
**documento de diseño**. La fuente de verdad del esquema son las **migraciones de
Django** (`managed = True`), porque:

- El `.sql` tal como está **no se puede ejecutar en PostgreSQL** (usa el tipo `datetime`,
  que no existe en Postgres, y tiene una llave foránea invertida que Postgres rechaza).
- Con migraciones, cualquier cambio de esquema queda versionado en Git y se aplica con un
  comando, sin que nadie edite SQL a mano.
- Con `managed = False` Django no puede crear la base de datos de prueba, lo que deja al
  proyecto sin tests automatizados.

No es necesario cargar el `.sql` para trabajar: basta `python manage.py migrate`.

## 4. Estructura de carpetas

```
Proyecto-am-belleza/
├── config/                  # Configuración del proyecto
│   ├── settings.py          # Apps, base de datos, idioma, estáticos
│   └── urls.py              # Rutas principales
├── clientes/                # App: usuarios, roles y direcciones
│   ├── models.py
│   ├── admin.py
│   └── management/commands/
│       └── crear_roles.py   # Crea los grupos Administradora y Ayudante
├── catalogo/                # App: categorías, productos, stock
│   ├── models.py
│   ├── admin.py
│   ├── views.py             # Portada, catálogo y búsqueda por código de barras
│   └── urls.py
├── pedidos/                 # App: carrito, pedidos, finanzas
│   ├── models.py
│   └── admin.py
├── templates/               # Plantillas HTML
│   ├── base.html            # Estructura común: encabezado, menú, pie
│   ├── partials/            # Menú y botones del encabezado (incl. botón Admin)
│   ├── error.html           # Base de 404, 403, 403_csrf y 500
│   ├── admin/               # Panel con el diseño de la tienda (base_site, login)
│   ├── catalogo/
│   │   ├── inicio.html      # Portada de la tienda (carrito, acceso, galería)
│   │   └── producto_list.html  # Catálogo completo por secciones
│   └── pedidos/mis_pedidos.html
├── static/                  # Archivos estáticos del frontend
│   ├── css/colores.css      # Paleta de colores (tienda y panel): edita aquí
│   ├── css/styles.css       # Estilos de la tienda
│   ├── css/admin.css        # Estilos del panel de administración
│   └── js/
│       ├── productos.js     # Datos del negocio (dirección); los productos vienen de la BD
│       ├── script.js        # Lógica: carrusel, pestañas, carrito, acceso, galería, búsqueda
│       └── admin_imagenes.js # Valida formato y peso de fotos en el panel
├── database/
│   └── schema.sql           # Esquema original (documento de diseño)
├── media/                   # Imágenes subidas (no se versiona)
├── .env.example             # Plantilla de configuración
├── .gitignore
├── requirements.txt
└── manage.py                # Comandos de Django
```

## 5. Instalación paso a paso

Necesitas **Python 3.12+**, **PostgreSQL 14+** y **Git** instalados.

### 5.1 Clonar el repositorio

```bash
git clone <URL-DEL-REPOSITORIO>
cd Proyecto-am-belleza
```

### 5.2 Crear y activar el entorno virtual

El entorno virtual aísla las librerías de este proyecto del resto del sistema.

```bash
python3 -m venv venv

# Linux o macOS
source venv/bin/activate
# Windows (PowerShell)
venv\Scripts\activate
```

Sabrás que está activo porque el prompt empieza con `(venv)`.

### 5.3 Instalar las dependencias

```bash
pip install -r requirements.txt
```

### 5.4 Crear la base de datos en PostgreSQL

```bash
sudo -u postgres psql
```

Dentro de `psql` (cambia la contraseña por una tuya):

```sql
CREATE DATABASE am_belleza;
CREATE USER am_belleza_user WITH PASSWORD 'tu_password_local';
ALTER ROLE am_belleza_user SET client_encoding TO 'utf8';
ALTER ROLE am_belleza_user SET timezone TO 'America/Santiago';
GRANT ALL PRIVILEGES ON DATABASE am_belleza TO am_belleza_user;
-- Necesario en PostgreSQL 15+ para que pueda crear tablas:
\c am_belleza
GRANT ALL ON SCHEMA public TO am_belleza_user;
-- Permite a Django crear la base de datos de prueba al correr los tests:
ALTER USER am_belleza_user CREATEDB;
\q
```

### 5.5 Configurar el archivo `.env`

Copia la plantilla y edítala con tus datos:

```bash
cp .env.example .env
```

Genera una `SECRET_KEY` y pégala en el `.env`:

```bash
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

> ⚠️ El archivo `.env` contiene credenciales y **está excluido de Git**. Nunca lo subas.

### 5.6 Aplicar las migraciones

Esto crea todas las tablas en PostgreSQL:

```bash
python manage.py migrate
```

### 5.7 Crear los roles

```bash
python manage.py crear_roles
```

### 5.7.1 Cargar el catálogo de ejemplo

Carga 40 productos en 17 categorías, cada uno con descripción, precio, stock, código
de barras EAN-13 y fotografía (fotos con licencia libre; créditos en
`catalogo/fixtures/fotos_ejemplo/CREDITOS.md`):

```bash
python manage.py cargar_catalogo_ejemplo
```

Es idempotente y **complementa** lo que ya exista: no duplica productos ni categorías y,
en productos existentes, solo rellena los campos vacíos (no toca precio ni stock).

### 5.8 Crear el usuario administrador

Te pedirá email, nombre y contraseña (el login es por **email**, no por nombre de usuario):

```bash
python manage.py createsuperuser
```

### 5.9 Levantar el servidor

```bash
python manage.py runserver
```

- Tienda (portada): http://127.0.0.1:8000/
- Listado de productos desde la BD: http://127.0.0.1:8000/productos/
- Panel de administración: http://127.0.0.1:8000/admin/

## 6. Roles y permisos

Los roles se implementan con los **grupos** de Django, no con una columna de texto. Así
los permisos los aplica el framework y no hay que programarlos a mano.

| Rol | Permisos | Cómo se asigna |
|---|---|---|
| **Administradora** | Acceso total: productos, categorías, stock, pedidos, clientes y finanzas. | Grupo `Administradora` |
| **Ayudante** | Solo ver, crear y editar **productos**, y ver categorías. No accede a pedidos, clientes ni movimientos financieros. | Grupo `Ayudante` |

**Botón Admin y acceso al panel:** ambos usan la misma regla,
`Usuario.puede_administrar`: la cuenta debe estar activa, tener `is_staff` **y** ser
superusuario o pertenecer a `Administradora` o `Ayudante`. Una cuenta con `is_staff`
pero sin rol no ve el botón ni entra a `/admin/`, aunque escriba la URL.

**Para dar acceso a alguien:** entra a `/admin/` → *Usuarios* → *Añadir usuario* → completa
nombre, email, contraseña y elige el **rol** (`Administradora` o `Ayudante`). El panel
marca `is_staff` y asigna el grupo solo. Para cambiar el rol, abre al usuario y elige
otro. Los **Clientes** (cuentas creadas en la tienda) y sus direcciones son de solo lectura.

Para cambiar qué puede hacer la ayudante, edita `PERMISOS_AYUDANTE` en
`clientes/management/commands/crear_roles.py` y vuelve a correr `python manage.py crear_roles`.

## 7. Estado actual y próximos pasos

**Listo y verificado**

- [x] Proyecto Django con las apps `catalogo`, `pedidos` y `clientes`
- [x] Configuración por `.env`, idioma `es-cl`, zona horaria `America/Santiago`
- [x] Los 11 modelos del esquema, con relaciones y restricciones de integridad
- [x] Usuario propio con login por email y roles por grupos
- [x] Panel de administración con buscadores y filtros
- [x] Comando `crear_roles` y permisos de ambos roles probados
- [x] Vista y URL de listado de productos
- [x] Portada de la tienda (HTML/CSS/JS en `templates/` y `static/`), con
      productos, categorías y fotos leídos desde la base de datos
- [x] **Acceso de clientes:** botón *Acceder*, registro real, cierre de sesión, bloqueo de
      15 min tras 5 intentos fallidos y ruta privada *Mis pedidos* (`/cuenta/pedidos/`)
- [x] **Botón Admin** solo visible para personal (`is_staff`); `/admin/` rechaza a
      cualquier otra cuenta aunque escriba la URL
- [x] **Carrito persistente** en la BD (por usuario o por sesión de invitado), agrupado
      por producto con controles `[-] cantidad [+]`, tope de stock y fusión del carrito
      de invitado al iniciar sesión
- [x] **Fotos:** foto principal + galería (`FotoProducto`) gestionadas en el panel; solo
      JPG/PNG/WEBP de hasta 5 MB
- [x] **Código de barras** único en `Producto` (opcional para productos existentes)
- [x] **Buscador único** en la tienda: por nombre (sin importar tildes) o escaneando el
      código de barras con un lector
- [x] **Modo día / noche** en la tienda y el panel (botón sol/luna, se recuerda por navegador)
- [x] **Inicio del panel simplificado:** 4 pantallas (Productos, Pedidos, Clientes,
      Usuarios) con botones directos y un «?» de ayuda en cada botón
- [x] **Consulta de pedidos** en el panel: estado, productos, cantidades, entrega y
      dirección; sin creación ni borrado manual
- [x] Tests automatizados (`python manage.py test`)

**Por hacer**

- [ ] **Checkout:** formulario de datos, elección de retiro o despacho, confirmación
- [ ] **Pagos con Webpay Plus** (Transbank) y registro de la transacción
- [ ] **Stock en tiempo real:** descontar stock al confirmar el pago, dentro de una
      transacción atómica, y registrar el movimiento en `HistorialInventario`
- [ ] **Costo de despacho** por comuna
- [ ] **Recuperar contraseña** de clientes
- [ ] **Emails** de confirmación de pedido
- [ ] **Buscador por nombre** y filtros de precio en el catálogo
- [ ] **Tests automatizados** del checkout y pagos
- [ ] **Despliegue** con `DEBUG=False`, `collectstatic` y servidor web

## 8. Cómo colaborar

Usamos un flujo de ramas simple. **Nunca se trabaja directo sobre `main`.**

```bash
# 1. Partir siempre desde main actualizado
git checkout main
git pull origin main

# 2. Crear una rama para tu tarea
git checkout -b feature/carrito

# 3. Trabajar y confirmar los cambios
git add .
git commit -m "Agrega modelo y vista del carrito"

# 4. Subir la rama
git push -u origin feature/carrito
```

Luego abre un **Pull Request** en GitHub hacia `main` y pide que alguien lo revise.

**Nombres de ramas**

| Prefijo | Para qué | Ejemplo |
|---|---|---|
| `feature/` | Funcionalidad nueva | `feature/webpay` |
| `fix/` | Corregir un error | `fix/stock-negativo` |
| `docs/` | Documentación | `docs/readme-instalacion` |

**Reglas del equipo**

1. Una rama por tarea; ramas cortas y enfocadas.
2. Mensajes de commit en español y en imperativo: *"Agrega validación de stock"*.
3. Antes de abrir el PR, corre `python manage.py check` y verifica que el servidor levante.
4. **Nunca subas el archivo `.env`** ni contraseñas.
5. Si cambias un modelo, incluye la migración generada en el commit.
# data_science-archivos
