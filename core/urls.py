from django.contrib import admin
from django.urls import path, include
from django.views.generic import RedirectView

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounting/', include('accounting.urls')),
    path('accounting/', include('django.contrib.auth.urls')),
    # هذا السطر يحول الصفحة الرئيسية إلى صفحة تسجيل الدخول
    path('', RedirectView.as_view(url='/accounting/login/')),
]