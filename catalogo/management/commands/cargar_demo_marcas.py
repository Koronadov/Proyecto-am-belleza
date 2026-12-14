"""Carga un catálogo DEMO con productos reales de marca (nombre, código de barras
EAN real y foto del envase).

⚠ SOLO PARA DESARROLLO / PRESENTACIONES. Las fotos son de productos comerciales con
copyright (envases y marcas de terceros). ELIMINARLAS ANTES DE ENTREGAR:
    - borrar catalogo/fixtures/fotos_marcas/ y este comando
    - vaciar la BD (python manage.py flush) y la carpeta media/productos/

Uso:  python manage.py cargar_demo_marcas
      python manage.py cargar_demo_marcas --reemplazar   # borra antes catálogo, pedidos y carritos

Las fotos se descargan de Open Beauty Facts (por código de barras) la primera vez y
quedan en catalogo/fixtures/fotos_marcas/. Los productos sin foto de marca usan las
fotos genéricas de catalogo/fixtures/fotos_ejemplo/.
"""

import io
import json
import urllib.request
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction

from catalogo.models import Categoria, HistorialInventario, Producto
from pedidos.models import Carrito, Pedido

S = Categoria.Seccion
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
FOTOS_MARCAS = FIXTURES / "fotos_marcas"
FOTOS_GENERICAS = FIXTURES / "fotos_ejemplo"
API = "https://world.openbeautyfacts.org/api/v2/product/{}?fields=image_front_url,image_url"

CATEGORIAS = {
    "Shampoo": S.CAPILAR,
    "Acondicionadores": S.CAPILAR,
    "Tinturas": S.CAPILAR,
    "Tratamientos": S.CAPILAR,
    "Styling": S.CAPILAR,
    "Cepillos": S.CAPILAR,
    "Sombras": S.ROSTRO,
    "Base": S.ROSTRO,
    "Labiales": S.ROSTRO,
    "Pestañas": S.ROSTRO,
    "Skincare facial": S.ROSTRO,
    "Brochas": S.ROSTRO,
    "Uñas": S.CUERPO,
    "Cremas corporales": S.CUERPO,
    "Exfoliantes": S.CUERPO,
    "Baño y ducha": S.CUERPO,
    "Perfumes": S.CUERPO,
}

# (código de barras o "generica:<foto>", categoría, nombre, precio, stock, destacado, descripción)
PRODUCTOS = [
    # --- Capilar ---------------------------------------------------------------
    ("8001090662231", "Shampoo", "Herbal Essences Shampoo Coconut Milk 400 ml", 5990, 24, True,
     "Shampoo hidratante con leche de coco para cabello seco. Aroma frutal y fórmula con antioxidantes."),
    ("0022796976017", "Shampoo", "OGX Shampoo Brazilian Keratin Therapy 385 ml", 9990, 15, False,
     "Con aceite de coco, manteca de cacao y proteínas de queratina para un cabello liso y suave."),
    ("8001841054988", "Shampoo", "Head & Shoulders Shampoo Charcoal Detox", 6490, 20, False,
     "Shampoo anticaspa con carbón activado que limpia en profundidad el cuero cabelludo graso."),
    ("3337871330262", "Shampoo", "Vichy Dercos Shampoo Anticaspa 200 ml", 17990, 10, False,
     "Tratamiento dermatológico con selenio que elimina la caspa visible desde la primera aplicación."),
    ("0022796916129", "Acondicionadores", "OGX Acondicionador Argan Oil of Morocco 385 ml", 9990, 14, False,
     "Acondicionador renovador con aceite de argán que suaviza y aporta brillo al cabello."),
    ("6281006534988", "Acondicionadores", "TRESemmé Acondicionador Smooth & Shine 400 ml", 5490, 22, False,
     "Acondicionador alisador que controla el frizz y deja el cabello brillante y manejable."),
    ("0850018802659", "Acondicionadores", "Olaplex No.5 Bond Maintenance Conditioner 250 ml", 32990, 6, True,
     "Acondicionador reparador de enlaces que fortalece el cabello dañado por químicos y calor."),
    ("0856017000126", "Acondicionadores", "Cantu Leave-In Shea Butter Conditioning Cream 453 g", 11990, 9, False,
     "Crema sin enjuague con manteca de karité para rizos y cabello seco. Define y nutre."),
    ("3600520977775", "Tinturas", "L'Oréal Casting Crème Gloss 515 Chocolate Helado", 8990, 12, False,
     "Coloración sin amoníaco con brillo intenso. Cubre hasta 50 % de canas."),
    ("3600541524415", "Tinturas", "Garnier Olia 6.66 Rojo Carmín", 7990, 10, False,
     "Coloración permanente con 60 % de aceites florales, sin amoníaco."),
    ("0309978695325", "Tinturas", "Revlon Colorsilk 32 Caoba Oscuro", 6990, 0, False,
     "Tintura permanente con tecnología 3D color y queratina. Cubre 100 % de canas."),
    ("3178040678811", "Tinturas", "Schwarzkopf Perfect Mousse 700 Rubio Oscuro", 8490, 8, False,
     "Coloración permanente en espuma, fácil de aplicar y sin goteo."),
    ("3600542129251", "Tratamientos", "Garnier Fructis Hair Food Banana 390 ml", 7990, 18, True,
     "Mascarilla 3 en 1 nutritiva para cabello seco, 98 % de ingredientes de origen natural."),
    ("0022796170156", "Tratamientos", "Maui Moisture Mascarilla Shea Butter 340 g", 12990, 7, False,
     "Mascarilla reparadora con manteca de karité, aceite de coco y aloe vera. Sin sulfatos."),
    ("8006540662335", "Tratamientos", "Aussie Mascarilla Deep Moisture", 6990, 16, False,
     "Mascarilla de hidratación profunda con semillas de jojoba australiana."),
    ("3600522263685", "Tratamientos", "L'Oréal Elvive Óleo Extraordinario 100 ml", 9490, 13, False,
     "Aceite capilar con 6 flores que nutre, controla el frizz y protege del calor."),
    ("3600523381203", "Styling", "L'Oréal Elnett Satin Laca Fijadora 400 ml", 9990, 11, False,
     "Laca de fijación fuerte y brillo satinado que se elimina con un cepillado."),
    ("9000101290875", "Styling", "got2b Glued Blasting Freeze Spray", 7490, 14, False,
     "Spray de fijación extrema que resiste viento y humedad todo el día."),
    ("5012583201885", "Styling", "got2b Guardian Angel Protector Térmico 200 ml", 7990, 12, False,
     "Protege el cabello del secador y la plancha hasta 220 °C sin apelmazar."),
    ("8005610587530", "Styling", "Wella EIMI Thermal Image Spray Termoprotector", 15990, 6, False,
     "Spray profesional termoprotector con fijación ligera, para alisado y rizado."),
    ("generica:cepillo-desenredante", "Cepillos", "Cepillo desenredante", 8990, 9, False,
     "Cerdas flexibles que desenredan sin tirones, en seco o mojado."),
    ("generica:cepillo-termico", "Cepillos", "Cepillo térmico redondo 45 mm", 10990, 7, False,
     "Cilindro cerámico que retiene el calor del secador para un brushing con volumen."),
    ("generica:peine-madera", "Cepillos", "Peine de madera antiestático", 4990, 22, False,
     "Peine de madera de sándalo. Reduce el frizz y no quiebra el pelo."),
    # --- Rostro ----------------------------------------------------------------
    ("4059729245854", "Sombras", "Essence Paleta The Nude Edition 10 Pretty in Nude", 6990, 15, True,
     "Paleta de 12 sombras nude mate y brillantes, de alta pigmentación."),
    ("3600531512088", "Sombras", "Maybelline Paleta Countdown", 13990, 8, False,
     "Paleta de 12 sombras en tonos neutros y cálidos para looks de día y noche."),
    ("5057566163798", "Sombras", "Makeup Revolution Paleta Chilled", 9990, 10, False,
     "Paleta de sombras en tonos fríos con acabados mate, satinado y metálico."),
    ("0689304188890", "Sombras", "Anastasia Beverly Hills Paleta Nouveau", 49990, 3, False,
     "14 sombras en tonos rojizos y dorados con textura mantequillosa y difuminable."),
    ("3600531324483", "Base", "Maybelline Fit Me Matte + Poreless 105 Natural Ivory", 10990, 20, True,
     "Base líquida de acabado mate que minimiza poros. Ideal para piel mixta a grasa."),
    ("4250947598283", "Base", "Catrice HD Liquid Coverage 010 Light Beige", 9990, 12, False,
     "Base de alta cobertura y larga duración con acabado natural."),
    ("3600523614431", "Base", "L'Oréal Infaillible 32H Fresh Wear 145 Beige Rose", 14990, 9, False,
     "Base de larga duración con FPS 25, transferencia cero y textura ligera."),
    ("0800897157210", "Base", "NYX Can't Stop Won't Stop Base Full Coverage", 15990, 7, False,
     "Base de cobertura total y acabado mate que dura 24 horas."),
    ("3600531469498", "Labiales", "Maybelline SuperStay Matte Ink 65 Seductress", 9990, 25, True,
     "Labial líquido mate de hasta 16 horas de duración, no se transfiere."),
    ("0773602040605", "Labiales", "MAC Retro Matte Lipstick Ruby Woo", 24990, 5, False,
     "El rojo clásico de MAC con acabado ultra mate y alta pigmentación."),
    ("3054080055846", "Labiales", "L'Oréal Color Riche 303 Rose Tendre", 10990, 14, False,
     "Labial cremoso con aceites nutritivos, color intenso y acabado satinado."),
    ("0792850110991", "Labiales", "Burt's Bees Bálsamo Labial Beeswax", 5990, 30, False,
     "Bálsamo con cera de abejas, vitamina E y menta. 100 % de origen natural."),
    ("4250947516027", "Pestañas", "Essence Máscara Lash Princess False Lash Effect", 5490, 30, True,
     "Máscara de volumen y largo efecto pestañas postizas, con cepillo cónico."),
    ("30166967", "Pestañas", "Maybelline Máscara Lash Sensational Sky High", 12990, 12, False,
     "Largo y volumen ilimitado con fibras de bambú. Cepillo flexible."),
    ("3600523503285", "Pestañas", "L'Oréal Máscara Lash Paradise Black", 11990, 10, False,
     "Volumen intenso y pestañas suaves gracias a su fórmula con aceites."),
    ("3337875583626", "Skincare facial", "La Roche-Posay Hyalu B5 Sérum 30 ml", 39990, 6, True,
     "Sérum antiarrugas con ácido hialurónico y vitamina B5. Repara y rellena."),
    ("8809657114960", "Skincare facial", "Beauty of Joseon Glow Serum Propolis + Niacinamide", 18990, 9, False,
     "Sérum coreano con propóleo y niacinamida que calma, hidrata y aporta luminosidad."),
    ("3401345935571", "Skincare facial", "Bioderma Sensibio H2O Agua Micelar", 14990, 15, False,
     "Agua micelar desmaquillante para piel sensible. Limpia sin enjuagar."),
    ("3337875917407", "Skincare facial", "La Roche-Posay Anthelios UVMune 400 FPS 50+", 22990, 11, False,
     "Fluido protector solar facial de muy alta protección, textura invisible."),
    ("3337875829007", "Skincare facial", "CeraVe Sérum Retinol Antimarcas 30 ml", 19990, 8, False,
     "Sérum con retinol encapsulado y ceramidas que reduce marcas post acné."),
    ("0079625018998", "Brochas", "Real Techniques Brocha Custom Complexion", 9990, 10, False,
     "Brocha de doble función para base y corrector, con cerdas sintéticas suaves."),
    ("0079625100112", "Brochas", "EcoTools Duo de Brochas para Ojos", 7990, 12, False,
     "Set de 2 brochas para sombras, de bambú y cerdas sintéticas veganas."),
    ("generica:set-brochas", "Brochas", "Set de brochas de maquillaje x12", 16990, 7, False,
     "12 brochas de pelo sintético para base, polvo, rubor, sombras y delineado."),
    # --- Cuerpo ----------------------------------------------------------------
    ("0095008000978", "Uñas", "Essie Esmalte Licorice 720", 8990, 18, False,
     "Esmalte negro intenso de acabado brillante y larga duración."),
    ("0095008006246", "Uñas", "Essie Esmalte Butler Please 772", 8990, 16, False,
     "Esmalte azul eléctrico, fórmula de secado rápido."),
    ("4059729195715", "Uñas", "Essence Gel Nail Polish 46 Black Is Back", 2990, 35, False,
     "Esmalte efecto gel sin lámpara con brillo intenso."),
    ("0309971370281", "Uñas", "Cutex Quitaesmalte Ultra Powerful 200 ml", 4490, 25, False,
     "Remueve esmaltes glitter y oscuros en segundos."),
    ("generica:kit-manicure", "Uñas", "Kit manicure básico", 9990, 10, False,
     "Alicate, tijera, empujador de cutículas y lima en acero inoxidable."),
    ("4005900669988", "Cremas corporales", "NIVEA Body Lotion Repair & Care 400 ml", 7990, 20, False,
     "Crema corporal para piel muy seca, alivia la tirantez durante 72 horas."),
    ("3574661098937", "Cremas corporales", "Neutrogena Fórmula Noruega Deep Moisture 400 ml", 8990, 15, True,
     "Loción corporal de absorción rápida con glicerina para piel seca."),
    ("0010181032806", "Cremas corporales", "Palmer's Coconut Hydrate Body Lotion 250 ml", 9990, 10, False,
     "Loción con aceite de coco y agua de coco que hidrata por 48 horas."),
    ("8710908778230", "Cremas corporales", "Dove Restoring Ritual Body Lotion 400 ml", 6990, 14, False,
     "Loción corporal con aceite de coco y leche de almendras."),
    ("5012254050125", "Exfoliantes", "St. Ives Exfoliante de Damasco 150 ml", 6990, 18, False,
     "Exfoliante facial con cáscara de nuez y extracto de damasco, 100 % natural."),
    ("0075371003332", "Exfoliantes", "Tree Hut Exfoliante Corporal Coco Colada", 14990, 8, False,
     "Exfoliante de azúcar con manteca de karité orgánica y aroma a piña colada."),
    ("4744183012608", "Exfoliantes", "Organic Shop Exfoliante Café Brasileño 250 ml", 6490, 12, False,
     "Exfoliante corporal de café que tonifica y suaviza la piel."),
    ("8712561628846", "Baño y ducha", "Dove Gel de Ducha Aceite y Crema 400 ml", 5490, 22, False,
     "Gel de ducha nutritivo con aceites que cuida la piel seca."),
    ("4005900531254", "Baño y ducha", "NIVEA Men Deep Clean Gel de Ducha 250 ml", 3990, 25, False,
     "Gel de ducha 3 en 1 para cuerpo, rostro y cabello con carbón activado."),
    ("3282770111552", "Baño y ducha", "Avène Gel de Ducha Suave 500 ml", 13990, 7, False,
     "Gel de ducha sin jabón con agua termal de Avène, para piel sensible."),
    ("5000101845208", "Baño y ducha", "Original Source Gel Menta y Árbol de Té 250 ml", 3990, 20, False,
     "Gel de ducha vegano con aceite natural de menta y árbol de té."),
    ("3145891165203", "Perfumes", "Chanel Coco Mademoiselle EDP 100 ml", 159990, 3, True,
     "Fragancia oriental fresca con notas de naranja, rosa, jazmín y pachulí."),
    ("6291108737194", "Perfumes", "Lattafa Khamrah EDP 100 ml", 39990, 8, False,
     "Fragancia árabe especiada con canela, dátiles, praliné y vainilla."),
    ("3614272648418", "Perfumes", "Yves Saint Laurent Libre EDP 50 ml", 109990, 4, False,
     "Lavanda francesa y flor de azahar marroquí sobre fondo de vainilla."),
    ("3349668515653", "Perfumes", "Paco Rabanne Invictus EDT 50 ml", 74990, 5, False,
     "Fragancia masculina fresca y amaderada con pomelo, laurel y ámbar gris."),
    ("0667556605051", "Perfumes", "Victoria's Secret Body Mist Romantic 250 ml", 19990, 12, False,
     "Bruma corporal con pétalos de rosa y almizcle suave."),
]

TAMANO_MAXIMO_PX = 900


def descargar_foto(codigo):
    """Busca la foto frontal en Open Beauty Facts, la reduce y la guarda en fotos_marcas/."""
    from PIL import Image

    destino = FOTOS_MARCAS / f"{codigo}.jpg"
    if destino.exists():
        return destino
    peticion = urllib.request.Request(API.format(codigo), headers={"User-Agent": "catalogo-demo/1.0"})
    with urllib.request.urlopen(peticion, timeout=30) as r:  # nosec B310 - URL https fija (API)
        producto = json.load(r).get("product") or {}
    url = producto.get("image_front_url") or producto.get("image_url")
    if not url:
        return None
    url = url.replace(".400.jpg", ".full.jpg")  # mejor resolución
    if not url.startswith("https://"):  # nada de file:// ni otros esquemas
        return None
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "catalogo-demo/1.0"}), timeout=60) as r:  # nosec B310
        imagen = Image.open(io.BytesIO(r.read()), formats=["JPEG", "PNG", "WEBP"]).convert("RGB")
    imagen.thumbnail((TAMANO_MAXIMO_PX, TAMANO_MAXIMO_PX))
    FOTOS_MARCAS.mkdir(parents=True, exist_ok=True)
    imagen.save(destino, "JPEG", quality=85)
    return destino


class Command(BaseCommand):
    help = "Carga un catálogo demo con productos reales de marca (fotos con copyright, solo desarrollo)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reemplazar", action="store_true",
            help="Borra antes productos, categorías, pedidos, carritos e historial de inventario.",
        )

    def handle(self, *args, **options):
        if options["reemplazar"]:
            with transaction.atomic():
                Pedido.objects.all().delete()
                Carrito.objects.all().delete()
                HistorialInventario.objects.all().delete()
                for producto in Producto.objects.all():  # uno a uno: las señales borran las fotos
                    for foto in producto.fotos.all():
                        foto.delete()
                    producto.delete()
                Categoria.objects.all().delete()

        categorias = {
            nombre: Categoria.objects.get_or_create(nombre=nombre, defaults={"seccion": seccion})[0]
            for nombre, seccion in CATEGORIAS.items()
        }
        creados = sin_foto = 0
        for clave, cat, nombre, precio, stock, destacado, descripcion in PRODUCTOS:
            generica = clave.startswith("generica:")
            codigo = None if generica else clave
            if Producto.objects.filter(nombre=nombre).exists():
                continue
            producto = Producto.objects.create(
                categoria=categorias[cat], nombre=nombre, descripcion=descripcion,
                precio_costo=round(precio * 0.55), precio_venta=precio, stock=stock,
                destacado=destacado, codigo_barras=codigo,
            )
            creados += 1
            try:
                foto = (FOTOS_GENERICAS / f"{clave.split(':', 1)[1]}.jpg") if generica else descargar_foto(codigo)
            except Exception as error:  # sin internet, producto no encontrado, etc.
                self.stderr.write(f"  sin foto: {nombre} ({error})")
                foto = None
            if foto and foto.exists():
                nombre_archivo = foto.name if generica else f"{codigo}.jpg"
                producto.imagen.save(nombre_archivo, ContentFile(foto.read_bytes()), save=True)
            else:
                sin_foto += 1
            self.stdout.write(f"  ✓ {nombre}")

        self.stdout.write(self.style.SUCCESS(
            f"{len(categorias)} categorías · {creados} productos nuevos · {sin_foto} sin foto · "
            f"{Producto.objects.count()} productos en total."
        ))
