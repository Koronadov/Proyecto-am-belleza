// Checkout: muestra la dirección y el costo de envío solo si se elige despacho.
// (Antes estaba en línea en checkout.html; se movió aquí para la CSP script-src 'self').
(function () {
  const radios = document.querySelectorAll('input[name="metodo_envio"]');
  const campo = document.getElementById('campoDireccion');
  const sub = +document.getElementById('subtotal').dataset.valor;
  const envioEl = document.getElementById('envio');
  const despacho = +envioEl.dataset.despacho;
  const clp = n => '$' + Math.round(n).toLocaleString('es-CL');
  function actualizar() {
    const elegido = document.querySelector('input[name="metodo_envio"]:checked');
    const esDespacho = elegido && elegido.value === 'despacho';
    campo.classList.toggle('off', !esDespacho);
    const envio = esDespacho ? despacho : 0;
    envioEl.textContent = clp(envio);
    document.getElementById('totalCheckout').textContent = clp(sub + envio);
  }
  radios.forEach(r => r.addEventListener('change', actualizar));
  actualizar();
})();
