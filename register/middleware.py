from django.http import HttpResponse

MAX_REQUEST_BYTES = 42 * 1024 * 1024


def limit_request_size(get_response):
    def middleware(request):
        try:
            size = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            return HttpResponse("Invalid request size.", status=400)
        if size > MAX_REQUEST_BYTES:
            return HttpResponse("Upload exceeds the batch size limit.", status=413)
        return get_response(request)

    return middleware
