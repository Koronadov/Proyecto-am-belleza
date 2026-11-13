// ============================================================
//  AQUÍ EDITAS LOS DATOS DE TU TIENDA (no necesitas tocar lo demás)
// ============================================================

// Datos del negocio (la dirección se usa para el botón de Google Maps)
const NEGOCIO = {
  nombre: 'AM Belleza',
  direccion: '1234 Garden Boulevard, City, ZZ 98765',
};

// Categorías y sus subcategorías (cada subcategoría es una pestaña)
const CATEGORIAS = {
  capilar: { titulo: 'Capilar',          subs: ['Shampoo', 'Acondicionadores', 'Tinturas', 'Tratamientos', 'Styling', 'Cepillos'] },
  rostro:  { titulo: 'Belleza · Rostro', subs: ['Sombras', 'Base', 'Labiales', 'Skincare facial'] },
  cuerpo:  { titulo: 'Belleza · Cuerpo', subs: ['Uñas', 'Cremas corporales', 'Exfoliantes', 'Perfumes'] },
};

// Productos: copia una línea para agregar uno nuevo.
// destacado: true  -> aparece en el carrusel de inicio
const PRODUCTOS = [
  { categoria: 'capilar', sub: 'Shampoo',          nombre: 'Shampoo hidratante 400 ml',   precio: 6990,  color: '#b8e0d2', destacado: true },
  { categoria: 'capilar', sub: 'Shampoo',          nombre: 'Shampoo matizador violeta',   precio: 7990,  color: '#c9b8f0' },
  { categoria: 'capilar', sub: 'Acondicionadores', nombre: 'Acondicionador reparador',    precio: 7490,  color: '#f9c5a3' },
  { categoria: 'capilar', sub: 'Acondicionadores', nombre: 'Acondicionador sin sulfatos', precio: 8290,  color: '#d0f0a8' },
  { categoria: 'capilar', sub: 'Tinturas',         nombre: 'Tintura castaño 4.0',         precio: 5990,  color: '#7a4a2a' },
  { categoria: 'capilar', sub: 'Tinturas',         nombre: 'Tintura rubio ceniza 8.1',    precio: 5990,  color: '#d9c9a0' },
  { categoria: 'capilar', sub: 'Tratamientos',     nombre: 'Mascarilla nutritiva',        precio: 11990, color: '#f4b6c2', destacado: true },
  { categoria: 'capilar', sub: 'Styling',          nombre: 'Spray fijador flexible',      precio: 6490,  color: '#b9d4f8' },
  { categoria: 'capilar', sub: 'Cepillos',         nombre: 'Cepillo desenredante',        precio: 8990,  color: '#f4a6b8', destacado: true },
  { categoria: 'capilar', sub: 'Cepillos',         nombre: 'Cepillo térmico redondo',     precio: 10990, color: '#e8b86a' },
  { categoria: 'capilar', sub: 'Cepillos',         nombre: 'Peine de madera',             precio: 4990,  color: '#c9a27a' },

  { categoria: 'rostro', sub: 'Sombras',         nombre: 'Paleta de sombras nude',      precio: 14990, color: '#d8a48f', destacado: true },
  { categoria: 'rostro', sub: 'Sombras',         nombre: 'Sombra líquida brillo',       precio: 6990,  color: '#e0b84a' },
  { categoria: 'rostro', sub: 'Base',            nombre: 'Base fluida cobertura media', precio: 12990, color: '#e8c3a0' },
  { categoria: 'rostro', sub: 'Base',            nombre: 'Corrector alta cobertura',    precio: 7990,  color: '#f0d2b4' },
  { categoria: 'rostro', sub: 'Labiales',        nombre: 'Labial mate rosado',          precio: 5990,  color: '#e86a8f' },
  { categoria: 'rostro', sub: 'Skincare facial', nombre: 'Sérum vitamina C',            precio: 15990, color: '#f9c76a', destacado: true },
  { categoria: 'rostro', sub: 'Skincare facial', nombre: 'Crema hidratante facial',     precio: 12490, color: '#cfe8f5' },

  { categoria: 'cuerpo', sub: 'Uñas',              nombre: 'Esmalte gel rojo cereza',  precio: 3990,  color: '#c4223b' },
  { categoria: 'cuerpo', sub: 'Uñas',              nombre: 'Kit manicure básico',      precio: 9990,  color: '#f4b6c2' },
  { categoria: 'cuerpo', sub: 'Cremas corporales', nombre: 'Crema corporal de karité', precio: 9490,  color: '#f3e2c7', destacado: true },
  { categoria: 'cuerpo', sub: 'Exfoliantes',       nombre: 'Exfoliante de café',       precio: 7990,  color: '#8a5a3c' },
  { categoria: 'cuerpo', sub: 'Perfumes',          nombre: 'Body splash vainilla',     precio: 11990, color: '#f0d9a8' },
];
