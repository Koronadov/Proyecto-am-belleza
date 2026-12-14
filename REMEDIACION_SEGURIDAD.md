# Remediación de seguridad — AM Belleza

**Base:** `AUDITORIA_INTEGRAL.md` (2026-12-04)
**Estado:** todas las fases ejecutadas. Los cambios están solo en el árbol de trabajo (**sin commit ni push**).
**Datos:** no se modificó ninguna base real. `demo.sqlite3` se inspeccionó en modo solo lectura e inmutable y su hash SHA-256 es idéntico antes y después. Los tests usaron bases desechables (SQLite en memoria y un clúster PostgreSQL temporal).

---

## 1. Resumen

| ID | Hallazgo original | Estado | Evidencia |
|----|-------------------|--------|-----------|
| M1 | La clave de sesión de Django se envía a Transbank | **Corregido** | 6 tests + control negativo |
| M2 | Sobreventa (stock sin reserva) | **Corregido** | 17 tests, 2 de concurrencia real en PostgreSQL, + control negativo |
| M3 | Webpay de integración por defecto (falla abierta) | **Corregido** | 9 tests, incluido el arranque real en subprocesos, + control negativo |
| M4 | Pillow 12.3.0 vulnerable; formato detectado por contenido | **Corregido** (Pillow 13.0.0 + validación del contenido) | 10 tests + control negativo; pip-audit ya no reporta Pillow |
| M5 | `demo.sqlite3` versionada | **Caracterizado y prevenido**: requiere una decisión tuya (ver §5) | Inspección de solo lectura; repo **PUBLIC** |
| B1 | Comprobantes de invitado tras el login | **Corregido** | 2 tests + control negativo |
| B2 | Límite de intentos débil / enumeración en el registro | **Corregido** el límite; enumeración **mitigada** | 5 tests + control negativo |
| B3 | Auditoría editable, estados de pago manuales, superusuarios | **Corregido** | 13 tests + controles negativos |
| B4 | HTTPS, HSTS, proxy, CSP | **Corregido** (configurable por entorno) | 6 tests + control negativo; `check --deploy` |
| I1 | marshmallow 3.26.1 (DoS) | **Pendiente, bloqueado**: `transbank-sdk` exige `marshmallow<=3.26.1` | pip-audit |
| I2 | `urlopen` sin restricción de esquema (comando demo) | **Corregido** | Bandit sin hallazgos |

**Tests:** antes había 86 y ahora hay **154** (68 nuevos y 2 existentes ajustados a propósito). Resultados: **SQLite 154 OK** (2 omitidos, los de concurrencia que requieren PostgreSQL) y **PostgreSQL 18.6: 154 OK, 0 omitidos**.

---

## 2. Archivos modificados o creados

| Archivo | Hallazgos | Cambio |
|---------|-----------|--------|
| `pedidos/models.py` | M1, M2 | Campos `sesion_pago` y `stock_descontado`; señal `pre_delete` que devuelve la reserva |
| `pedidos/migrations/0005_reserva_stock_y_sesion_pago.py` | M1, M2 | Nueva (`AddField` con valores por defecto) |
| `pedidos/stock.py` | M2 | Nuevo: reservar, liberar y vencer reservas |
| `pedidos/management/commands/liberar_reservas.py` | M2 | Nuevo comando para cron |
| `pedidos/views.py` | M1, M2 | Checkout reserva; `_cancelar` libera; `_aprobar` no descuenta; compatibilidad con pedidos anteriores |
| `pedidos/webpay.py` | M1 | `session_id` = `pedido.sesion_pago`; se verifica en el *commit* |
| `pedidos/apps.py` | B1 | Al iniciar sesión se olvidan los pedidos de invitado de la sesión |
| `pedidos/admin.py` | B3, M2 | `PedidoForm` con transiciones válidas; cancelar libera la reserva; movimientos financieros inmutables |
| `config/validacion_webpay.py` | M3 | Nuevo: validación pura de la configuración de Webpay |
| `config/settings.py` | M3, B2, B4 | Validación de Webpay; HTTPS, HSTS, proxy y `CSRF_TRUSTED_ORIGINS` por entorno; `CACHES` por `CACHE_URL`; middleware CSP |
| `config/middleware.py` | B4 | Nuevo: cabecera Content-Security-Policy |
| `.env.example` | M3, B4 | Documenta las nuevas variables |
| `requirements.txt` | M4 | `Pillow>=13.0.0,<14` |
| `catalogo/validators.py` | M4 | `inspeccionar_imagen()`: formato real, coincidencia con la extensión, dimensiones, decodificación completa |
| `catalogo/forms.py` | M4 | Nuevo: `ImagenSeguraField` |
| `catalogo/admin.py` | M4, B3, M2 | `field_classes` con `ImagenSeguraField`; stock como ajuste más historial; historial inmutable |
| `catalogo/management/commands/cargar_demo_marcas.py` | I2, M4 | Solo `https://`; Pillow restringido a JPEG, PNG y WEBP |
| `clientes/views.py` | B2 | Tres contadores de intentos de login y límite de registros por IP |
| `clientes/admin.py` | B3 | Una Administradora no ve ni edita superusuarios |
| `templates/pedidos/checkout.html`, `templates/pedidos/webpay_redirigir.html` | B4 | Scripts en línea movidos a archivos estáticos |
| `static/js/checkout.js`, `static/js/webpay_redirigir.js` | B4 | Nuevos (mismo código que antes estaba en línea) |
| `.gitignore` | M5 | `*.sqlite3` (no deja de versionar `demo.sqlite3`) |
| `pedidos/tests.py`, `catalogo/tests.py`, `clientes/tests.py`, `config/tests.py` (nuevo) | Todos | Tests |

**Entorno:** se actualizó Pillow de 12.3.0 a **13.0.0** en `venv/`.

---

## 3. Cambios y justificación técnica

### M1 — Clave de sesión enviada a Transbank
- Cada pedido genera `sesion_pago = secrets.token_urlsafe(32)` (43 caracteres, 256 bits de entropía, dentro del límite de 61 de Transbank), que es lo que se envía como `session_id`.
- `crear_transaccion()` ya no recibe datos de sesión.
- `aprobado()` exige que el `session_id` del *commit* coincida (los pedidos anteriores a la migración no lo tienen, y en ellos se omite la comparación).
- La asociación pago, pedido y usuario sigue igual (`buy_order`, `transaccion_id`, `usuario`).
- `webpay_retorno` no crea sesiones: volver con un token válido desde otro navegador no da acceso al comprobante. Ninguna URL, log ni respuesta contiene la clave de sesión (verificado por tests y `grep`).

### M2 — Sobreventa
- **Reserva atómica al crear el pedido:** `UPDATE producto SET stock = stock - n WHERE id = … AND activo AND stock >= n`. En PostgreSQL bloquea la fila y reevalúa la condición tras esperar (READ COMMITTED). En SQLite las escrituras van en serie. Las líneas se procesan en orden de `pk` (sin *deadlocks*) y el conjunto es todo o nada.
- **Liberación única:** ocurre en rechazo, error del *commit* o del *create*, anulación, error de formulario, *timeout*, cancelación desde el panel y eliminación del pedido. `stock_descontado` se cambia con un `UPDATE` condicional, así que liberar o descontar dos veces es imposible aunque Transbank repita el retorno.
- **Aprobación:** `_aprobar()` solo registra la venta (historial y movimiento financiero). El stock ya estaba reservado.
- **Vencimiento:** a los 30 minutos (el plazo que el proyecto ya usaba para pagos abandonados). Se ejecuta en cada checkout, cuando alguien pide más unidades de las disponibles y con `manage.py liberar_reservas`. Un pago que vuelve tras el vencimiento no se confirma, y por lo tanto no se cobra.
- **Pedidos anteriores a la migración:** el stock se descuenta antes del *commit*. Si no alcanza, no hay *commit* ni cobro.
- **Residual encontrado y corregido durante B3:** el panel guardaba el stock como valor absoluto y podía pisar reservas. Ahora aplica la **diferencia** respecto del valor que se mostró en el formulario (`show_hidden_initial`), también en la edición rápida de la lista, y nunca deja el stock en negativo.

### M3 — Configuración de Webpay
- `config/validacion_webpay.py` se ejecuta al cargar `settings`:
  - `WEBPAY_AMBIENTE` debe ser `integracion` o `produccion`;
  - `produccion` exige `WEBPAY_CODIGO_COMERCIO` (solo dígitos) y `WEBPAY_API_KEY`;
  - con `DEBUG=False`, el ambiente de integración solo se acepta con `WEBPAY_PERMITIR_INTEGRACION=True` explícito.
- Cualquier otra combinación detiene el arranque con un `ImproperlyConfigured` que explica cómo corregirlo.
- **Desarrollo (`DEBUG=True`) no cambia** y no se tocó ninguna credencial ni ambiente.

### M4 — Pillow e imágenes
- Pillow pasa a **13.0.0** (`requirements.txt`: `>=13.0.0,<14`). pip-audit ya no reporta vulnerabilidades en Pillow.
- **Por qué hacía falta un campo nuevo:** `forms.ImageField.to_python()` de Django abre el archivo con **todos** los decodificadores de Pillow antes de cualquier validador del modelo. `ImagenSeguraField` reemplaza ese paso por `inspeccionar_imagen()`, que:
  1. exige la extensión `.jpg`, `.jpeg`, `.png` o `.webp`;
  2. abre la imagen con `Image.open(..., formats=["JPEG", "PNG", "WEBP"])`, de modo que ningún otro decodificador (TIFF, GIF, EPS/Ghostscript…) llega a ejecutarse;
  3. rechaza imágenes de más de 6000 px por lado o más de 25 MP **antes de decodificar** (y convierte en error el aviso de *decompression bomb*);
  4. ejecuta `verify()` y además decodifica la imagen completa (`load()`), rechazando archivos truncados o malformados;
  5. exige que el contenido coincida con la extensión.
- Se usa en la foto principal y en la galería (`field_classes`). Se mantienen el límite de 5 MB y la validación de extensión que ya existían.

### M5 — Ver §5.

### B1 — Comprobantes de invitado
La señal `user_logged_in` (ya existente para fusionar el carrito) ahora elimina `pedidos_webpay` y `pedidos_descontados` de la sesión. La dueña sigue viendo sus pedidos por ser la propietaria.

### B2 — Límite de intentos y enumeración
- **Tres contadores en 15 minutos:**
  - IP + correo: 5 intentos (igual que antes);
  - correo desde cualquier IP: 10;
  - IP contra cualquier correo: 30.
- El correo se guarda resumido con SHA-256 en la clave de caché. El incremento es atómico (`add` + `incr`).
- `CACHES` ahora se lee de `CACHE_URL` (por defecto `locmemcache://`, igual que antes). En producción con varios procesos debe ser Redis o `dbcache`.
- **Registro:** máximo 10 intentos por IP y hora (responde 429 sin revelar si el correo existe). El mensaje «Ya existe una cuenta» se mantiene por usabilidad. Eliminar la enumeración por completo exige verificación por email, que el proyecto no tiene (ver §6).

### B3 — Integridad del panel
- **`PedidoForm`:**
  - el estado del pago no se puede cambiar desde el panel, salvo **aprobado → reembolsado**;
  - un pedido sin pago aprobado solo puede quedar *pendiente* o *cancelado*;
  - cancelarlo devuelve la reserva.
- **`HistorialInventario` y `MovimientoFinanciero`:** se pueden ver y añadir, pero no modificar ni borrar (también para el superusuario). Las correcciones se hacen con un movimiento nuevo.
- **Stock desde el panel:** cada cambio genera un registro en el historial (`entrada` al crear, `ajuste` al editar) con el usuario.
- **Superusuarios:** `UsuarioAdmin` los oculta a quien no es superusuario, también por URL directa y en el cambio de contraseña.

### B4 — HTTPS, HSTS y CSP
- **Con `DEBUG=False`, por defecto:**
  - `SECURE_SSL_REDIRECT=True`;
  - `SECURE_HSTS_SECONDS=3600` (subir a 31536000 una vez verificado);
  - `X_FRAME_OPTIONS="DENY"`, `nosniff` y `Referrer-Policy: same-origin`.
- **Configurables:** `CSRF_TRUSTED_ORIGINS`; `SECURE_PROXY_SSL_HEADER` solo con `USAR_PROXY_HTTPS=True`. En desarrollo no cambia nada.
- **CSP** (`config/middleware.py`, `CSP_MODO=enforce|report-only|off`):
  - `script-src 'self'`;
  - `style-src 'self' 'unsafe-inline'` más Google Fonts;
  - `frame-src` para Google Maps;
  - `form-action 'self' https://*.transbank.cl`;
  - `frame-ancestors 'none'` y `object-src 'none'`.

  Para que la CSP fuera compatible, los dos únicos `<script>` en línea (checkout y redirección a Webpay) se movieron, sin cambios, a `static/js/`. Un test recorre la tienda y el panel comprobando que no queden scripts en línea, atributos `on*=` ni URLs `javascript:`.

---

## 4. Pruebas ejecutadas

| Prueba | Resultado |
|--------|-----------|
| Línea base (antes de los cambios), SQLite | 86 OK |
| Suite completa, SQLite (`--settings=local_settings`) | **154 OK** (2 omitidos: requieren PostgreSQL) |
| Suite completa, PostgreSQL 18.6 (clúster temporal en el scratchpad, puerto 54329, detenido al terminar) | **154 OK, 0 omitidos** |
| Concurrencia M2: 8 compradores simultáneos por la última unidad | 1 pedido, stock 0 |
| Concurrencia M2: 20 descuentos simultáneos sobre 5 unidades | exactamente 5 éxitos, stock 0, nunca negativo |
| Controles negativos: cada test nuevo ejecutado contra el archivo **original** (restaurado después y verificado con `cmp`) | **todos fallan** como se esperaba: M1, M2, M3, M4, B1, B2, B3 (panel y superusuarios), B4 y CSP |
| pip-audit | Pillow: 0 vulnerabilidades (antes, unas 42). Queda solo marshmallow (I1) |
| Bandit (sin tests) | 1 aviso B105 en `pedidos/carrito.py:117`, falso positivo ya documentado (asigna una cadena vacía, no una contraseña) |
| Semgrep (`p/django`, `p/python`, `p/secrets`, `p/javascript`) | 2 resultados, los mismos falsos positivos documentados en la auditoría |
| `check --deploy` con `DEBUG=False` | Desaparecen W004 y W008. Quedan W005 y W021 (HSTS para subdominios y *preload*), intencionales hasta conocer el dominio |
| `makemigrations --check` | Sin cambios pendientes |

**Tests nuevos por clase (68):**
- `pedidos/tests.py`: `M1SesionPagoTests` (6), `M2ReservaStockTests` (15), `M2ConcurrenciaPostgresTests` (2), `B1ComprobanteInvitadoTests` (2), `B3PedidosPanelTests` (5);
- `catalogo/tests.py`: `M4ImagenesTests` (10), `B3StockPanelTests` (6);
- `clientes/tests.py`: `B2LimitesTests` (5), `B3SuperusuariosTests` (2);
- `config/tests.py`: `M3ValidacionWebpayTests` (7), `M3ArranqueRealTests` (2), `B4DespliegueTests` (2), `CSPTests` (4).

**Tests existentes ajustados (2), por cambio de comportamiento intencional:**
- `test_crea_pedido_y_redirige_a_webpay` ahora espera el stock reservado (3 en vez de 5);
- el *helper* `respuesta_commit` devuelve el `session_id` real del pedido.

**Casos de M4 cubiertos:**
- JPG, JPEG, PNG y WEBP válidos;
- PNG renombrado a `.jpg` y a `.webp`;
- TIFF, GIF y BMP renombrados;
- EPS renombrado (se verifica que Ghostscript **no** se invoca);
- JPEG y PNG truncados, solo cabecera, texto y archivo vacío;
- 6001 px de lado (se verifica que **no** se decodifica);
- 25 MP en el límite (acepta) y uno más (rechaza);
- extensión `.svg`;
- flujo completo del admin (foto principal y galería).

---

## 5. M5 — `demo.sqlite3`

**Inspección** (`mode=ro&immutable=1`, solo conteos y metadatos; no se leyeron ni se reproducen emails, nombres ni hashes):

| Dato | Valor |
|------|-------|
| Versionada en Git | Sí, en los commits `d0f063c` (2026-10-07) y `22e0876` (2026-11-18) |
| Visibilidad del repositorio en GitHub | **PUBLIC** |
| Usuarios | **1**: cuenta de personal (`is_staff`), rol **Administradora**, activa, con contraseña utilizable y con login registrado |
| Hash | `pbkdf2_sha256`, 1.000.000 iteraciones |
| Email | No es de un dominio de ejemplo (probablemente real) |
| Sesiones, pedidos, direcciones, carritos, movimientos | 0 |
| Catálogo | 1 categoría, 2 productos |

**Conclusión:** no hay datos de clientes, pedidos ni sesiones. Sí hay **una cuenta Administradora con un hash de contraseña publicado en un repositorio público**. PBKDF2 con un millón de iteraciones hace lento el ataque sin conexión, pero una contraseña débil o reutilizada puede crackearse. Si esa cuenta o esa contraseña existen en otro entorno o servicio, el riesgo es la toma de control del panel.

**Recomendación** (no ejecutada: requiere tu decisión):
1. **Ya:** cambiar la contraseña de esa cuenta en todo entorno donde exista, y en cualquier otro servicio donde se haya reutilizado.
2. Dejar de versionar el archivo: `git rm --cached demo.sqlite3` (el archivo local se conserva). `.gitignore` ya incluye `*.sqlite3`.
3. Como el repositorio es público, reescribir el historial (`git filter-repo --path demo.sqlite3 --invert-paths`) y hacer un *force push*. Esto afecta a cualquier otro clon, así que hay que coordinarlo con el equipo. Además, cualquier copia ya descargada no se puede recuperar, por eso el paso 1 es el importante.
4. Para la demo, generar la base desde comandos (`cargar_catalogo_ejemplo`, `crear_roles`) sin cuentas reales.

---

## 6. Pendientes y riesgos residuales

- **I1 (marshmallow 3.26.1):** `transbank-sdk` 6.1.0 exige `marshmallow<=3.26.1`. Queda pendiente hasta una versión del SDK que lo permita. Riesgo bajo: es un DoS en `Schema.load(many=True)` y la aplicación no le pasa datos del usuario.
- **Enumeración por registro (B2):** solo mitigada con el límite por IP. Eliminarla exige verificación por email (enviar un enlace y crear la cuenta al confirmarla), que necesita configurar un servidor de correo.
- **Bloqueo por correo (B2):** 10 intentos fallidos desde cualquier IP bloquean ese correo 15 minutos. Es una contrapartida deliberada frente a los ataques distribuidos: alguien podría bloquear temporalmente a una clienta.
- **Detrás de un proxy (B2/B4):** `REMOTE_ADDR` será la IP del proxy. Con `USAR_PROXY_HTTPS=True` se corrige el esquema, pero la IP real del cliente para los contadores requiere configurar el proxy (por ejemplo, `X-Forwarded-For` de confianza), lo que no se implementó.
- **Con `LocMemCache`** (sin `CACHE_URL`), los contadores siguen siendo por proceso.
- **CSP con `'unsafe-inline'` en `style-src`:** es necesario por el admin de Django y los atributos `style=` de las miniaturas. No se verificó la CSP en un navegador real. Los tests comprueban la cabecera y la ausencia de JS en línea, pero no recursos que el navegador cargue dinámicamente (por ejemplo, desde el iframe de Google Maps o una futura CDN de imágenes). Si aparecen bloqueos, `CSP_MODO=report-only` permite diagnosticar sin romper.
- **HSTS** empieza en 3600 s y sin subdominios ni *preload* (W005 y W021). Ajustarlo cuando se conozca el dominio.
- **Reembolsos (B3):** marcar un pago como *reembolsado* no devuelve stock automáticamente. Es una decisión de negocio que no se tomó aquí.
- **Reservas (M2):** sin cron, las reservas abandonadas se liberan solo cuando alguien hace checkout o pide más unidades de las disponibles. Programar `python manage.py liberar_reservas` cada 10 minutos.
- **Transbank real:** no se probó contra Transbank (ni integración ni producción), ya que todas las llamadas están simuladas. Que el *commit* devuelva `session_id` y que una transacción sin *commit* no se cobre son comportamientos documentados de Webpay Plus, no verificados aquí.
- **Imágenes ya subidas:** las que se subieron antes de M4 no se revalidaron (no se modificaron datos ni `media/`).
- **Tests o CI con `DEBUG=False`:** fallarán al arrancar si no se define `WEBPAY_PERMITIR_INTEGRACION=True` (es el comportamiento buscado en M3), y `SECURE_SSL_REDIRECT` responderá 301 al cliente de test. Para CI conviene `DEBUG=True` o definir esas variables.
- **Gitleaks** sigue sin ejecutarse (no se descargaron binarios). La búsqueda de secretos se hizo con Semgrep `p/secrets` y revisión manual del historial.
- **PostgreSQL:** el usuario del proyecto no tiene `CREATEDB`. No se cambiaron sus permisos: se usó un clúster temporal.

## 7. Pasos para desplegar estos cambios

1. `pip install -r requirements.txt` (instala Pillow 13).
2. `python manage.py migrate` (aplica `pedidos 0005`).
3. En producción, definir en `.env`:
   - `WEBPAY_AMBIENTE=produccion`, con `WEBPAY_CODIGO_COMERCIO` y `WEBPAY_API_KEY` (o `WEBPAY_PERMITIR_INTEGRACION=True` para una demo);
   - `CSRF_TRUSTED_ORIGINS`;
   - `CACHE_URL` (Redis o `dbcache`);
   - `USAR_PROXY_HTTPS=True` si hay un proxy TLS.
4. Programar `python manage.py liberar_reservas` en cron cada 10 minutos.
5. Revisar la tienda y el panel en un navegador con `CSP_MODO=report-only` antes de pasar a `enforce`.
6. Resolver M5 (§5).

---

## 8. Ajustes tras la revisión del usuario

- **Estado del pedido desde la lista** (`pedidos/admin.py`, `static/js/admin_pedidos.js`): en vez del desplegable, cada pedido pagado tiene **un solo botón** según el método de envío: *Retiro en tienda* → «Marcar entregado»; *Despacho* → «Marcar enviado» y después «Marcar entregado». Al pincharlo aparece una ventana de advertencia («¿Seguro que quieres marcar el pedido #N de X como «Entregado»?»), que avisa además si faltan productos por marcar como listos. El servidor solo acepta el paso que corresponde (`Pedido.siguiente_estado_entrega`), por POST, con permiso de edición, y lo registra en el historial. Los pedidos sin pago no muestran botón. 5 tests (`EstadoDesdeLaListaTests`).
- **Encabezado del panel** (`templates/admin/base_site.html`): se quitó el «?» de ayuda de Ver tienda, Contraseña, modo día/noche y Salir. Los «?» del inicio y de los botones de guardar no cambian.

---

## 9. Segunda auditoría y remediación (2026-12-14)

Cubre lo que la auditoría del 4 de diciembre dejó sin verificar (§7 de `AUDITORIA_INTEGRAL.md`): pruebas dinámicas, búsqueda de secretos en todo el historial, revisión línea a línea del JS y de las plantillas del admin, y los cambios hechos después de la remediación.

### 9.1 Análisis ejecutados

| Análisis | Resultado |
|----------|-----------|
| pip-audit | **Django 5.2.18 con 9 CVE nuevos** (D1). marshmallow sigue (I1) |
| Bandit | Solo el falso positivo B105 conocido |
| Semgrep (`p/django`, `p/python`, `p/secrets`, `p/javascript`, `p/owasp-top-ten`) | Solo los 2 falsos positivos conocidos (§3 de la auditoría) |
| detect-secrets sobre **cada commit** del historial y el árbol actual | Solo valores de ejemplo (`tu_password_local`) y contraseñas de tests. Sin secretos reales |
| Revisión manual: `static/js/*.js`, plantillas del admin nuevas, vistas personalizadas de `pedidos/admin.py` | Sin hallazgos. Todo `innerHTML` pasa por `esc()`, las vistas comprueban permisos, POST y CSRF, y `volver` se valida con `url_has_allowed_host_and_scheme` |
| **DAST**: servidor con `DEBUG=False` contra una copia desechable de `demo.sqlite3` | Ver abajo |

**DAST, comprobado y correcto:**
- CSP, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy` y COOP presentes; cookies `Secure` y `SameSite=Lax`;
- el 404 no expone información de depuración;
- POST sin CSRF → 403; `Host` falso → 400;
- comprobantes ajenos → 404; rutas privadas redirigen al login;
- PUT/DELETE/TRACE rechazados;
- el retorno de Webpay con datos inventados → 404;
- cantidades del carrito negativas, booleanas, enormes o en texto → rechazadas;
- path traversal en `/static/` y `/media/` → sin fuga (un 500 de `runserver --insecure`, que no se usa en producción, viene de `safe_join` bloqueando la ruta).

### 9.2 Hallazgos nuevos y corrección

| ID | Criticidad | Hallazgo | Corrección |
|----|-----------|----------|------------|
| D1 | Media | Django 5.2.18: 9 CVE, entre ellos inyección SQL en `range`/`in` con alias, enumeración desde la lista del admin (rol Ayudante), XSS en `truncatechars_html` y caché por página | **5.2.20** (`requirements.txt`: `Django>=5.2.20,<6.0`) |
| N1 | **Media** | **`/admin/login/` sin límite de intentos** (confirmado por DAST: 40 intentos seguidos aceptados contra un correo que la tienda ya bloqueaba). Permitía fuerza bruta contra el personal y saltarse el bloqueo de la tienda | `TiendaLoginForm.clean()` usa los **mismos contadores** que la tienda (`clientes/limites.py`). Verificado por DAST: bloquea al 6.º intento |
| N2 | Baja | Detrás de un proxy, todos los clientes comparten la IP del proxy: 30 fallos de cualquiera bloqueaban el login de todos | `PROXIES_DE_CONFIANZA=N`: toma de `X-Forwarded-For` la IP que agregó el proxy (no la que escribe el cliente). Con 0, por defecto, la cabecera se ignora |
| N3 | Baja | Agotamiento de stock: el checkout (sin cuenta) reserva stock 30 min sin pagar y no tenía límite. Un script podía dejar la tienda «sin stock» | Máximo 5 checkouts por IP cada 30 min (`MAX_CHECKOUTS_IP`); solo cuentan los que reservan |
| N4 | Baja | Sesiones del personal de 2 semanas (pendiente de B4) | Las cuentas del panel expiran a las 8 h (`SESION_PERSONAL_SEGUNDOS`); las clientas, sin cambios |
| N5 | Informativo | `/productos/buscar/` sin tope de largo (recorre el catálogo en Python) | Máximo 100 caracteres |

**Archivos:** `clientes/limites.py` (nuevo), `clientes/views.py`, `config/admin.py`, `config/settings.py`, `pedidos/apps.py`, `pedidos/views.py`, `catalogo/views.py`, `.env.example`, `requirements.txt` y tests.

### 9.3 Pruebas

- **SQLite: 178 tests OK** (17 nuevos; 2 omitidos que requieren PostgreSQL). Los tests de checkout limpian la caché en `setUp`, porque el contador N3 vive ahí.
- **Controles negativos:** con cada corrección desactivada, su test falla (N1, N2, N3, N4, N5). Cada archivo se restauró y se verificó con `cmp`.
- `makemigrations --check` sin cambios; `check --deploy` solo con W005 y W021.
- `demo.sqlite3` sin cambios.
- **No se ejecutó en PostgreSQL** esta vez: los 2 tests de concurrencia (M2) siguen verificados solo en la ejecución del 4 de diciembre.

### 9.4 Pendiente (requiere decisiones)

1. **El repositorio `Koronadov/Proyecto-am-belleza` es PUBLIC** (verificado con `gh` el 2026-12-14), aunque el equipo lo creía privado. Pasarlo a privado: *Settings → General → Danger Zone*.
2. **Cambiar la contraseña de la cuenta Administradora de `demo.sqlite3`** en todo entorno donde exista: su hash está publicado desde el 7 de octubre.
3. **M5:** dejar de versionar `demo.sqlite3`. Ojo: `git rm --cached` hace que, al hacer `pull`, se **borre** la copia local de los compañeros; hay que avisarles antes.
4. **I1 (marshmallow):** sigue bloqueado por `transbank-sdk` 6.1.0 (la última).
5. **N3 residual:** un solo pedido puede reservar hasta todo el stock de un producto (tope del carrito: stock y 99). Un máximo de unidades por producto y pedido es una decisión de negocio.
6. En producción: `PROXIES_DE_CONFIANZA=1` si hay nginx delante, y `CACHE_URL` compartida (si no, los límites cuentan por proceso).
7. Sin CI: conviene ejecutar tests, `pip-audit` y `bandit` en cada push.
