from django.contrib.auth import views as auth_views
from django.urls import path
from . import views

urlpatterns = [
    path('', views.dashboard, name='accounting_home'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path(
        'login/',
        auth_views.LoginView.as_view(template_name='registration/login.html'),
        name='login',
    ),
    path('logout/', views.logout_view, name='logout'),
    path('journal/', views.journal_entries_list, name='journal_entries_list'),
    path('journal/add/', views.add_journal_entry, name='add_journal_entry'),
    path('journal/<int:entry_id>/edit/', views.edit_journal_entry, name='edit_journal_entry'),
    path('journal/<int:entry_id>/delete/', views.delete_journal_entry, name='delete_journal_entry'),
    path('financial-summary/', views.financial_summary, name='financial_summary'),
    path('trial-balance/', views.trial_balance, name='trial_balance'),
    path('general-ledger/', views.general_ledger, name='general_ledger'),
    path('income-statement/', views.income_statement, name='income_statement'),
    path('balance-sheet/', views.balance_sheet, name='balance_sheet'),
    path('fixed-assets/', views.fixed_assets_list, name='fixed_assets_list'),
    path('fixed-assets/add/', views.add_fixed_asset, name='add_fixed_asset'),
    path('fixed-assets/<int:asset_id>/depreciate/', views.post_depreciation, name='post_depreciation'),
    path('users/', views.users_list, name='users_list'),
    path('users/add/', views.add_user, name='add_user'),
    path('users/<int:user_id>/delete/', views.delete_user, name='delete_user'),
    path('audit-logs/', views.audit_logs_list, name='audit_logs_list'),
]