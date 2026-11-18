// ============================================================
//  LÓGICA DE LA PÁGINA
//  Productos y categorías: base de datos (bloque #datos-tienda del HTML).
//  Carrito: se guarda en el servidor, así sobrevive a recargas y navegación.
// ============================================================
const $  = s => document.querySelector(s);
const $$ = s => document.querySelectorAll(s);
const pesos = n => '$' + n.toLocaleString('es-CL');
const esc = t => String(t ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const DATOS = JSON.parse($('#datos-tienda').textContent);
const PRODUCTOS = new Map(DATOS.productos.map(p => [p.id, p]));
const CSRF = document.querySelector('meta[name="csrf-token"]').content;

let categoria = 'capilar';   // sección abierta
let sub = 'Todos';           // pestaña de categoría abierta
let carrito = { items: [], total: 0, unidades: 0 };

// Mensaje flotante
function aviso(texto) {
  const a = $('#aviso');
  a.textContent = texto;
  a.classList.add('show');
  clearTimeout(aviso.t);
  aviso.t = setTimeout(() => a.classList.remove('show'), 2200);
}

// Petición al servidor. Las peticiones del carrito se encolan para que los clics
// rápidos en [+] / [-] lleguen en orden y el total nunca quede desfasado.
let cola = Promise.resolve();
function api(url, datos) {
  const tarea = cola.then(async () => {
    const r = await fetch(url, datos === undefined
      ? { credentials: 'same-origin' }
      : { method: 'POST', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': CSRF },
          body: JSON.stringify(datos) });
    let cuerpo = {};
    try { cuerpo = await r.json(); } catch { /* respuesta sin JSON */ }
    if (!r.ok) throw Object.assign(new Error(cuerpo.error || 'No se pudo completar la acción.'), { datos: cuerpo });
    return cuerpo;
  });
  cola = tarea.catch(() => {});
  return tarea;
}

// Foto: la principal del producto o un recuadro con la inicial si aún no tiene.
function foto(p, clase = 'foto') {
  const f = p.fotos[0];
  return f
    ? `<div class="${clase}"><img src="${esc(f.url)}" alt="${esc(f.alt)}" loading="lazy"></div>`
    : `<div class="${clase} sin-foto"><span>${esc(p.nombre.charAt(0))}</span></div>`;
}

function botonAgregar(p) {
  return p.stock > 0
    ? `<button class="agregar" data-add="${p.id}">Agregar</button>`
    : '<button class="agregar" disabled>Sin stock</button>';
}

// Tarjeta de producto
function tarjeta(p, destacado) {
  return `<article class="tarjeta">
    ${destacado ? '<span class="etiqueta">Destacado</span>' : ''}
    <button class="ver" data-ver="${p.id}" aria-label="Ver fotos de ${esc(p.nombre)}">${foto(p)}</button>
    <div class="info"><small>${esc(p.categoria)}</small><b>${esc(p.nombre)}</b>
      <div class="fila"><span>${pesos(p.precio)}</span>${botonAgregar(p)}</div>
    </div></article>`;
}

// Carrusel de inicio
function pintarDestacados() {
  const destacados = DATOS.productos.filter(p => p.destacado);
  $('#pista').innerHTML = destacados.length
    ? destacados.map(p => tarjeta(p, true)).join('')
    : '<p class="vacio">Pronto tendremos productos destacados.</p>';
}

// Página de una sección
function pintarTienda() {
  $('#titulo').textContent = DATOS.secciones[categoria];
  const subs = DATOS.categorias.filter(c => c.seccion == categoria).map(c => c.nombre);
  $('#pestanas').innerHTML = ['Todos', ...subs]
    .map(s => `<button class="pestana ${s == sub ? 'on' : ''}" data-sub="${esc(s)}">${esc(s)}</button>`).join('');
  const lista = DATOS.productos.filter(p => p.seccion == categoria && (sub == 'Todos' || p.categoria == sub));
  $('#grilla').innerHTML = lista.length
    ? lista.map(p => tarjeta(p)).join('')
    : '<p class="vacio">No hay productos en esta categoría por ahora.</p>';
}

// Detalle del producto con galería
let enDetalle = null;
function verProducto(p) {
  enDetalle = p;
  PRODUCTOS.set(p.id, p);   // el buscador puede traer datos más recientes
  $('#detCategoria').textContent = `${DATOS.secciones[p.seccion] || ''} · ${p.categoria}`;
  $('#detNombre').textContent = p.nombre;
  $('#detDescripcion').textContent = p.descripcion;
  $('#detPrecio').textContent = pesos(p.precio);
  $('#detStock').textContent = p.stock > 0 ? `${p.stock} disponibles` : 'Sin stock';
  $('#detCodigo').textContent = p.codigo_barras ? `Código de barras: ${p.codigo_barras}` : '';
  $('#detAgregar').disabled = p.stock <= 0;
  $('#detAgregar').textContent = p.stock > 0 ? 'Agregar al carrito' : 'Sin stock';
  mostrarFoto(0);
  $('#miniaturas').innerHTML = p.fotos.length > 1
    ? p.fotos.map((f, i) => `<button data-foto="${i}" class="${i ? '' : 'on'}" aria-label="Foto ${i + 1}"><img src="${esc(f.url)}" alt=""></button>`).join('')
    : '';
  $('#modalProducto').classList.add('open');
}
function mostrarFoto(i) {
  const f = enDetalle.fotos[i];
  $('#fotoGrande').classList.toggle('sin-foto', !f);
  $('#fotoGrande').innerHTML = f
    ? `<img src="${esc(f.url)}" alt="${esc(f.alt)}">`
    : `<span>${esc(enDetalle.nombre.charAt(0))}</span>`;
  $$('#miniaturas button').forEach(b => b.classList.toggle('on', +b.dataset.foto == i));
}

// Carrito: una línea por producto con [-] cantidad [+]
function pintarCarrito() {
  $('#cuenta').textContent = carrito.unidades;
  $('#items').innerHTML = carrito.items.length
    ? carrito.items.map(i => `<div class="item">
        <div><b>${esc(i.nombre)}</b><small>${pesos(i.precio)} c/u</small></div>
        <div class="cantidad">
          <button data-cambiar-cant="${i.producto_id}" data-cant="${i.cantidad - 1}" aria-label="Quitar uno">−</button>
          <span>${i.cantidad}</span>
          <button data-cambiar-cant="${i.producto_id}" data-cant="${i.cantidad + 1}" aria-label="Agregar uno" ${i.cantidad >= i.maximo ? 'disabled' : ''}>+</button>
        </div>
        <span class="subtotal">${pesos(i.subtotal)}</span>
        <button data-cambiar-cant="${i.producto_id}" data-cant="0" aria-label="Eliminar">✕</button>
      </div>`).join('')
    : '<p>Tu carrito está vacío.</p>';
  $('#total').textContent = pesos(carrito.total);
}

async function accionCarrito(url, datos, mensaje) {
  try {
    carrito = await api(url, datos);
    if (mensaje) aviso(mensaje);
  } catch (e) {
    if (e.datos && e.datos.carrito) carrito = e.datos.carrito;
    aviso(e.message);
  }
  pintarCarrito();
}
const agregar = id => accionCarrito('/carrito/agregar/', { producto_id: id, cantidad: 1 }, 'Agregado al carrito');
const fijarCantidad = (id, cantidad) => accionCarrito('/carrito/actualizar/', { producto_id: id, cantidad });

// Cambiar de pestaña principal: 'inicio' o una sección
function mostrar(vista) {
  const esInicio = vista == 'inicio';
  $$('.inicio').forEach(e => e.classList.toggle('off', !esInicio));
  $$('.cat').forEach(e => e.classList.toggle('off', esInicio));
  $$('nav a').forEach(a => a.classList.toggle('on', a.dataset.ir == vista));
  scrollTo(0, 0);
}
function irCategoria(c) { categoria = c; sub = 'Todos'; pintarTienda(); mostrar(c); }
function abrir(id) { $$('.ov.open').forEach(o => o.classList.remove('open')); $('#' + id).classList.add('open'); }

// Clics (un solo lugar para todos los botones)
document.addEventListener('click', e => {
  const b = e.target.closest('[data-ir],[data-sub],[data-add],[data-ver],[data-foto],[data-cambiar-cant],[data-abrir],[data-cambiar],[data-cerrar]');
  if (!b || b.disabled) return;
  const d = b.dataset;
  if (d.ir) { e.preventDefault(); d.ir == 'inicio' ? mostrar(d.ir) : irCategoria(d.ir); }
  if (d.sub) { sub = d.sub; pintarTienda(); }
  if (d.add) agregar(+d.add);
  if (d.ver) verProducto(PRODUCTOS.get(+d.ver));
  if (d.foto) mostrarFoto(+d.foto);
  if (d.cambiarCant) fijarCantidad(+d.cambiarCant, +d.cant);
  if (d.abrir) {
    // Acceder / Registro desde el encabezado: flujo normal, no el del pago.
    if (d.abrir != 'modalCarrito') accesoDesdePago(false);
    if (d.abrir == 'modalCarrito') opcionesCompra(false);
    $('#' + d.abrir).classList.add('open');
  }
  if (d.cambiar) { e.preventDefault(); abrir(d.cambiar); }
  if (b.hasAttribute('data-cerrar')) b.closest('.ov').classList.remove('open');
});
$$('.ov').forEach(o => o.onclick = e => { if (e.target == o) o.classList.remove('open'); });

$('#detAgregar').onclick = () => enDetalle && agregar(enDetalle.id);
// Pagar: con sesión va directo al checkout; sin sesión (existe #opcionesCompra)
// se muestran las opciones "Comprar como invitado" / "Iniciar sesión".
function opcionesCompra(visibles) {
  if (!$('#opcionesCompra')) return;
  $('#opcionesCompra').classList.toggle('off', !visibles);
  $('#pagar').classList.toggle('off', visibles);
  $('#seguirComprando').classList.toggle('off', visibles);
}
$('#pagar').onclick = () => {
  if (!carrito.items.length) return aviso('Agrega productos primero');
  if ($('#opcionesCompra')) return opcionesCompra(true);
  location.href = '/checkout/';
};
// Iniciar sesión desde el pago: ventana Acceder con botón Registrarse abajo y,
// al entrar (o registrarse), de vuelta a la tienda con el carrito abierto.
function accesoDesdePago(activo) {
  if (!$('#registroDesdePago')) return;
  siguiente = activo ? '/?carrito=1' : siguienteInicial;
  $('#registroDesdePago').classList.toggle('off', !activo);
  $('#notaRegistro').classList.toggle('off', activo);
}
if ($('#pagarConCuenta')) $('#pagarConCuenta').onclick = () => { accesoDesdePago(true); abrir('modalAcceder'); };

// Buscador: por nombre ("labial", "shampoo") o escaneando el código de barras
// (el lector escribe el código y presiona Enter). Si el código coincide o hay un
// solo resultado, se abre el producto; si hay varios, se muestran en la grilla.
async function buscar(texto) {
  texto = texto.trim();
  try {
    const r = await fetch('/productos/buscar/?q=' + encodeURIComponent(texto), { credentials: 'same-origin' });
    const datos = await r.json();
    if (!r.ok) { aviso(datos.error || 'No se pudo buscar.'); return false; }
    const lista = datos.productos;
    lista.forEach(p => PRODUCTOS.set(p.id, p));
    if (datos.exacto) { verProducto(datos.exacto); return true; }
    if (!lista.length) { aviso(`No encontramos productos para «${texto}».`); return false; }
    if (lista.length === 1) { verProducto(lista[0]); return true; }
    mostrarResultados(texto, lista);
    return true;
  } catch { aviso('No se pudo buscar. Revisa tu conexión.'); return false; }
}
function mostrarResultados(texto, lista) {
  $('#titulo').textContent = `Resultados para «${texto}»`;
  $('#pestanas').innerHTML = `<span class="vacio">${lista.length} productos encontrados</span>
    <button class="pestana" data-ir="inicio">✕ Limpiar búsqueda</button>`;
  $('#grilla').innerHTML = lista.map(p => tarjeta(p)).join('');
  mostrar('resultados');
}
$('#formBuscar').onsubmit = async e => {
  e.preventDefault();
  const input = e.target.q;
  if (input.value.trim().length < 2) return aviso('Escribe al menos 2 letras para buscar.');
  $$('.ov.open').forEach(o => o.classList.remove('open'));
  if (await buscar(input.value)) input.value = '';
};

// Acceder y registro (solo existen si no hay sesión iniciada)
const siguienteInicial = new URLSearchParams(location.search).get('next') || '';
let siguiente = siguienteInicial;
function formularioCuenta(form, url, validar) {
  if (!form) return;
  form.onsubmit = async e => {
    e.preventDefault();
    const error = form.querySelector('.error');
    const datos = Object.fromEntries(new FormData(form));
    const problema = validar(form);
    error.textContent = problema || '';
    if (problema) return;
    const boton = form.querySelector('button');
    boton.disabled = true;
    try {
      const r = await api(url, { ...datos, next: siguiente });
      location.href = r.redirigir;
    } catch (err) { error.textContent = err.message; boton.disabled = false; }
  };
}
const correoValido = v => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v.trim());
formularioCuenta($('#formAcceder'), '/cuenta/acceder/', f =>
  !correoValido(f.email.value) ? 'Ingresa un correo válido.' :
  !f.password.value ? 'Ingresa tu contraseña.' : '');
formularioCuenta($('#formRegistro'), '/cuenta/registro/', f =>
  !f.nombre.value.trim() ? 'Ingresa tu nombre.' :
  !correoValido(f.email.value) ? 'Ingresa un correo válido.' :
  f.password.value.length < 8 ? 'La contraseña debe tener al menos 8 caracteres.' : '');

$('#prev').onclick = () => $('#pista').scrollBy({ left: -270, behavior: 'smooth' });
$('#next').onclick = () => $('#pista').scrollBy({ left: 270, behavior: 'smooth' });

// Inicio: el carrito guardado se recupera del servidor
pintarDestacados(); pintarTienda(); pintarCarrito();
api('/carrito/').then(c => { carrito = c; pintarCarrito(); }).catch(() => aviso('No se pudo cargar tu carrito.'));

// Enlaces que llegan desde las otras páginas (y desde las rutas privadas, con ?acceder=1)
const params = new URLSearchParams(location.search);
const seccion = location.hash.slice(1);
if (DATOS.secciones[seccion]) irCategoria(seccion);
if (params.has('acceder') && $('#modalAcceder')) abrir('modalAcceder');
if (params.has('registro') && $('#modalRegistro')) abrir('modalRegistro');
if (params.has('carrito')) { opcionesCompra(false); abrir('modalCarrito'); }
if (PRODUCTOS.has(+params.get('producto'))) verProducto(PRODUCTOS.get(+params.get('producto')));
if (params.get('q') || params.get('codigo')) buscar(params.get('q') || params.get('codigo'));
