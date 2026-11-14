from django.contrib import admin
from django.urls import path, include
from hospital.health import healthcheck
from care.shared_views import hospital_login, hospital_logout

urlpatterns = [
        path('healthz/', healthcheck, name='healthcheck'),
        path('admin/', admin.site.urls),
        path('patient-portal/', include('hospital.patient_portal_urls')),
        path('hospital/login', hospital_login),
        path('hospital/', hospital_login),
        path('hospital/logout', hospital_logout),
        path('hospital/', include('hospital.urls')),
        path('', include('care.urls')),
    ]
