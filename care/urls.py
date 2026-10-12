from .views import create_app

app_name = 'care'
application = create_app()
urlpatterns = application.urlpatterns
