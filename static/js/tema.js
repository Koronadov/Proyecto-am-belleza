// ============================================================
//  MODO DÍA / MODO NOCHE (tienda y panel de administración)
//  Se carga en el <head> para aplicar el tema antes de dibujar la página
//  (sin parpadeo). La elección se recuerda en este navegador.
// ============================================================
(function () {
  const CLAVE = 'am-tema';
  const raiz = document.documentElement;
  let tema = 'claro';
  try { tema = localStorage.getItem(CLAVE) || 'claro'; } catch (e) { /* almacenamiento bloqueado */ }

  function aplicar(nuevo) {
    tema = nuevo;
    if (tema === 'oscuro') raiz.setAttribute('data-tema', 'oscuro');
    else raiz.removeAttribute('data-tema');
    document.querySelectorAll('[data-tema-boton]').forEach(b => {
      const noche = tema === 'oscuro';
      b.setAttribute('aria-pressed', String(noche));
      b.setAttribute('aria-label', noche ? 'Cambiar a modo día' : 'Cambiar a modo noche');
      b.querySelector('.icono-sol')?.toggleAttribute('hidden', !noche);
      b.querySelector('.icono-luna')?.toggleAttribute('hidden', noche);
    });
  }

  aplicar(tema);
  document.addEventListener('DOMContentLoaded', () => {
    aplicar(tema);
    document.addEventListener('click', e => {
      if (!e.target.closest('[data-tema-boton]')) return;
      aplicar(tema === 'oscuro' ? 'claro' : 'oscuro');
      try { localStorage.setItem(CLAVE, tema); } catch (err) { /* sin almacenamiento: solo esta página */ }
    });
  });
})();
