from django.core.files.base import ContentFile
from django.db import transaction
from django.http import FileResponse

from ..models import Export


def archive_export(workbook, **fields):
    record = Export(**fields)
    record.file.save("result.xlsx", ContentFile(workbook.getvalue()), save=False)
    try:
        with transaction.atomic():
            record.save(force_insert=True)
    except Exception:
        record.file.delete(save=False)
        raise


def excel_download(workbook, filename):
    response = FileResponse(workbook, as_attachment=True, filename=filename,
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Cache-Control"] = "private, no-store"
    return response
