from django.contrib.auth.views import LogoutView
from django.urls import path
from . import views

urlpatterns = [
    path("edit-journal-entry/<int:entry_id>/", views.edit_journal_entry, name="edit_journal_entry"),
    path("delete-journal-entry/<int:entry_id>/", views.delete_journal_entry, name="delete_journal_entry"),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('financial-summary/', views.financial_summary, name='financial_summary'),
    path('add-journal-entry/', views.add_journal_entry, name='add_journal_entry'),
    path('journal-entries/', views.journal_entries_list, name='journal_entries_list'),
    path('journal-entries/<int:entry_id>/edit/', views.edit_journal_entry, name='edit_journal_entry'),
    path('journal-entries/<int:entry_id>/delete/', views.delete_journal_entry, name='delete_journal_entry'),
    path('accounts/', views.accounts_list, name='accounts_list'),
    path('accounts/add/', views.add_account, name='add_account'),
    path('accounts/<int:account_id>/edit/', views.edit_account, name='edit_account'),
    path('accounts/<int:account_id>/delete/', views.delete_account, name='delete_account'),
    path('general-ledger/', views.general_ledger, name='general_ledger'),
    path('trial-balance/', views.trial_balance, name='trial_balance'),
    path('income-statement/', views.income_statement, name='income_statement'),
    path('balance-sheet/', views.balance_sheet, name='balance_sheet'),
    path('users/', views.users_list, name='users_list'),
    path('users/add/', views.add_user, name='add_user'),
    path('users/<int:user_id>/delete/', views.delete_user, name='delete_user'),
    path('logout/', LogoutView.as_view(next_page='/accounting/login/'), name='logout'),
    path('add-user/', views.add_user, name='add_user_alt'),
]
