"""Cabecera Content-Security-Policy (Django 5.2 no la trae incorporada).

La política está ajustada a las plantillas actuales:
- script-src 'self': todo el JavaScript está en /static/js (sin <script> en línea ni
  atributos on*=; lo comprueban los tests de config/tests.py).
- style-src incluye 'unsafe-inline' porque el panel de Django y las miniaturas usan
  atributos style="…"; el riesgo es bajo porque los scripts siguen restringidos.
- Google Fonts (CSS y fuentes), el mapa de Google en un iframe y el envío del
  formulario de pago a Transbank (*.transbank.cl) son los únicos orígenes externos.
"""

from django.conf import settings

POLITICA = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com",
        "img-src 'self' data:",
        "connect-src 'self'",
        "frame-src https://www.google.com https://maps.google.com",
        "form-action 'self' https://*.transbank.cl",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "object-src 'none'",
    ]
)


class ContentSecurityPolicyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        modo = getattr(settings, "CSP_MODO", "enforce")
        if modo == "off":
            return response
        cabecera = "Content-Security-Policy-Report-Only" if modo == "report-only" else "Content-Security-Policy"
        response.headers.setdefault(cabecera, POLITICA)
        return response
