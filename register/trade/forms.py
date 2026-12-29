from decimal import Decimal

from django import forms
from django.utils.translation import gettext_lazy as _

from ..models.documents import Review
from ..models.trade import BusinessTransaction, CatalogItem, ExpenseCategory, Partner, code_validator
from ..reporting.exports import approved_documents
from .services import eligible_purchase_documents, normalized_tax_identifier


class CatalogForm(forms.ModelForm):
    def clean_code(self):
        code = self.cleaned_data["code"].upper()
        existing = self._meta.model.objects.filter(company=self.instance.company, code__iexact=code)
        if existing.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(_("This catalog code is already in use."))
        return code


class PartnerForm(CatalogForm):
    class Meta:
        model = Partner
        fields = ["code", "name", "tax_identifier", "is_supplier", "is_customer", "is_active"]

    def clean_tax_identifier(self):
        identifier = normalized_tax_identifier(self.cleaned_data["tax_identifier"])
        if identifier and Partner.objects.filter(company=self.instance.company, tax_identifier__iexact=identifier).exclude(
            pk=self.instance.pk,
        ).exists():
            raise forms.ValidationError(_("This tax identifier is already linked to a partner."))
        return identifier

    def clean(self):
        values = super().clean()
        if not (values.get("is_supplier") or values.get("is_customer")):
            raise forms.ValidationError(_("Select at least one partner role."))
        return values


class ItemForm(CatalogForm):
    class Meta:
        model = CatalogItem
        fields = ["code", "name", "kind", "unit", "is_active"]


class ExpenseCategoryForm(CatalogForm):
    class Meta:
        model = ExpenseCategory
        fields = ["code", "name", "is_active"]


CATALOGS = {
    "partners": (PartnerForm, _("Business partners")),
    "items": (ItemForm, _("Items and services")),
    "expenses": (ExpenseCategoryForm, _("Expense categories")),
}


class PurchaseSourceField(forms.ModelChoiceField):
    def label_from_instance(self, review):
        source = review.document
        return f"{source.invoice_symbol} {source.invoice_number} · {source.seller_name} · {source.invoice_date}"


class TradeForm(forms.Form):
    reference = forms.CharField(label=_("Internal reference"), max_length=40, validators=[code_validator])
    partner = forms.ModelChoiceField(label=_("Business partner"), queryset=Partner.objects.none())
    product = forms.ModelChoiceField(label=_("Service item"), queryset=CatalogItem.objects.none())

    def __init__(self, *args, company, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = CatalogItem.objects.filter(
            company=company, kind=CatalogItem.Kind.SERVICE, is_active=True,
        )


class PurchaseForm(TradeForm):
    source_review = PurchaseSourceField(label=_("Approved source invoice"), queryset=Review.objects.none())
    expense_category = forms.ModelChoiceField(label=_("Expense category"), queryset=ExpenseCategory.objects.none())
    field_order = ["source_review", "reference", "partner", "expense_category", "product"]

    def __init__(self, *args, company, **kwargs):
        super().__init__(*args, company=company, **kwargs)
        self.fields["partner"].queryset = Partner.objects.filter(company=company, is_active=True, is_supplier=True)
        self.fields["product"].required = False
        self.fields["expense_category"].queryset = ExpenseCategory.objects.filter(company=company, is_active=True)
        approved = approved_documents(eligible_purchase_documents(company))
        self.fields["source_review"].queryset = Review.objects.filter(
            pk__in=approved.values("export_decision_id"),
        ).select_related("document").order_by("-document__invoice_date", "pk")


class SaleForm(TradeForm):
    issued_on = forms.DateField(label=_("Document date"), widget=forms.DateInput(attrs={"type": "date"}))
    description = forms.CharField(label=_("Description"), max_length=250, required=False)
    quantity = forms.DecimalField(label=_("Quantity"), max_digits=12, decimal_places=6, min_value=Decimal("0.000001"))
    unit_price = forms.DecimalField(label=_("Unit price (VND)"), max_digits=15, decimal_places=0,
                                    min_value=Decimal("1"))
    tax_rate = forms.DecimalField(label=_("Tax rate (%)"), max_digits=7, decimal_places=4,
                                   min_value=Decimal("0"), max_value=Decimal("100"))

    def __init__(self, *args, company, **kwargs):
        super().__init__(*args, company=company, **kwargs)
        self.fields["partner"].queryset = Partner.objects.filter(company=company, is_active=True, is_customer=True)


class TradeStateForm(forms.Form):
    note = forms.CharField(label=_("Reason"), required=False, max_length=250, widget=forms.Textarea(attrs={"rows": 2}))


class TradeFilter(forms.Form):
    start = forms.DateField(label=_("From date"), required=False, widget=forms.DateInput(attrs={"type": "date"}))
    end = forms.DateField(label=_("To date"), required=False, widget=forms.DateInput(attrs={"type": "date"}))
    kind = forms.ChoiceField(label=_("Document type"), required=False,
                             choices=[("", _("All types")), *BusinessTransaction.Kind.choices])
    partner = forms.ModelChoiceField(label=_("Business partner"), queryset=Partner.objects.none(), required=False)

    def __init__(self, *args, company, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["partner"].queryset = Partner.objects.filter(company=company)

    def clean(self):
        values = super().clean()
        start, end = values.get("start"), values.get("end")
        if start and end and start > end:
            self.add_error("end", _("End date must be on or after the start date."))
        return values

    def scope(self, base):
        if not self.is_valid():
            return base.none()
        start, end, kind, partner = (self.cleaned_data[key] for key in ("start", "end", "kind", "partner"))
        filters = {key: value for key, value in (
            ("issued_on__gte", start), ("issued_on__lte", end), ("kind", kind), ("partner", partner),
        ) if value}
        return base.filter(**filters)
