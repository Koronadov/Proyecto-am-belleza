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


# ---------------------------------------------------------------------------
# Contenido real de las imágenes subidas (hallazgo M4)
# ---------------------------------------------------------------------------
# Pillow reconoce el formato por el CONTENIDO, no por la extensión: sin esto, un TIFF,
# GIF o EPS renombrado a .jpg se procesaría con su decodificador. Aquí solo se aceptan
# JPEG, PNG y WEBP, el contenido debe coincidir con la extensión, se limitan las
# dimensiones antes de decodificar y se decodifica completa para rechazar archivos
# corruptos o manipulados.
FORMATO_POR_EXTENSION = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP"}
FORMATOS_PILLOW = sorted(set(FORMATO_POR_EXTENSION.values()))
MAX_LADO_PX = 6000
MAX_PIXELES = 25_000_000  # 25 MP: de sobra para fotos de productos


def inspeccionar_imagen(archivo, nombre):
    """Valida el archivo subido y devuelve el formato detectado ("JPEG", "PNG", "WEBP")."""
    import warnings
    from pathlib import Path

    from PIL import Image, UnidentifiedImageError

    extension = Path(nombre or "").suffix.lower().lstrip(".")
    if extension not in FORMATO_POR_EXTENSION:
        raise ValidationError("Formato no permitido. Usa JPG, PNG o WEBP.")

    invalida = ValidationError(
        "El archivo no es una imagen JPG, PNG o WEBP válida (puede estar dañado)."
    )
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            archivo.seek(0)
            with Image.open(archivo, formats=FORMATOS_PILLOW) as imagen:
                formato = imagen.format
                ancho, alto = imagen.size
                # Antes de decodificar: no se procesan imágenes gigantes.
                if ancho > MAX_LADO_PX or alto > MAX_LADO_PX or ancho * alto > MAX_PIXELES:
                    raise ValidationError(
                        f"La imagen mide {ancho}×{alto} px. El máximo es {MAX_LADO_PX} px por lado."
                    )
                imagen.verify()
            # verify() deja el objeto inutilizable: se reabre y se decodifica completa.
            archivo.seek(0)
            with Image.open(archivo, formats=FORMATOS_PILLOW) as imagen:
                imagen.load()
    except ValidationError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise invalida
    except Exception:  # noqa: BLE001 - cualquier fallo del decodificador = archivo inválido
        raise invalida
    finally:
        archivo.seek(0)

    if formato != FORMATO_POR_EXTENSION[extension]:
        raise ValidationError(
            f"El archivo tiene extensión .{extension} pero su contenido es {formato}. "
            "Guárdalo con la extensión correcta y vuelve a subirlo."
        )
    return formato
