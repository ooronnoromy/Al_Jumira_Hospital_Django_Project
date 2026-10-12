from django.http import HttpResponse
from hospital.csrf import csrf_failure as hospital_csrf_failure


def csrf_failure(request, reason=''):
    if request.path.startswith('/hospital/'):
        return hospital_csrf_failure(request, reason)
    return HttpResponse('Your form expired. Refresh the page and try again.', status=403)
