from django import forms

from .models import Pedido


class CheckoutForm(forms.Form):
    nombre = forms.CharField(label="Nombre completo", max_length=150)
    email = forms.EmailField(label="Email")
    telefono = forms.CharField(label="Teléfono", max_length=20, required=False)
    metodo_envio = forms.ChoiceField(
        label="Entrega",
        choices=Pedido.MetodoEnvio.choices,
        initial=Pedido.MetodoEnvio.RETIRO,
        widget=forms.RadioSelect,
    )
    direccion = forms.CharField(label="Dirección de despacho", max_length=255, required=False)

    def clean(self):
        datos = super().clean()
        if datos.get("metodo_envio") == Pedido.MetodoEnvio.DESPACHO and not datos.get("direccion", "").strip():
            self.add_error("direccion", "Indica la dirección para el despacho.")
        if datos.get("metodo_envio") == Pedido.MetodoEnvio.RETIRO:
            datos["direccion"] = ""
        return datos
