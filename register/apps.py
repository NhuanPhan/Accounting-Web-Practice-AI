from django.apps import AppConfig


class RegisterConfig(AppConfig):
    name = "register"

    def ready(self):
        from . import search  # noqa: F401
        from .administration import access  # noqa: F401
