from unicodedata import normalize

from django.db.backends.signals import connection_created
from django.db.models import CharField, F, Func, Q, Value
from django.db.models.functions import Lower
from django.db.models.lookups import Contains
from django.dispatch import receiver


VIETNAMESE_LETTERS = "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"
SEARCH_FROM = VIETNAMESE_LETTERS + VIETNAMESE_LETTERS.upper()
SEARCH_TO = "".join(normalize("NFD", character)[0] if character not in "đĐ" else "d" for character in SEARCH_FROM)
SEARCH_TRANSLATION = str.maketrans(SEARCH_FROM, SEARCH_TO)


def folded_search_text(value):
    return normalize("NFC", value).translate(SEARCH_TRANSLATION).lower() if value is not None else None


@receiver(connection_created, dispatch_uid="smartledger_search_text")
def register_sqlite_search(sender, connection, **kwargs):
    if connection.vendor == "sqlite":
        connection.connection.create_function("smartledger_search_text", 1, folded_search_text, deterministic=True)


class SearchText(Func):
    function = "smartledger_search_text"
    output_field = CharField()

    def as_postgresql(self, compiler, connection):
        expression = self.get_source_expressions()[0]
        normalized = Func(expression, template="normalize(%(expressions)s, NFC)", output_field=CharField())
        translated = Func(normalized, Value(SEARCH_FROM), Value(SEARCH_TO), function="translate")
        return compiler.compile(Lower(translated))


def search_contains(query, *fields):
    normalized = folded_search_text(query)
    match = Q()
    for field in fields:
        match |= Q(Contains(SearchText(F(field)), normalized))
    return match
