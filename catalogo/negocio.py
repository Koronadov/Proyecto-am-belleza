"""Datos de contacto de la tienda (sección «Contacto» de la portada).

Para cambiar el teléfono, el correo, la dirección o el resumen, edita solo este archivo.
"""

from urllib.parse import quote

NOMBRE = "AM Belleza"
TELEFONO = "+56 9 9292 2466"
CORREO = "paola.rubilar@centrossercotec.cl"
DIRECCION = "Apoquindo 7486, Local 6, Las Condes"
DIRECCION_MAPA = "Apoquindo 7486, Las Condes, Santiago, Chile"  # la que busca Google Maps
MENSAJE_WHATSAPP = "Hola, vengo de la tienda web de AM Belleza y tengo una consulta."
RESUMEN = (
    "Somos una tienda de productos de belleza y peluquería profesional en Las Condes. "
    "Seleccionamos marcas de calidad en shampoo, tratamientos, coloración, herramientas "
    "y maquillaje para que tengas resultados de salón, seas profesional o lo uses en casa. "
    "Te asesoramos para elegir lo que necesitas y puedes comprar en línea o visitarnos."
)


def datos_contacto():
    digitos = "".join(c for c in TELEFONO if c.isdigit())
    mapa = quote(DIRECCION_MAPA)
    return {
        "nombre": NOMBRE,
        "telefono": TELEFONO,
        "telefono_url": f"tel:+{digitos}",
        "whatsapp_url": f"https://wa.me/{digitos}?text={quote(MENSAJE_WHATSAPP)}",
        "correo": CORREO,
        "direccion": DIRECCION,
        "mapa_url": f"https://www.google.com/maps/search/?api=1&query={mapa}",
        "mapa_embed": f"https://www.google.com/maps?q={mapa}&output=embed",
        "resumen": RESUMEN,
    }
