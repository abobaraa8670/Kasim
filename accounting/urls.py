from django.contrib.auth import views as auth_views
from django.urls import path
from . import views

urlpatterns = [
    path('dashboard/', views.dashboard, name='dashboard'),
    path(
        'login/',
        auth_views.LoginView.as_view(template_name='registration/login.html'),
        name='login',
    ),
    path('logout/', views.logout_view, name='logout'),
    path('journal/add/', views.add_journal_entry, name='add_journal_entry'),
    path('journal/<int:entry_id>/edit/', views.edit_journal_entry, name='edit_journal_entry'),
    path('journal/<int:entry_id>/delete/', views.delete_journal_entry, name='delete_journal_entry'),
    path('audit-logs/', views.audit_logs_list, name='audit_logs_list'),
]
path('fixed-assets/', views.fixed_assets_list, name='fixed_assets_list'),