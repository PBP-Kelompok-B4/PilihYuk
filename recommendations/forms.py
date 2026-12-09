from django import forms

from product_catalog.models import Product

from .models import Recommendation


def score_label(value, *, prefix, unknown_values=(None, "", "unknown", "not-applicable")):
    if value in unknown_values:
        return f"{prefix} belum tersedia"
    return f"{prefix} {str(value).upper().replace('-PLUS', '+')}"


class ProductChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, product):
        name = product.product_name or "Produk tanpa nama"
        nutrition = score_label(product.nutrition_grade, prefix="Nutri-Score")
        environmental = score_label(product.environmental_grade, prefix="Green-Score")
        nova = score_label(product.nova_group, prefix="NOVA")
        return f"{name} · {nutrition} · {environmental} · {nova}"


def replacement_candidates(source_product):
    if not source_product.category:
        return Product.objects.none()
    return Product.objects.filter(is_active=True, category=source_product.category).exclude(
        pk=source_product.pk,
    ).order_by("product_name", "pk")


class RecommendationForm(forms.ModelForm):
    replacement_product = ProductChoiceField(queryset=Product.objects.none())

    class Meta:
        model = Recommendation
        fields = ("replacement_product", "reason")
        widgets = {
            "reason": forms.Textarea(attrs={"rows": 5, "placeholder": "Jelaskan alasan penggantian ini."}),
        }

    def __init__(self, *args, source_product, **kwargs):
        super().__init__(*args, **kwargs)
        self.source_product = source_product
        self.fields["replacement_product"].queryset = replacement_candidates(source_product)
        self.fields["replacement_product"].label = "Produk pengganti"
        self.fields["reason"].label = "Alasan"
        self.fields["replacement_product"].widget.attrs["class"] = "mt-2 w-full rounded-lg border border-line p-3"
        self.fields["reason"].widget.attrs["class"] = "mt-2 w-full rounded-lg border border-line p-3"

    def clean(self):
        cleaned = super().clean()
        replacement = cleaned.get("replacement_product")
        if replacement and Recommendation.objects.filter(
            source_product=self.source_product,
            replacement_product=replacement,
        ).exists():
            self.add_error("replacement_product", "Rekomendasi penggantian ini sudah ada.")
        return cleaned

    def save(self, *, author, commit=True):
        recommendation = super().save(commit=False)
        recommendation.source_product = self.source_product
        recommendation.author = author
        if commit:
            recommendation.save()
        return recommendation


class RecommendationReasonForm(forms.ModelForm):
    class Meta:
        model = Recommendation
        fields = ("reason",)
        widgets = {
            "reason": forms.Textarea(attrs={
                "rows": 5,
                "placeholder": "Jelaskan alasan penggantian ini.",
                "class": "mt-2 w-full rounded-lg border border-line p-3",
            }),
        }
        labels = {"reason": "Alasan"}
