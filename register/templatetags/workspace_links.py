from django import template

from ..workspace.access import global_reverse

register = template.Library()


@register.simple_tag
def global_url(name, *args, **kwargs):
    return global_reverse(name, args=args, kwargs=kwargs)
