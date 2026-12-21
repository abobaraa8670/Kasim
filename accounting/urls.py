from django.urls import path
from . import views

urlpatterns = [
    path('dashboard/', views.dashboard, name='dashboard'),
    path('financial-summary/', views.financial_summary, name='financial_summary'),
    path('income-statement/', views.income_statement, name='income_statement'),
    path('balance-sheet/', views.balance_sheet, name='balance_sheet'),
    path('users/', views.users_list, name='users_list'),
    path('users/add/', views.add_user, name='add_user'),
    path('users/<int:user_id>/delete/', views.delete_user, name='delete_user'),
    path('journal-entries/', views.journal_entries_list, name='journal_entries_list'),
    path('journal-entries/add/', views.add_journal_entry, name='add_journal_entry'),
    path('journal-entries/<int:entry_id>/edit/', views.edit_journal_entry, name='edit_journal_entry'),
    path('journal-entries/<int:entry_id>/delete/', views.delete_journal_entry, name='delete_journal_entry'),
    path('accounts/', views.accounts_list, name='accounts_list'),
    path('accounts/add/', views.add_account, name='add_account'),
    path('accounts/<int:account_id>/edit/', views.edit_account, name='edit_account'),
    path('accounts/<int:account_id>/delete/', views.delete_account, name='delete_account'),
    path('general-ledger/', views.general_ledger, name='general_ledger'),
    path('trial-balance/', views.trial_balance, name='trial_balance'),
    path('fixed-assets/', views.fixed_assets_list, name='fixed_assets_list'),
    path('fixed-assets/add/', views.add_fixed_asset, name='add_fixed_asset'),
    path('fixed-assets/<int:asset_id>/depreciate/', views.post_depreciation, name='post_depreciation'),
    path('logout/', views.logout_view, name='logout'),
]