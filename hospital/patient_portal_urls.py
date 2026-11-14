from django.urls import path
from . import patient_portal

app_name = 'patient_portal'
urlpatterns = [
    path('', patient_portal.login, name='login'),
    path('reports/', patient_portal.reports, name='reports'),
    path('reports/<int:item_id>/', patient_portal.report, name='report'),
    path('logout/', patient_portal.logout, name='logout'),
]
