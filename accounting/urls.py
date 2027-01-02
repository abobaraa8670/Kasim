from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required, user_passes_test
from django.urls import path

from . import exports, pdf_exports, views
from . import subledger_views

from django.contrib import messages
from django.shortcuts import redirect
from .permissions import can_view_audit_logs

def _audit_export_guard(view_func):
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not can_view_audit_logs(request.user):
            messages.error(request, "هذه الصفحة مخصصة لمدير النظام ومراجع الحسابات فقط.")
            return redirect('dashboard')
        return view_func(request, *args, **kwargs)
    return _wrapped

urlpatterns = [
    path('login/', auth_views.LoginView.as_view(template_name='accounting/login.html'), name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('accounts/', views.accounts_list, name='accounts_list'),
    path('accounts/add/', views.add_account, name='add_account'),
    path('accounts/<int:account_id>/edit/', views.edit_account, name='edit_account'),
    path('accounts/<int:account_id>/delete/', views.delete_account, name='delete_account'),
    path('profile/', views.profile_view, name='profile'),
    path('journal-entries/', views.journal_entries_list, name='journal_entries_list'),
    path('journal-entries/add/', views.add_journal_entry, name='add_journal_entry'),
    path('journal-entries/<int:entry_id>/edit/', views.edit_journal_entry, name='edit_journal_entry'),
    path('journal-entries/<int:entry_id>/delete/', views.delete_journal_entry, name='delete_journal_entry'),
    path('financial-summary/', views.financial_summary, name='financial_summary'),
    path('trial-balance/', views.trial_balance, name='trial_balance'),
    path('general-ledger/', views.general_ledger, name='general_ledger'),
    path('income-statement/', views.income_statement, name='income_statement'),
    path('balance-sheet/', views.balance_sheet, name='balance_sheet'),
    path('fixed-assets/', views.fixed_assets_list, name='fixed_assets_list'),
    path('fixed-assets/add/', views.add_fixed_asset, name='add_fixed_asset'),
    path('fixed-assets/<int:asset_id>/depreciate/', views.post_depreciation, name='post_depreciation'),
    path('users/', views.users_list, name='users_list'),
    path('users/<int:user_id>/edit/', views.edit_user, name='edit_user'),
    path('users/add/', views.add_user, name='add_user'),
    path('users/<int:user_id>/delete/', views.delete_user, name='delete_user'),
    path('audit-logs/', views.audit_logs_list, name='audit_logs_list'),
    path('income-statement/export/excel/', login_required(exports.export_income_statement_excel), name='export_income_statement_excel'),
    path('balance-sheet/export/excel/', login_required(exports.export_balance_sheet_excel), name='export_balance_sheet_excel'),
    path('trial-balance/export/excel/', login_required(exports.export_trial_balance_excel), name='export_trial_balance_excel'),
    path('general-ledger/export/excel/', login_required(exports.export_general_ledger_excel), name='export_general_ledger_excel'),
    path('income-statement/export/pdf/', login_required(pdf_exports.export_income_statement_pdf), name='export_income_statement_pdf'),
    path('balance-sheet/export/pdf/', login_required(pdf_exports.export_balance_sheet_pdf), name='export_balance_sheet_pdf'),
    path('trial-balance/export/pdf/', login_required(pdf_exports.export_trial_balance_pdf), name='export_trial_balance_pdf'),
    path('general-ledger/export/pdf/', login_required(pdf_exports.export_general_ledger_pdf), name='export_general_ledger_pdf'),
    path('financial-summary/export/excel/', login_required(exports.export_financial_summary_excel), name='export_financial_summary_excel'),
    path('fixed-assets/export/excel/', login_required(exports.export_fixed_assets_excel), name='export_fixed_assets_excel'),
    path('financial-summary/export/pdf/', login_required(pdf_exports.export_financial_summary_pdf), name='export_financial_summary_pdf'),
    path('fixed-assets/export/pdf/', login_required(pdf_exports.export_fixed_assets_pdf), name='export_fixed_assets_pdf'),
    path('audit-logs/export/excel/', _audit_export_guard(exports.export_audit_logs_excel), name='export_audit_logs_excel'),
    path('audit-logs/export/pdf/', _audit_export_guard(pdf_exports.export_audit_logs_pdf), name='export_audit_logs_pdf'),
    path('subledgers/<str:kind>/', subledger_views.subledger_list, name='subledger_list'),
    path('subledgers/<str:kind>/add/', subledger_views.subledger_create, name='subledger_create'),
    path('subledgers/item/<int:pk>/', subledger_views.subledger_detail, name='subledger_detail'),
    path('subledgers/<int:pk>/edit/', subledger_views.subledger_edit, name='subledger_edit'),
    path('subledgers/<str:kind>/export/excel/', login_required(exports.export_subledger_list_excel), name='subledger_list_export_excel'),
    path('subledgers/<str:kind>/export/pdf/', login_required(pdf_exports.export_subledger_list_pdf), name='subledger_list_export_pdf'),
    path('subledgers/item/<int:pk>/export/excel/', login_required(exports.export_subledger_detail_excel), name='subledger_detail_export_excel'),
    path('subledgers/item/<int:pk>/export/pdf/', login_required(pdf_exports.export_subledger_detail_pdf), name='subledger_detail_export_pdf'),

]
