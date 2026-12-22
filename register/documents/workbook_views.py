from hashlib import sha256
from pathlib import PurePath

from django.contrib.auth.decorators import login_required
from django.core import signing
from django.shortcuts import redirect, render
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from openpyxl.utils import get_column_letter

from ..excel.reader import InvalidWorkbook
from ..models.workspace import WorkbookColumnMapping
from ..workspace.access import company_for
from .invoice import MAX_FILE_BYTES, REQUIRED_HEADER, batch_validation
from .workbook_import import import_workbook_batch
from .workbook_register import (
    FIELDS, NUMERIC_STYLES, PREVIEW_ROWS, RegisterMappingError, header_signature, mapping_errors, workbook_mapping,
)


SIGNING_SALT = "register.invoice-workbook-preview"
LAYOUT_SALT = "register.invoice-workbook-layout"
PREVIEW_TTL = 30 * 60


def posted_mapping(data):
    mapping = {}
    for field in FIELDS:
        value = data.get(f"column_{field}")
        if value:
            mapping[field] = int(value)
    return mapping


def workbook_confirmation(request, company, raw, filename, preview, mapping, numeric_style):
    return {
        "company": company.pk, "actor": request.user.pk, "source": sha256(raw).hexdigest(),
        "filename": filename, "worksheet": preview.worksheet, "header_row": preview.header_row,
        "mapping": mapping, "numeric_style": numeric_style,
    }


def signature_matches(token, state, salt):
    try:
        return signing.loads(token, salt=salt, max_age=PREVIEW_TTL) == state
    except signing.BadSignature:
        return False


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def import_workbook(request):
    company = company_for(request, write=True)
    context = {"company": company, "numeric_styles": NUMERIC_STYLES}
    if request.method == "POST":
        try:
            response = handle_workbook(request, company, context)
        except (InvalidWorkbook, RegisterMappingError) as error:
            context["errors"] = [gettext(str(error))]
        except OSError:
            context["errors"] = [gettext("The workbook could not be saved. Try the import again.")]
        else:
            if response is not None:
                return response
    return render(request, "register/documents/workbook_import.html", context)


def handle_workbook(request, company, context):
    upload = request.FILES.get("workbook")
    if upload is None or PurePath(upload.name).suffix.lower() != ".xlsx" or upload.size > MAX_FILE_BYTES:
        raise RegisterMappingError(gettext("Choose an XLSX workbook no larger than 2 MB."))
    raw = upload.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise RegisterMappingError(gettext("Choose an XLSX workbook no larger than 2 MB."))
    action = request.POST.get("action")
    numeric_style = request.POST.get("numeric_style", "point")
    if action not in {"inspect", "preview", "confirm"} or numeric_style not in dict(NUMERIC_STYLES):
        raise RegisterMappingError(gettext("Choose a workbook and preview its data again."))
    try:
        header_row = int(request.POST.get("header_row", "1"))
        mapping = None if action == "inspect" else posted_mapping(request.POST)
    except ValueError as error:
        raise RegisterMappingError(gettext("Choose valid row and column numbers.")) from error
    worksheet = request.POST.get("worksheet")
    layout = {"actor": request.user.pk, "company": company.pk, "source": sha256(raw).hexdigest(),
              "worksheet": worksheet, "header_row": header_row}
    refresh_mapping = action == "preview" and not signature_matches(request.POST.get("layout", ""), layout, LAYOUT_SALT)
    preview = workbook_mapping(raw, worksheet, header_row, None if refresh_mapping else mapping, numeric_style)
    layout["worksheet"] = preview.worksheet
    signature = header_signature(preview.columns)
    saved = None
    selected = mapping
    if mapping is None or refresh_mapping:
        selected = preview.suggested_mapping
        if preview.columns:
            saved = WorkbookColumnMapping.objects.filter(company=company, header_signature=signature).first()
        if saved and not mapping_errors(preview.columns, saved.mapping) and saved.numeric_style in dict(NUMERIC_STYLES):
            selected = saved.mapping
            numeric_style = saved.numeric_style
        else:
            saved = None
    context.update({
        "preview": preview, "filename": upload.name, "numeric_style": numeric_style, "errors": preview.errors,
        "layout": signing.dumps(layout, salt=LAYOUT_SALT),
        "columns": [(number, get_column_letter(number), label, preview.samples.get(number))
                    for number, label in preview.columns],
        "fields": [(field, label, field in REQUIRED_HEADER, selected.get(field), preview.samples.get(selected.get(field)))
                   for field, label in FIELDS.items()],
        "has_saved_mapping": saved is not None,
        "unmapped_required": not REQUIRED_HEADER.issubset(selected),
    })
    if refresh_mapping:
        context["errors"] = preview.errors or [gettext("The worksheet, header row or workbook changed. Check the column mapping before previewing.")]
        return None
    if action == "inspect" or preview.errors:
        return None
    confirmation = workbook_confirmation(request, company, raw, upload.name, preview, mapping, numeric_style)
    if action == "confirm":
        if not signature_matches(request.POST.get("confirmation", ""), confirmation, SIGNING_SALT):
            raise RegisterMappingError(gettext("The workbook or mapping changed, or the preview expired. Preview it again."))
        saved_mapping = (signature, mapping, numeric_style) if request.POST.get("remember_mapping") == "1" else None
        batch = import_workbook_batch(company, request.user, upload.name, raw, preview.invoices,
                                      saved_mapping=saved_mapping)
        return redirect("batch", batch_id=batch.pk)
    context.update({
        "confirmation": signing.dumps(confirmation, salt=SIGNING_SALT),
        "invoice_rows": [(row, batch_validation(row.invoice)) for row in preview.invoices[:PREVIEW_ROWS]],
        "remaining": max(0, len(preview.invoices) - PREVIEW_ROWS),
    })
    return None
