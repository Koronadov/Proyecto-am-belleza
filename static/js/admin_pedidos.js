// Panel › Pedidos: botón «Ver productos» (en la lista y en la ficha del pedido).
// Abre una ventana con nombre, código de barras y cantidad de cada producto, y un
// botón «Listo» para marcar lo que ya se guardó. «Deshacer» lo desmarca si fue un error.
// El estado del pedido se ajusta solo en el servidor (Pagado → Preparando → Listo).
(function () {
  const csrf = () => (document.querySelector('[name=csrfmiddlewaretoken]') || {}).value || '';
  const esc = t => String(t).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  let ventana, botonOrigen, huboCambios = false;

  function crearVentana() {
    ventana = document.createElement('div');
    ventana.className = 'ventana-productos';
    // Mismo diseño que la ventana del carrito de la tienda (.ov .caja en styles.css).
    ventana.innerHTML = `<div class="caja-productos" role="dialog" aria-modal="true" aria-labelledby="tituloProductos">
        <h3 id="tituloProductos"></h3>
        <p class="estado-productos"></p>
        <div class="lista-productos"></div>
        <button type="button" class="cerrar-productos">Cerrar</button>
      </div>`;
    document.body.appendChild(ventana);
    ventana.addEventListener('click', e => {
      if (e.target === ventana || e.target.closest('.cerrar-productos')) cerrar();
      const b = e.target.closest('[data-listo]');
      if (b) marcar(b);
    });
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && ventana.classList.contains('abierta')) cerrar(); });
  }

  function fila(item, puedeMarcar) {
    const accion = !puedeMarcar ? ''
      : item.listo
        ? `<span class="marca-listo">✓ Listo</span>
           <button type="button" class="boton-deshacer" data-listo="false" data-url="${esc(item.url_listo)}">Deshacer</button>`
        : `<button type="button" class="boton-listo" data-listo="true" data-url="${esc(item.url_listo)}">Listo</button>`;
    return `<div class="item-producto${item.listo ? ' fila-lista' : ''}" data-id="${item.id}">
        <div class="nombre-producto"><span>${esc(item.nombre)}</span>
          <small>${item.codigo_barras ? 'Código ' + esc(item.codigo_barras) : 'Sin código de barras'}</small></div>
        <span class="cantidad-productos">x${item.cantidad}</span>
        <div class="accion-productos">${accion}</div></div>`;
  }

  function pintar(datos) {
    ventana.dataset.puede = datos.puede_marcar ? '1' : '';
    ventana.querySelector('h3').textContent = `Pedido #${datos.pedido}`;
    ventana.dataset.comprador = datos.comprador;
    ventana.querySelector('.lista-productos').innerHTML = datos.items.length
      ? datos.items.map(i => fila(i, datos.puede_marcar)).join('')
      : '<p class="estado-productos">Este pedido no tiene productos.</p>';
    contar();
  }

  function contar() {
    const filas = ventana.querySelectorAll('.item-producto');
    const listos = ventana.querySelectorAll('.item-producto.fila-lista').length;
    const avance = !filas.length ? ''
      : listos === filas.length ? '¡todos los productos listos!' : `${listos} de ${filas.length} listos`;
    ventana.querySelector('.estado-productos').textContent =
      [ventana.dataset.comprador, avance].filter(Boolean).join(' · ');
    if (botonOrigen) {
      const prog = botonOrigen.parentElement.querySelector('.progreso-listos');
      if (prog) {
        prog.textContent = `${listos}/${filas.length} listos`;
        prog.classList.toggle('completo', filas.length > 0 && listos === filas.length);
      }
    }
  }

  async function abrir(boton) {
    if (!ventana) crearVentana();
    botonOrigen = boton; huboCambios = false;
    ventana.querySelector('h3').textContent = 'Cargando…';
    ventana.dataset.comprador = '';
    ventana.querySelector('.estado-productos').textContent = '';
    ventana.querySelector('.lista-productos').innerHTML = '';
    ventana.classList.add('abierta');
    try {
      const r = await fetch(boton.dataset.url, { headers: { Accept: 'application/json' } });
      if (!r.ok) throw new Error();
      pintar(await r.json());
      ventana.querySelector('.cerrar-productos').focus();
    } catch (e) {
      ventana.querySelector('h3').textContent = 'No se pudieron cargar los productos.';
    }
  }

  async function marcar(boton) {
    boton.disabled = true;
    try {
      const r = await fetch(boton.dataset.url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
        body: JSON.stringify({ listo: boton.dataset.listo === 'true' }),
      });
      if (!r.ok) throw new Error();
      const item = await r.json();
      boton.closest('.item-producto').outerHTML = fila(item, true);
      huboCambios = true;
      // En la ficha del pedido, el selector de estado refleja el cambio automático
      // (así al guardar el formulario no se pisa con el valor antiguo).
      const selector = document.getElementById('id_estado_pedido');
      if (selector && item.estado_pedido) selector.value = item.estado_pedido;
      contar();
    } catch (e) {
      boton.disabled = false;
      alert('No se pudo guardar el cambio. Revisa tu conexión e intenta otra vez.');
    }
  }

  function cerrar() {
    ventana.classList.remove('abierta');
    // En la lista, la columna «estado» se actualiza recargando la página.
    if (huboCambios && !document.getElementById('id_estado_pedido')) location.reload();
    else if (botonOrigen) botonOrigen.focus();
  }

  document.addEventListener('click', e => {
    const b = e.target.closest('.btn-productos');
    if (b) { e.preventDefault(); abrir(b); }
  });
})();
