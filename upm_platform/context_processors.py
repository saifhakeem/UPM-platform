from django.conf import settings


def public_demo(request):
    return {"public_demo": settings.PUBLIC_DEMO}
