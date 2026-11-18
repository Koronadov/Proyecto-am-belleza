"""Validaciones compartidas del catálogo (imágenes y códigos de barras)."""

from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, RegexValidator

# Formatos y tamaño aceptados para las fotos de productos.
EXTENSIONES_IMAGEN = ["jpg", "jpeg", "png", "webp"]
TAMANO_MAXIMO_IMAGEN_MB = 5

validar_extension_imagen = FileExtensionValidator(
    allowed_extensions=EXTENSIONES_IMAGEN,
    message="Formato no permitido. Usa JPG, PNG o WEBP.",
)


def validar_tamano_imagen(archivo):
    if archivo and archivo.size > TAMANO_MAXIMO_IMAGEN_MB * 1024 * 1024:
        raise ValidationError(
            f"La imagen pesa más de {TAMANO_MAXIMO_IMAGEN_MB} MB. Redúcela antes de subirla."
        )


VALIDADORES_IMAGEN = [validar_extension_imagen, validar_tamano_imagen]

# EAN-8, EAN-13, UPC-A, Code 128 alfanumérico, etc.: letras, números y guiones.
PATRON_CODIGO_BARRAS = r"^[0-9A-Za-z-]{4,50}$"
validar_codigo_barras = RegexValidator(
    regex=PATRON_CODIGO_BARRAS,
    message="El código de barras solo admite números, letras y guiones (4 a 50 caracteres).",
)


def normalizar_codigo_barras(codigo):
    """Quita espacios y pasa a mayúsculas; vacío se guarda como NULL (sin código)."""
    if codigo is None:
        return None
    codigo = "".join(str(codigo).split()).upper()
    return codigo or None
