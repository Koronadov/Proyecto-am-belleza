// Validación en el navegador de las fotos de productos (el servidor vuelve a validar).
document.addEventListener('change', e => {
  const input = e.target;
  if (input.type !== 'file' || !input.dataset.maxMb || !input.files.length) return;
  const archivo = input.files[0];
  const formatoOk = /\.(jpe?g|png|webp)$/i.test(archivo.name);
  const pesoOk = archivo.size <= input.dataset.maxMb * 1024 * 1024;
  if (!formatoOk || !pesoOk) {
    alert(!formatoOk
      ? 'Formato no permitido. Usa JPG, PNG o WEBP.'
      : `La imagen pesa más de ${input.dataset.maxMb} MB. Redúcela antes de subirla.`);
    input.value = '';
  }
});
