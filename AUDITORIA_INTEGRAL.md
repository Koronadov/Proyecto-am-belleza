# Auditoría integral de seguridad — AM Belleza (Django)

**Fecha:** 2026-12-04
**Alcance:** todo el repositorio (`catalogo`, `clientes`, `pedidos`, `config`, `templates`, `static/js`, configuración, dependencias e historial de Git). No solo los cambios pendientes.
**Modalidad:** revisión estática del código + análisis automatizado. No se modificaron archivos de la aplicación ni bases de datos, y no se ejecutaron pruebas destructivas.

---

## 1. Resumen ejecutivo

La aplicación tiene una base de seguridad cuidada en varios puntos que suelen fallar: el ORM se usa sin SQL crudo, las vistas privadas filtran por dueño (sin IDOR en `mis_pedidos` ni en el comprobante), los precios y totales se calculan en el servidor, el pago se valida contra el monto y la orden en el *commit* de Webpay, el CSRF está activo en todo salvo en el retorno de Transbank, el JS escapa todo lo que inserta con `innerHTML` y el panel de administración aplica una regla de acceso propia (`puede_administrar`).

Aun así, la auditoría identificó **5 hallazgos de criticidad media** (3 confirmados y 2 posibles) y **6 de criticidad baja o informativos**. No se encontraron hallazgos críticos ni altos confirmados. Esto **no** significa que la aplicación sea segura: quedan áreas que no pudieron verificarse (sección 7).

| ID | Criticidad | Estado | Título |
|----|-----------|--------|--------|
| M1 | Media | Confirmado | El identificador de sesión de Django se envía a Transbank |
| M2 | Media | Confirmado | Sobreventa: el stock no se reserva ni se valida al aprobar el pago |
| M3 | Media | Posible (configuración) | Webpay usa por defecto el ambiente de integración (falla abierta) |
| M4 | Media | Confirmado (dependencia) | Pillow 12.3.0 con vulnerabilidades conocidas, procesando subidas del personal |
| M5 | Media | Posible | Base de datos `demo.sqlite3` versionada y publicada en GitHub |
| B1 | Baja | Confirmado | Los comprobantes ligados a la sesión sobreviven al inicio de sesión |
| B2 | Baja | Confirmado | Límite de intentos de login débil y enumeración de cuentas en el registro |
| B3 | Baja | Confirmado | Integridad de pedidos y auditoría editable por la Administradora |
| B4 | Baja | Confirmado | Faltan endurecimientos de despliegue (HSTS, redirección SSL, proxy, CSP) |
| I1 | Informativo | Confirmado | `marshmallow` 3.26.1 con CVE de DoS (dependencia transitiva) |
| I2 | Informativo | Confirmado | `urlopen` sin restricción de esquema en un comando de desarrollo |

---

## 2. Arquitectura y superficie de ataque

**Stack:** Django 5.2.18, PostgreSQL en producción (SQLite en `local_settings.py` para la demo), `django-environ`, Pillow, `transbank-sdk` 6.1.0 (Webpay Plus).

**Aplicaciones:**
- `clientes`: modelo `Usuario` propio (login por email), `Cliente` (proxy), `Direccion`. Roles mediante los grupos `Administradora` y `Ayudante`.
- `catalogo`: `Categoria`, `Producto`, `FotoProducto`, `Recomendacion`, `HistorialInventario`. Vistas públicas de catálogo y búsqueda.
- `pedidos`: carrito persistente (usuario o token de invitado en la sesión), checkout, integración con Webpay, `Pedido`, `DetallePedido`, `MovimientoFinanciero`.
- `config`: `TiendaAdminSite`, que restringe `/admin/` con `Usuario.puede_administrar`.

**Endpoints públicos (sin autenticación):**

| Ruta | Método | Vista | Notas |
|------|--------|-------|-------|
| `/` | GET | `InicioView` | Catálogo como JSON (`json_script`) |
| `/productos/` | GET | `ProductoListView` | Filtro `seccion` validado contra la lista permitida |
| `/productos/buscar/?q=` | GET | `buscar` | Filtra en Python sobre el queryset |
| `/cuenta/acceder/` | POST JSON | `acceder` | CSRF, límite de intentos en caché |
| `/cuenta/registro/` | POST JSON | `registro` | CSRF, `validate_password` |
| `/cuenta/salir/` | POST | `LogoutView` | CSRF |
| `/carrito/`, `/carrito/agregar/`, `/carrito/actualizar/` | GET/POST JSON | `ver_carrito`, `modificar_carrito` | CSRF; tope por stock y 99 |
| `/checkout/` | GET/POST | `checkout` | Formulario con CSRF; crea el pedido y llama a Transbank |
| `/pago/webpay/retorno/` | GET/POST | `webpay_retorno` | **`@csrf_exempt`** (necesario para Transbank) |
| `/pago/resultado/<id>/` | GET | `resultado_pago` | Requiere que el pedido esté en la sesión o que sea del usuario |

**Endpoints autenticados:** `/cuenta/pedidos/` (`login_required`) y `/admin/` (personal), incluidas las rutas propias `/admin/pedidos/pedido/<pk>/productos/` y `.../<detalle_id>/listo/`.

**Entradas de archivos:** `Producto.imagen` y `FotoProducto.imagen`, solo desde el admin (Administradora o Ayudante).

**Terceros:** Transbank (creación y *commit* de transacciones). Open Beauty Facts (solo en el comando de desarrollo `cargar_demo_marcas`).

**Modelo de roles (`clientes/management/commands/crear_roles.py`):**
- `Administradora`: **todos** los permisos existentes (`Permission.objects.all()`).
- `Ayudante`: ver, añadir y cambiar `producto`; CRUD de `fotoproducto`; ver `categoria`.
- Clientes: sin `is_staff`; el registro público nunca otorga permisos (`clientes/views.py:109-110`).

---

## 3. Herramientas utilizadas

| Herramienta | Uso | Resultado |
|-------------|-----|-----------|
| Revisión manual | Todas las vistas, URLs, modelos, formularios, admins, señales, plantillas, `script.js` y `admin_pedidos.js`, `settings.py` | Fuente principal de los hallazgos |
| **Bandit** 1.x | `bandit -r catalogo clientes config pedidos` | 2 avisos B310 (I2); el resto son contraseñas de prueba en `tests.py` (falsos positivos) |
| **Semgrep** (`p/django`, `p/python`, `p/secrets`, `p/javascript`) | Todo el repositorio sin `venv/` ni `media/` | 3 resultados, todos falsos positivos (ver abajo); 0 secretos |
| **pip-audit** | Sobre `pip freeze` del `venv` del proyecto | 44 vulnerabilidades conocidas: Pillow 12.3.0 (M4) y marshmallow 3.26.1 (I1) |
| `manage.py check --deploy` | Con `DEBUG=False` (variables solo para esa ejecución) | W004 (HSTS) y W008 (SSL redirect), ver B4 |
| Búsqueda manual en el historial de Git (`git log --all -p`) | Patrones de claves, contraseñas y tokens | Solo valores de ejemplo en `.env.example`; `.env` nunca se versionó |
| **Gitleaks** | **No se ejecutó** | No estaba instalado y no se descargaron binarios externos. Se reemplazó con Semgrep `p/secrets` y la búsqueda manual en el historial |

**Falsos positivos de las herramientas, descartados tras revisión:**
- Semgrep `directly-returned-format-string` en `clientes/views.py:50`: es la clave de caché, no una respuesta HTTP.
- Semgrep `js-open-redirect` en `static/js/script.js:256`: `r.redirigir` lo valida el servidor con `url_has_allowed_host_and_scheme` (`clientes/views.py:39-45`).
- Semgrep `django-no-csrf-token` en `templates/pedidos/webpay_redirigir.html:11`: el formulario apunta a Transbank, un dominio externo; enviar el token CSRF ahí sería una fuga.
- Bandit B105 en `pedidos/carrito.py:117`: asigna una cadena vacía a `token_sesion`, no es una contraseña.

---

## 4. Hallazgos

### M1 — El identificador de sesión de Django se envía a Transbank
- **Criticidad:** Media. **Estado:** Confirmado.
- **Ubicación:** `pedidos/views.py:188-195`, `pedidos/webpay.py:216-220`.
- **Evidencia:**
  ```python
  # pedidos/views.py
  respuesta = webpay.crear_transaccion(pedido, request.session.session_key, ...)
  # pedidos/webpay.py
  return _transaccion().create(orden_de_compra(pedido), session_id[:61] or "invitado", ...)
  ```
- **Explicación técnica:** `session_key` es exactamente el valor de la cookie `sessionid`, la credencial de autenticación del usuario. Se envía como parámetro `session_id` de Webpay: Transbank lo guarda, lo muestra en el portal del comercio y lo devuelve en la respuesta del *commit*. Si se registran las respuestas de Transbank, también podría terminar en logs. Si la sesión sigue viva (2 semanas por defecto), quien vea ese dato puede suplantar al usuario.
- **Impacto y escenario:** una persona con acceso al portal de Transbank, a los logs de la integración o a un volcado de esas respuestas copia el valor en una cookie `sessionid` y entra con la cuenta del cliente: ve sus pedidos y datos personales y puede comprar a su nombre.
- **Mitigación:** no enviar el `session_key`. Usar un valor aleatorio no sensible, por ejemplo `secrets.token_hex(16)` guardado en el pedido, o simplemente `f"pedido-{pedido.pk}"`. El parámetro solo sirve para conciliar.

### M2 — Sobreventa: el stock no se reserva ni se valida al aprobar el pago
- **Criticidad:** Media. **Estado:** Confirmado (lógica de negocio).
- **Ubicación:** `pedidos/views.py:138-142` (validación sin bloqueo) y `pedidos/views.py:245-248` (descuento al aprobar).
- **Evidencia:**
  ```python
  # al crear el pedido: lectura sin select_for_update, sin reservar
  if not p.activo or d.cantidad > p.stock: ...
  # al aprobar el pago:
  producto.stock = max(producto.stock - d.cantidad, 0)
  ```
- **Explicación técnica:** el stock se comprueba al crear el pedido, pero no se reserva. Se descuenta recién cuando Webpay aprueba, y `max(..., 0)` oculta el déficit en silencio. Entre la creación y el pago pueden pasar varios minutos.
- **Impacto y escenario:** queda 1 unidad. Dos clientes (o una misma persona con dos navegadores) hacen checkout a la vez y ambos pagan. Los dos pedidos quedan `PAGADO`, el stock queda en 0 sin error y la tienda cobró un producto que no puede entregar. Lo mismo pasa si el personal baja el stock en el admin mientras hay pagos en curso.
- **Mitigación:** en `_aprobar`, bloquear el producto (`select_for_update`, ya presente) y, si `stock < cantidad`, marcar el pedido para reembolso o revisión en vez de saturar a 0. Opcionalmente, reservar stock al crear el pedido y liberarlo cuando se cancele o venza (por ejemplo, a los 30 minutos).

### M3 — Webpay usa por defecto el ambiente de integración (falla abierta)
- **Criticidad:** Media. **Estado:** Posible (depende del despliegue).
- **Ubicación:** `config/settings.py:109`, `pedidos/webpay.py:194-202`.
- **Evidencia:** `WEBPAY_AMBIENTE = env("WEBPAY_AMBIENTE", default="integracion")`. Con `DEBUG=False` (el valor por defecto de producción), nada impide usar las credenciales públicas de prueba.
- **Explicación técnica:** si en producción se omite la variable `WEBPAY_AMBIENTE=produccion`, la tienda funciona normalmente pero contra el ambiente de integración. Ahí las tarjetas de prueba (publicadas, incluso, en el docstring de `pedidos/webpay.py`) devuelven `AUTHORIZED`, y `aprobado()` marca el pedido como `PAGADO`, descuenta stock y registra un `INGRESO`.
- **Impacto y escenario:** un comprador paga con la VISA de prueba `4051 8856 0044 6623` y obtiene un pedido «pagado» sin que se cobre dinero real.
- **Mitigación:** fallar en cerrado. Si `not DEBUG` y `WEBPAY_AMBIENTE != "produccion"`, lanzar `ImproperlyConfigured` (o exigir un indicador explícito como `PERMITIR_WEBPAY_INTEGRACION=True`). Mostrar además un aviso visible en el admin cuando se usa integración.

### M4 — Pillow 12.3.0 con vulnerabilidades conocidas, procesando subidas del personal
- **Criticidad:** Media. **Estado:** Confirmado (versión vulnerable instalada). La explotabilidad concreta no se verificó.
- **Ubicación:** `requirements.txt` (`Pillow>=11.0`, sin versión fija), `catalogo/models.py` (`ImageField` de `Producto` y `FotoProducto`), `catalogo/validators.py`.
- **Evidencia:** pip-audit reporta unos 42 avisos sobre `pillow 12.3.0`, corregidos en **13.0.0**: lecturas y escrituras fuera de límites, *use-after-free* y *double free* en decodificadores TIFF, JPEG, GIF, FlashPix y MPO, además de avisos sobre EPS y Ghostscript.
- **Explicación técnica:** `ImageField` abre el archivo subido con `PIL.Image.open()` y lo verifica. Pillow detecta el formato **por contenido, no por extensión**, así que `FileExtensionValidator` (`.jpg`, `.png`, `.webp`) no impide que se procesen un TIFF, MPO o GIF renombrados a `.jpg`.
- **Impacto y escenario:** una cuenta `Ayudante` (rol de bajo privilegio, solo catálogo) o una cuenta de personal comprometida sube un archivo `.jpg` manipulado que dispara un fallo de memoria en Pillow. En el peor caso, eso permitiría ejecutar código en el servidor y escalar de «ayudante» a control total. Requiere una cuenta de personal, por eso no se clasifica como alta.
- **Mitigación:** actualizar a `Pillow>=13.0.0` y fijar las versiones (`pip-compile` con hashes). Restringir los formatos al decodificar (`Image.open(f, formats=["JPEG","PNG","WEBP"])` en un validador propio) y, idealmente, re-codificar las imágenes al guardarlas.

### M5 — Base de datos `demo.sqlite3` versionada y publicada en GitHub
- **Criticidad:** Media. **Estado:** Posible (no se inspeccionó el contenido).
- **Ubicación:** `demo.sqlite3` (versionada en los commits `d0f063c` y `22e0876`; remoto `origin` en GitHub).
- **Evidencia:** `git log -- demo.sqlite3` muestra el archivo en dos commits. `.gitignore` excluye `db.sqlite3`, pero no `demo.sqlite3`.
- **Explicación técnica:** una base de Django contiene normalmente `clientes_usuario` (emails, nombres, teléfonos y *hashes* de contraseñas), `django_session` (sesiones que podrían seguir vigentes), direcciones y pedidos. Lo que se publica en Git queda en el historial aunque luego se borre el archivo.
- **Impacto y escenario:** si el repositorio es público o se comparte, cualquiera puede descargar la base: obtener datos personales, crackear sin conexión los hashes de cuentas de personal con contraseñas débiles o de demo, o reutilizar sesiones no expiradas si el mismo `SECRET_KEY` se usa en otro entorno.
- **Mitigación:** revisar qué contiene. Si hay datos reales o cuentas reutilizadas, cambiar esas contraseñas y el `SECRET_KEY` e invalidar las sesiones. Sacar el archivo del repositorio (`git rm --cached`), añadir `*.sqlite3` a `.gitignore` y, si hubo datos sensibles, reescribir el historial (`git filter-repo`). Para datos de demo, usar *fixtures* sin cuentas reales.

### B1 — Los comprobantes ligados a la sesión sobreviven al inicio de sesión
- **Criticidad:** Baja. **Estado:** Confirmado.
- **Ubicación:** `pedidos/views.py:124-127` (`_recordar`), `pedidos/views.py:338` (`resultado_pago`).
- **Explicación técnica:** `django.contrib.auth.login()` rota la clave de sesión pero **conserva los datos** cuando la sesión anterior era anónima. La lista `pedidos_webpay` de una compra como invitado pasa a la sesión del usuario que inicia sesión después en el mismo navegador.
- **Escenario:** en un computador compartido (por ejemplo, el de la tienda), una persona compra como invitada y luego otra inicia sesión con su cuenta. La segunda puede abrir `/pago/resultado/<id>/` de la primera y ver su nombre, email, dirección, los últimos 4 dígitos de la tarjeta y el código de autorización.
- **Mitigación:** limpiar `SESION_PEDIDOS` y `SESION_DESCONTADOS` en la señal `user_logged_in` (ya existe en `pedidos/apps.py`), o asociar los pedidos de invitado a la cuenta solo si el email coincide.

### B2 — Límite de intentos de login débil y enumeración de cuentas en el registro
- **Criticidad:** Baja. **Estado:** Confirmado.
- **Ubicación:** `clientes/views.py:48-72` y `clientes/views.py:99-100`.
- **Explicación técnica:**
  - La clave del contador es `IP + email`. Un ataque de *password spraying* (una contraseña probada contra muchos emails desde una IP) o distribuido (muchas IP contra un email) no se limita.
  - No hay `CACHES` configurado: se usa `LocMemCache`, que vive en cada proceso. Con varios *workers* de gunicorn o uwsgi, cada uno tiene su propio contador.
  - El login responde con un mensaje genérico, pero el registro dice «Ya existe una cuenta con ese correo», lo que permite enumerar cuentas.
  - `REMOTE_ADDR` detrás de un proxy inverso será la IP del proxy: todos los usuarios comparten contador, lo que permite bloquear a otros.
- **Mitigación:** usar una caché compartida (Redis), añadir un contador por email independiente de la IP y uno global por IP, considerar `django-axes`, y limitar también el registro (rate limit o captcha). La enumeración por registro es difícil de evitar del todo; mitigarla con límites de velocidad.

### B3 — Integridad de pedidos y auditoría editable por la Administradora
- **Criticidad:** Baja (requiere el rol de mayor privilegio). **Estado:** Confirmado.
- **Ubicación:** `pedidos/admin.py:198-224` (`estado_pedido` y `estado_pago` no son de solo lectura), `catalogo/admin.py:128-133`, `pedidos/admin.py:410-414`, `catalogo/admin.py:105` (`list_editable` de `stock` y `precio_venta`), `clientes/admin.py:65-107`.
- **Explicación técnica:**
  - Se puede cambiar `estado_pago` de `pendiente` a `aprobado` a mano: el pedido queda «pagado» sin cobro en Transbank, sin `MovimientoFinanciero` y sin descontar stock.
  - `HistorialInventario` y `MovimientoFinanciero` se pueden editar y borrar, así que el registro de auditoría no es confiable.
  - Los cambios de stock por el admin (incluido `list_editable`) no generan `HistorialInventario`.
  - Una Administradora (que no es superusuaria) puede cambiar la contraseña, el rol o la activación de un superusuario, porque `UsuarioAdmin` lista a todo `is_staff=True`.
- **Escenario:** una cuenta de Administradora comprometida, o una persona con malas intenciones, marca pedidos como pagados para despachar mercadería sin cobro y borra los rastros.
- **Mitigación:** dejar `estado_pago` de solo lectura (solo lo cambia el flujo de Webpay o una acción explícita de reembolso). Dejar el historial y los movimientos en solo lectura y sin borrado. Registrar los ajustes de stock en `save_model`. Excluir a los superusuarios del `UsuarioAdmin` para quien no es superusuario.

### B4 — Faltan endurecimientos de despliegue
- **Criticidad:** Baja. **Estado:** Confirmado (salida de `check --deploy` y revisión de `settings.py`).
- **Ubicación:** `config/settings.py`.
- **Detalle:**
  - `SECURE_HSTS_SECONDS` no está definido (W004) y `SECURE_SSL_REDIRECT` no está en `True` (W008).
  - No hay `SECURE_PROXY_SSL_HEADER`: detrás de un proxy TLS, `request.is_secure()` es falso, el `return_url` enviado a Webpay (`build_absolute_uri`) sale con `http://` y `_destino` usa `require_https=False`.
  - No hay `CSRF_TRUSTED_ORIGINS` para el dominio HTTPS (Django 4+ lo exige en algunos escenarios con proxy).
  - No hay Content-Security-Policy. Django 5.2 no la trae: requiere `django-csp` o el servidor web.
  - `SESSION_COOKIE_AGE` usa el valor por defecto de 2 semanas, algo largo para cuentas de personal con acceso a datos personales.
- **Mitigación:** definir esos ajustes para producción, añadir una CSP básica y considerar sesiones más cortas para el personal.

### I1 — `marshmallow` 3.26.1 (PYSEC-2026-1605, DoS)
- Dependencia transitiva de `transbank-sdk`. El fallo afecta a `Schema.load(..., many=True)` con entradas grandes. La aplicación no le pasa datos del usuario, así que el riesgo práctico es bajo. Actualizar a 3.26.2 o superior si `transbank-sdk` lo permite.

### I2 — `urlopen` sin restricción de esquema (Bandit B310)
- `catalogo/management/commands/cargar_demo_marcas.py:207,213`. Es un comando de desarrollo, sin datos del usuario; la URL de la imagen viene de la API HTTPS de Open Beauty Facts. No es explotable sin controlar ese servicio. Se recomienda validar que la URL empiece con `https://` y, como dice su propio docstring, no entregar este comando ni las fotos con derechos de autor.

---

## 5. Controles verificados que funcionan correctamente

Se comprobaron en el servidor, no solo en la interfaz:

- **SQL injection:** no hay `raw()`, `extra()`, `cursor.execute` ni SQL formateado. Todas las consultas usan el ORM con parámetros.
- **IDOR:** `mis_pedidos` filtra por `usuario=request.user`. `resultado_pago` exige que el pedido esté en la sesión o que sea del usuario y responde 404 en otro caso. El carrito se obtiene siempre por usuario o token de sesión, nunca por un ID del cliente. Las rutas del admin `productos_json` y `marcar_listo` pasan por `admin_view` y verifican `has_view_permission` y `has_change_permission`.
- **Manipulación de precios:** el carrito y el pedido usan `precio_venta` del servidor. Los totales se recalculan. `aprobado()` compara `amount` y `buy_order` con el pedido. Se rechazan cantidades negativas y booleanas (`_entero`), con tope por stock y en 99.
- **Webpay:** el *commit* se hace en el servidor, el retorno es idempotente (solo procesa pedidos `PENDIENTE` y `PENDIENTE`, con `select_for_update`) y el caso de *timeout* exige que el pedido pertenezca a la sesión.
- **CSRF:** el middleware está activo. Las llamadas `fetch` envían `X-CSRFToken`. El logout es solo por POST. La única exención (`webpay_retorno`) está justificada y no ejecuta acciones sin token de Transbank.
- **XSS:** autoescape activo, sin `|safe`, `mark_safe` ni `{% autoescape off %}`. Los datos van con `json_script`. `script.js` y `admin_pedidos.js` escapan todo con `esc()` antes de `innerHTML`. `format_html` se usa correctamente en el admin.
- **Redirección abierta:** `_destino` usa `url_has_allowed_host_and_scheme`.
- **Escalada en el registro:** `create_user` sin campos de rol; `is_staff` solo se asigna desde `UsuarioAdmin`.
- **Panel:** `has_permission` y `TiendaLoginForm` exigen `puede_administrar`. El rol `Ayudante` no tiene permisos sobre pedidos, clientes ni finanzas.
- **Fijación de sesión:** `login()` rota la clave. La cookie es HttpOnly y `SameSite=Lax`, y `Secure` cuando `DEBUG=False`.
- **Secretos:** `SECRET_KEY` y las credenciales de la base y de Webpay se leen desde `.env`, que nunca se versionó. `.env.example` solo tiene valores de ejemplo. El `SECRET_KEY` local tiene 50 caracteres y no es el `django-insecure-*` por defecto (su valor no se reproduce aquí).
- **Archivos:** las subidas solo las hace el personal, con extensiones limitadas, 5 MB como máximo y validación de imagen por Pillow. Django sanea los nombres, así que no hay *path traversal*. `MEDIA` se sirve desde Django solo con `DEBUG=True`.

---

## 6. Recomendaciones priorizadas

1. **M1:** dejar de enviar `session_key` a Transbank (cambio de una línea).
2. **M3:** hacer que la configuración falle si se usa Webpay de integración con `DEBUG=False`.
3. **M4:** actualizar Pillow a 13.0.0 o superior, fijar las versiones de `requirements.txt` y restringir los formatos decodificados.
4. **M5:** revisar el contenido de `demo.sqlite3`, sacarla del repositorio y del historial si corresponde, y cambiar las credenciales afectadas.
5. **M2:** gestionar el stock insuficiente al aprobar (reembolso o revisión) y evaluar reservas de stock.
6. **B1 a B4:** limpiar la sesión al iniciar sesión, usar una caché compartida para los intentos de login, dejar en solo lectura los estados de pago y los registros de auditoría, y endurecer `settings.py` para producción.
7. Integrar `pip-audit`, `bandit` y `gitleaks` en CI.

---

## 7. Limitaciones de la auditoría y áreas no verificadas

- **Gitleaks no se ejecutó:** no estaba instalado y no se descargaron binarios. La búsqueda de secretos en el historial se hizo con Semgrep `p/secrets` y búsquedas manuales sobre `git log --all -p`, que pueden no detectar formatos de secreto no previstos.
- **No se inspeccionó el contenido de `demo.sqlite3`.** La consulta de solo lectura (solo conteos) fue bloqueada por la política de permisos del entorno. No se sabe si contiene datos reales, cuentas de personal o sesiones vigentes (M5 queda como «posible»).
- **No se sabe si el repositorio de GitHub es público o privado.** El impacto de M5 depende de ello.
- **Solo análisis estático:** no se levantó el servidor ni se hicieron pruebas dinámicas (DAST), de concurrencia (M2 se dedujo del código) ni de subida de archivos maliciosos (no se verificó la explotabilidad concreta de los CVE de Pillow).
- **No se ejecutó la suite de tests** (`catalogo/tests.py`, `clientes/tests.py`, `pedidos/tests.py`).
- **Infraestructura de producción no disponible:** servidor web o proxy, TLS, cabeceras añadidas por el proxy, la configuración real de PostgreSQL (usuarios, permisos, red), el servido de `media/`, los logs y las copias de seguridad.
- **Transbank:** no se verificó el comportamiento real del SDK ni del portal (por ejemplo, dónde se muestra o almacena `session_id`). M1 se basa en la API documentada de `create`.
- **Datos en la base de PostgreSQL de producción:** no se verificó si los grupos se crearon con `crear_roles`, ni si existen cuentas con `is_staff` y permisos asignados a mano fuera del modelo de roles.
- **Plantillas del admin sobrescritas** (`templates/admin/*.html`), `static/js/admin_imagenes.js` y `static/js/tema.js` se revisaron solo buscando patrones peligrosos (sin `innerHTML` ni `eval` con datos externos), no línea por línea.
- **Resultados de pip-audit:** son de la fecha de la auditoría y del entorno `venv` local; el entorno de producción puede tener otras versiones, porque `requirements.txt` usa rangos (`>=`).
- La ausencia de otros hallazgos **no** implica que la aplicación sea segura.
