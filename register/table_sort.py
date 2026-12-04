from django.db.models import F, Func, IntegerField


def sort_table(queryset, requested, columns, *, default, aliases=None):
    sort = (aliases or {}).get(requested, requested)
    if sort.removeprefix("-") not in columns:
        sort = ""
    effective_sort = sort or default
    descending = effective_sort.startswith("-")
    fields = columns[effective_sort.removeprefix("-")]
    ordering = []
    for field in fields if isinstance(fields, tuple) else (fields,):
        expression = F(field) if isinstance(field, str) else field
        ordering.append(expression.desc(nulls_last=True) if descending else expression.asc(nulls_last=True))
    return queryset.order_by(*ordering, "-pk" if descending else "pk"), sort


class JSONArrayLength(Func):
    function = "JSON_ARRAY_LENGTH"
    output_field = IntegerField()

    def as_postgresql(self, compiler, connection, **extra_context):
        return super().as_sql(compiler, connection, function="JSONB_ARRAY_LENGTH", **extra_context)
