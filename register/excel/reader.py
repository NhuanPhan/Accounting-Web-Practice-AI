from contextlib import contextmanager
from io import BytesIO
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from ..documents.invoice import UnsupportedInvoice


class InvalidWorkbook(ValueError):
    pass


@contextmanager
def open_workbook(raw):
    try:
        with ZipFile(BytesIO(raw)) as archive:
            entries = archive.infolist()
            if len(entries) > 200 or sum(entry.file_size for entry in entries) > 20 * 1024 * 1024:
                raise InvalidWorkbook("The expanded workbook is too large for this pilot.")
        workbook = load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
        try:
            yield workbook
        finally:
            workbook.close()
    except (InvalidWorkbook, UnsupportedInvoice):
        raise
    except (BadZipFile, DefusedXmlException, InvalidFileException, IndexError, KeyError, OSError,
            ParseError, RuntimeError, TypeError, ValueError) as error:
        raise InvalidWorkbook("Excel could not read this workbook. Save a new copy as .xlsx and try again.") from error
