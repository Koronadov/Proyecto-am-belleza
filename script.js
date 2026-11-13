// ============================================================
//  LÓGICA DE LA PÁGINA (los datos están en productos.js)
// ============================================================
const $  = s => document.querySelector(s);
const $$ = s => document.querySelectorAll(s);
const pesos = n => '$' + n.toLocaleString('es-CL');

let categoria = 'capilar';   // categoría abierta
let sub = 'Todos';           // pestaña de subcategoría abierta
let carrito = [];            // posiciones de PRODUCTOS agregados

// Mensaje flotante
function aviso(texto) {
  const a = $('#aviso');
  a.textContent = texto;
  a.classList.add('show');
  setTimeout(() => a.classList.remove('show'), 2200);
}

// Tarjeta de producto (i = posición en PRODUCTOS)
function tarjeta(p, i, destacado) {
  return `<article class="tarjeta">
    ${destacado ? '<span class="etiqueta">Destacado</span>' : ''}
    <div class="foto" style="background:${p.color}"></div>
    <div class="info"><small>${p.sub}</small><b>${p.nombre}</b>
      <div class="fila"><span>${pesos(p.precio)}</span><button class="agregar" data-add="${i}">Agregar</button></div>
    </div></article>`;
}

// Carrusel de inicio
function pintarDestacados() {
  $('#pista').innerHTML = PRODUCTOS.map((p, i) => p.destacado ? tarjeta(p, i, true) : '').join('');
}

// Página de una categoría
function pintarTienda() {
  $('#titulo').textContent = CATEGORIAS[categoria].titulo;
  $('#pestanas').innerHTML = ['Todos', ...CATEGORIAS[categoria].subs]
    .map(s => `<button class="pestana ${s == sub ? 'on' : ''}" data-sub="${s}">${s}</button>`).join('');
  $('#grilla').innerHTML = PRODUCTOS
    .map((p, i) => ({ p, i }))
    .filter(({ p }) => p.categoria == categoria && (sub == 'Todos' || p.sub == sub))
    .map(({ p, i }) => tarjeta(p, i)).join('');
}

// Carrito
function pintarCarrito() {
  $('#cuenta').textContent = carrito.length;
  $('#items').innerHTML = carrito.length
    ? carrito.map((i, n) => `<div class="item"><span>${PRODUCTOS[i].nombre}</span><span>${pesos(PRODUCTOS[i].precio)} <button data-quitar="${n}">✕</button></span></div>`).join('')
    : '<p>Tu carrito está vacío.</p>';
  $('#total').textContent = pesos(carrito.reduce((suma, i) => suma + PRODUCTOS[i].precio, 0));
}

// Cambiar de pestaña principal: 'inicio', 'contacto' o una categoría
function mostrar(vista) {
  const esInicio = vista == 'inicio' || vista == 'contacto';
  $$('.inicio').forEach(e => e.classList.toggle('off', !esInicio));
  $$('.cat').forEach(e => e.classList.toggle('off', esInicio));
  $$('nav a').forEach(a => a.classList.toggle('on', a.dataset.ir == vista));
  vista == 'contacto' ? $('#ubicacion').scrollIntoView() : scrollTo(0, 0);
}
function irCategoria(c) { categoria = c; sub = 'Todos'; pintarTienda(); mostrar(c); }

// Clics (un solo lugar para todos los botones)
document.addEventListener('click', e => {
  const b = e.target.closest('[data-ir],[data-sub],[data-add],[data-quitar],[data-abrir],[data-cerrar]');
  if (!b) return;
  const d = b.dataset;
  if (d.ir) { e.preventDefault(); ['inicio', 'contacto'].includes(d.ir) ? mostrar(d.ir) : irCategoria(d.ir); }
  if (d.sub) { sub = d.sub; pintarTienda(); }
  if (d.add) { carrito.push(+d.add); pintarCarrito(); aviso('Agregado al carrito'); }
  if (d.quitar) { carrito.splice(+d.quitar, 1); pintarCarrito(); }
  if (d.abrir) $('#' + d.abrir).classList.add('open');
  if (b.hasAttribute('data-cerrar')) b.closest('.ov').classList.remove('open');
});
$$('.ov').forEach(o => o.onclick = e => { if (e.target == o) o.classList.remove('open'); });

$('#invitado').onclick = () => { aviso('Comprando como invitado'); irCategoria(categoria); };
$('#pagar').onclick = () => {
  if (!carrito.length) return aviso('Agrega productos primero');
  aviso('Aquí iría el pago'); $('#modalCarrito').classList.remove('open');
};
$('#formRegistro').onsubmit = e => {
  e.preventDefault();
  $('#modalRegistro').classList.remove('open');
  aviso('¡Cuenta creada, ' + e.target.nombre.value + '!');
  e.target.reset();
};
$('#prev').onclick = () => $('#pista').scrollBy({ left: -270, behavior: 'smooth' });
$('#next').onclick = () => $('#pista').scrollBy({ left: 270, behavior: 'smooth' });

// Ubicación y Google Maps (usa NEGOCIO.direccion)
$('#direccion').textContent = NEGOCIO.direccion;
$$('.mapa').forEach(a => a.href = 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(NEGOCIO.direccion));

// Inicio
pintarDestacados(); pintarTienda(); pintarCarrito();
