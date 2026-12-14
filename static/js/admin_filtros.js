// Panel › listas: el botón del embudo (al lado de «Buscar») abre la ventana de filtros,
// con un desplegable por filtro. «Aplicar filtros» combina lo elegido en una sola URL.
(function () {
  const ventana = document.getElementById('ventanaFiltros');
  const boton = document.querySelector('.btn-filtros');
  if (!ventana || !boton) return;
  const selects = [...ventana.querySelectorAll('select[data-params]')];

  // Número de filtros activos en el botón (la primera opción de cada uno es «Todos»).
  const activos = selects.filter(s => s.selectedIndex > 0).length;
  const cuenta = boton.querySelector('.cuenta-filtros');
  if (activos) { cuenta.textContent = activos; cuenta.hidden = false; }

  function abrir() {
    ventana.hidden = false;
    ventana.classList.add('abierta');
    (selects[0] || ventana.querySelector('.cerrar-filtros')).focus();
  }
  function cerrar() {
    ventana.classList.remove('abierta');
    ventana.hidden = true;
    boton.focus();
  }

  function aplicar() {
    const url = new URLSearchParams(location.search);
    for (const s of selects) {
      const propios = s.dataset.params.split(',').filter(Boolean);
      propios.forEach(p => url.delete(p));
      const elegidos = new URLSearchParams(s.value.replace(/^\?/, ''));
      for (const [k, v] of elegidos) if (propios.includes(k)) url.append(k, v);
    }
    url.delete('p');  // vuelve a la primera página
    const q = url.toString();
    location.href = location.pathname + (q ? '?' + q : '');
  }

  boton.addEventListener('click', e => { e.preventDefault(); abrir(); });
  ventana.addEventListener('click', e => {
    if (e.target === ventana || e.target.closest('.cerrar-filtros')) cerrar();
    if (e.target.closest('.aplicar-filtros')) aplicar();
  });
  ventana.addEventListener('keydown', e => {
    if (e.key === 'Enter' && e.target.tagName === 'SELECT') { e.preventDefault(); aplicar(); }
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && ventana.classList.contains('abierta')) cerrar();
  });
})();
