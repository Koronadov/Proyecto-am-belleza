"""Carga un catálogo de ejemplo en la base de datos: categorías, productos con
descripción, precio, stock, código de barras EAN-13 y fotografía.

Uso:  python manage.py cargar_catalogo_ejemplo
      python manage.py cargar_catalogo_ejemplo --stock 10   # fuerza el stock de los nuevos

Es idempotente y COMPLEMENTA lo existente:
- Categorías y productos se buscan por nombre; nunca se duplican.
- En un producto que ya existe solo se completan los campos vacíos (descripción,
  código de barras, foto). No se pisan precio, stock ni cambios hechos en /admin/.
Las fotos están en catalogo/fixtures/fotos_ejemplo/ (créditos en CREDITOS.md).
"""

from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand
from django.db import transaction

from catalogo.models import Categoria, Producto

S = Categoria.Seccion
FOTOS = Path(__file__).resolve().parents[2] / "fixtures" / "fotos_ejemplo"

# nombre: (sección, nombres alternativos que ya podrían existir en la BD)
CATEGORIAS = {
    "Shampoo": (S.CAPILAR, []),
    "Acondicionadores": (S.CAPILAR, []),
    "Tinturas": (S.CAPILAR, []),
    "Tratamientos": (S.CAPILAR, []),
    "Styling": (S.CAPILAR, []),
    "Cepillos": (S.CAPILAR, ["Cepillo"]),
    "Sombras": (S.ROSTRO, []),
    "Base": (S.ROSTRO, []),
    "Labiales": (S.ROSTRO, []),
    "Pestañas": (S.ROSTRO, []),
    "Skincare facial": (S.ROSTRO, []),
    "Brochas": (S.ROSTRO, []),
    "Uñas": (S.CUERPO, []),
    "Cremas corporales": (S.CUERPO, []),
    "Exfoliantes": (S.CUERPO, []),
    "Baño y ducha": (S.CUERPO, []),
    "Perfumes": (S.CUERPO, []),
}

# (foto, categoría, nombre, precio venta, stock, destacado, descripción)
PRODUCTOS = [
    ("shampoo-hidratante", "Shampoo", "Shampoo hidratante 400 ml", 6990, 24, True,
     "Limpia suavemente y aporta hidratación a cabellos secos. Con aloe vera y pantenol."),
    ("shampoo-matizador", "Shampoo", "Shampoo matizador violeta", 7990, 15, False,
     "Neutraliza tonos amarillos en cabellos rubios, platinados o con canas. Uso 2 veces por semana."),
    ("shampoo-solido", "Shampoo", "Shampoo sólido de romero 80 g", 5490, 30, False,
     "Barra sin envase plástico, equivale a dos botellas de 250 ml. Ideal para cuero cabelludo graso."),
    ("acondicionador-reparador", "Acondicionadores", "Acondicionador reparador", 7490, 18, False,
     "Repara puntas dañadas por planchado y tinturas. Desenreda y deja el pelo suave."),
    ("acondicionador-sin-sulfatos", "Acondicionadores", "Acondicionador sin sulfatos", 8290, 12, False,
     "Fórmula libre de sulfatos, siliconas y parabenos. Apto para método curly."),
    ("tintura-castano", "Tinturas", "Tintura castaño 4.0", 5990, 20, False,
     "Coloración permanente en crema, cubre 100 % de canas. Incluye oxidante y guantes."),
    ("tintura-rubio", "Tinturas", "Tintura rubio ceniza 8.1", 5990, 0, False,
     "Rubio claro de reflejo frío, sin tonos anaranjados. Coloración permanente en crema."),
    ("mascarilla-nutritiva", "Tratamientos", "Mascarilla nutritiva", 11990, 10, True,
     "Tratamiento intensivo con manteca de karité y keratina. Dejar actuar 5 minutos."),
    ("aceite-argan", "Tratamientos", "Aceite de argán 50 ml", 13990, 8, False,
     "Aceite puro prensado en frío. Controla el frizz y aporta brillo sin engrasar."),
    ("spray-fijador", "Styling", "Spray fijador flexible", 6490, 16, False,
     "Fijación media que se deja peinar. No deja residuos ni endurece el cabello."),
    ("cera-moldeadora", "Styling", "Cera moldeadora mate", 5990, 14, False,
     "Textura y definición con acabado natural sin brillo. Se retira fácil con agua."),
    ("protector-termico", "Styling", "Protector térmico en spray", 8490, 11, False,
     "Protege hasta 230 °C del secador, plancha y rizador. Aplicar sobre el pelo húmedo."),
    ("cepillo-desenredante", "Cepillos", "Cepillo desenredante", 8990, 9, True,
     "Cerdas flexibles que desenredan sin tirones, en seco o mojado. Apto para niñas y niños."),
    ("cepillo-termico", "Cepillos", "Cepillo térmico redondo", 10990, 7, False,
     "Cilindro cerámico de 45 mm que retiene el calor del secador para un brushing con volumen."),
    ("peine-madera", "Cepillos", "Peine de madera", 4990, 22, False,
     "Peine de madera de sándalo, antiestático. Reduce el frizz y no quiebra el pelo."),
    ("paleta-sombras", "Sombras", "Paleta de sombras nude", 14990, 9, True,
     "18 tonos neutros mate y satinados, de alta pigmentación. Para looks de día y noche."),
    ("sombra-liquida", "Sombras", "Sombra líquida brillo", 6990, 13, False,
     "Sombra líquida con glitter que se seca en segundos y no se traspasa."),
    ("base-fluida", "Base", "Base fluida cobertura media", 12990, 10, False,
     "Acabado natural de larga duración, no comedogénica. Disponible en 12 tonos."),
    ("corrector", "Base", "Corrector alta cobertura", 7990, 17, False,
     "Cubre ojeras, manchas y rojeces. Textura cremosa que no marca líneas de expresión."),
    ("polvo-compacto", "Base", "Polvo compacto iluminador", 9990, 12, False,
     "Polvo prensado con brillo dorado suave para pómulos, nariz y arco de cupido."),
    ("labial-mate", "Labiales", "Labial mate rosado", 5990, 25, False,
     "Color intenso de acabado mate aterciopelado, no reseca los labios."),
    ("balsamo-labial", "Labiales", "Bálsamo labial de lavanda", 2990, 40, False,
     "Bálsamo artesanal con cera de abejas y aceite de lavanda. Repara labios agrietados."),
    ("mascara-pestanas", "Pestañas", "Máscara de pestañas volumen", 8990, 19, False,
     "Alarga y da volumen sin grumos. Fórmula resistente al agua."),
    ("serum-vitamina-c", "Skincare facial", "Sérum vitamina C", 15990, 8, True,
     "Sérum con 15 % de vitamina C pura. Unifica el tono y aporta luminosidad. Uso nocturno."),
    ("crema-facial", "Skincare facial", "Crema hidratante facial", 12490, 14, False,
     "Hidratación de 24 horas con ácido hialurónico. Textura ligera para todo tipo de piel."),
    ("protector-solar", "Skincare facial", "Protector solar FPS 30 200 ml", 10990, 18, False,
     "Protección UVA/UVB para rostro y cuerpo, resistente al agua por 80 minutos."),
    ("agua-micelar", "Skincare facial", "Set de limpieza facial natural", 16990, 6, False,
     "Incluye agua micelar, tónico y aceite desmaquillante con ingredientes naturales."),
    ("set-brochas", "Brochas", "Set de brochas de maquillaje x12", 16990, 7, False,
     "12 brochas de pelo sintético suave para base, polvo, rubor, sombras y delineado."),
    ("brocha-polvos", "Brochas", "Brocha para polvos", 4990, 15, False,
     "Brocha grande y esponjosa para polvos sueltos o compactos y rubor."),
    ("esmalte-rojo", "Uñas", "Esmalte gel rojo cereza", 3990, 28, False,
     "Efecto gel sin lámpara, brillo intenso y hasta 7 días de duración."),
    ("kit-manicure", "Uñas", "Kit manicure básico", 9990, 10, False,
     "Alicate, tijera, empujador de cutículas y lima en acero inoxidable."),
    ("quitaesmalte", "Uñas", "Quitaesmalte sin acetona", 2490, 35, False,
     "Remueve el esmalte sin resecar uñas ni cutículas. Con vitamina E."),
    ("crema-karite", "Cremas corporales", "Crema corporal de karité", 9490, 13, True,
     "Manteca batida de karité que nutre la piel muy seca. Se absorbe rápido."),
    ("crema-manos", "Cremas corporales", "Crema de manos grosella", 3990, 26, False,
     "Crema de manos de rápida absorción con aroma a grosella negra y vainilla."),
    ("exfoliante-cafe", "Exfoliantes", "Exfoliante de café", 7990, 12, False,
     "Café molido y aceite de coco. Activa la circulación y suaviza la piel."),
    ("exfoliante-azucar", "Exfoliantes", "Exfoliante de azúcar limón y lavanda", 8490, 9, False,
     "Duo de exfoliantes de azúcar en frasco de vidrio: limón energizante y lavanda relajante."),
    ("jabon-lavanda", "Baño y ducha", "Jabón artesanal de lavanda", 2990, 32, False,
     "Jabón saponificado en frío con aceite de oliva y flores de lavanda. 100 g."),
    ("gel-ducha", "Baño y ducha", "Gel de ducha pepino y melón", 4990, 20, False,
     "Gel de ducha refrescante que no reseca la piel. Botella de 295 ml."),
    ("body-splash", "Perfumes", "Body splash vainilla", 11990, 15, False,
     "Bruma corporal con notas de vainilla y coco. Aroma suave para el día a día."),
    ("perfume-floral", "Perfumes", "Perfume floral 50 ml", 34990, 4, False,
     "Eau de parfum con notas de jazmín, rosa y almizcle blanco. Frasco de vidrio soplado."),
]


def ean13(numero):
    """Código EAN-13 válido: prefijo 780 (Chile) + correlativo + dígito verificador."""
    base = f"780123{numero:06d}"
    suma = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(base))
    return base + str((10 - suma % 10) % 10)


class Command(BaseCommand):
    help = "Carga un catálogo de ejemplo con fotos y códigos de barras (idempotente)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--stock", type=int, default=None,
            help="Stock para los productos NUEVOS (por defecto, el de cada producto).",
        )

    def categoria(self, nombre):
        seccion, alias = CATEGORIAS[nombre]
        for candidato in [nombre, *alias]:
            existente = Categoria.objects.filter(nombre__iexact=candidato).first()
            if existente:
                return existente
        return Categoria.objects.create(nombre=nombre, seccion=seccion)

    @transaction.atomic
    def handle(self, *args, **options):
        stock_forzado = options["stock"]
        categorias = {n: self.categoria(n) for n in CATEGORIAS}
        creados = completados = 0

        for n, (foto, cat, nombre, precio, stock, destacado, descripcion) in enumerate(PRODUCTOS, 1):
            producto, nuevo = Producto.objects.get_or_create(
                nombre=nombre,
                defaults={
                    "categoria": categorias[cat],
                    "descripcion": descripcion,
                    "precio_costo": round(precio * 0.55),
                    "precio_venta": precio,
                    "stock": stock if stock_forzado is None else max(stock_forzado, 0),
                    "destacado": destacado,
                },
            )
            cambios = []
            if not producto.descripcion:
                producto.descripcion = descripcion
                cambios.append("descripcion")
            codigo = ean13(n)
            if not producto.codigo_barras and not Producto.objects.filter(codigo_barras=codigo).exists():
                producto.codigo_barras = codigo
                cambios.append("codigo_barras")
            if cambios:
                producto.save(update_fields=cambios)
            if not producto.imagen and (FOTOS / f"{foto}.jpg").exists():
                with open(FOTOS / f"{foto}.jpg", "rb") as archivo:
                    producto.imagen.save(f"{foto}.jpg", File(archivo), save=True)
                cambios.append("imagen")

            creados += nuevo
            completados += bool(cambios) and not nuevo

        self.stdout.write(self.style.SUCCESS(
            f"{len(categorias)} categorías · {creados} productos nuevos · "
            f"{completados} existentes completados · {Producto.objects.count()} productos en total."
        ))
