from django import template

register = template.Library()


@register.filter
def clp(valor):
    """1234.00 → $1.234 (pesos chilenos, sin decimales)."""
    try:
        return "$" + f"{int(round(valor)):,}".replace(",", ".")
    except (TypeError, ValueError):
        return valor
