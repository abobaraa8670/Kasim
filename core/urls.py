from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path('i18n/', include('django.conf.urls.i18n')),
    path('admin/', admin.site.urls),
    path(
        'favicon.ico',
        RedirectView.as_view(url='/static/accounting/images/kasim_logo.jpg', permanent=False),
        name='favicon',
    ),
    path('', RedirectView.as_view(url='/accounting/dashboard/', permanent=False), name='root_home'),
    path('accounting/', include('accounting.urls')),
]