from django.urls import path
from . import views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('journal/add/', views.add_journal_entry, name='add_journal_entry'),
    path('journal/<int:entry_id>/edit/', views.edit_journal_entry, name='edit_journal_entry'),
    path('journal/<int:entry_id>/delete/', views.delete_journal_entry, name='delete_journal_entry'),
    path('fixed-assets/', views.fixed_assets_list, name='fixed_assets_list'),
    path('fixed-assets/add/', views.add_fixed_asset, name='add_fixed_asset'),
    path('fixed-assets/<int:asset_id>/depreciate/', views.post_depreciation, name='post_depreciation'),
    path('audit-logs/', views.audit_logs_list, name='audit_logs_list'),
    path('logout/', views.logout_view, name='logout'),
]