"""Campos de formulario del catálogo."""

from django import forms
from django.core.exceptions import ValidationError
from PIL import Image

from .validators import inspeccionar_imagen


class ImagenSeguraField(forms.ImageField):
    """ImageField que valida el contenido con inspeccionar_imagen() (M4).

    Reemplaza a forms.ImageField.to_python, que abre el archivo con TODOS los
    decodificadores de Pillow antes de cualquier otro validador."""

    def to_python(self, data):
        archivo = forms.FileField.to_python(self, data)
        if archivo is None:
            return None
        try:
            formato = inspeccionar_imagen(archivo, archivo.name)
        except ValidationError as e:
            raise ValidationError(e.messages, code="invalid_image") from None
        archivo.content_type = Image.MIME.get(formato)
        return archivo
