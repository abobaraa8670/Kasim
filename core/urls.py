from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path('', RedirectView.as_view(url='/accounting/dashboard/', permanent=False)),
    path('admin/', admin.site.urls),
    path('accounting/login/', auth_views.LoginView.as_view(template_name='registration/login.html'), name='login'),
    path('accounting/', include('accounting.urls')),
]