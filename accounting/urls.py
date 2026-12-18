from django.contrib.auth import views as auth_views
from django.urls import path
from . import views

urlpatterns = [
    path('login/', auth_views.LoginView.as_view(template_name='registration/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page='/accounting/login/'), name='logout'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('financial-summary/', views.financial_summary, name='financial_summary'),
    path('add-journal-entry/', views.add_journal_entry, name='add_journal_entry'),
    path('journal-entries/', views.journal_entries_list, name='journal_entries_list'),
    path('edit-journal-entry/<int:entry_id>/', views.edit_journal_entry, name='edit_journal_entry'),
    path('delete-journal-entry/<int:entry_id>/', views.delete_journal_entry, name='delete_journal_entry'),
    path('accounts/', views.accounts_list, name='accounts_list'),
    path('add-account/', views.add_account, name='add_account'),
    path('edit-account/<int:account_id>/', views.edit_account, name='edit_account'),
    path('delete-account/<int:account_id>/', views.delete_account, name='delete_account'),
    path('general-ledger/', views.general_ledger, name='general_ledger'),
    path('trial-balance/', views.trial_balance, name='trial_balance'),
    path('income-statement/', views.income_statement, name='income_statement'),
    path('balance-sheet/', views.balance_sheet, name='balance_sheet'),
    path('users/', views.users_list, name='users_list'),
    path('add-user/', views.add_user, name='add_user'),
    path('users/<int:user_id>/delete/', views.delete_user, name='delete_user'),
]