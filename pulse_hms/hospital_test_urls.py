"""Original HMS URL layout for the unchanged hospital regression scenarios.

Combined routing and shared authentication are tested separately in care.tests.
"""
from django.urls import include, path
from django.contrib import admin
from hospital.health import healthcheck

urlpatterns = [path('healthz/', healthcheck, name='healthcheck'),
               path('admin/', admin.site.urls), path('', include('hospital.urls'))]
