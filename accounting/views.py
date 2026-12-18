def _format_report_rows(items):
    return [
        {
            'code': item['account'].code,
            'name': f"{item['account'].code} - {item['account'].name}",
            'account_name': item['account'].name,
            'account_type': item['account'].account_type,
            'debit': item['debit'],
            'credit': item['credit'],
            'balance': item['balance'],
            'amount': item['balance'],
        }
        for item in items
    ]


def financial_summary(request):
    assets = _get_accounts_with_totals('asset')
    liabilities = _get_accounts_with_totals('liability')
    revenues = _get_accounts_with_totals('revenue')
    expenses = _get_accounts_with_totals('expense')

    total_assets = sum((item['balance'] for item in assets), ZERO).quantize(TWO_PLACES)
    total_liabilities = sum((item['balance'] for item in liabilities), ZERO).quantize(TWO_PLACES)
    total_revenue = sum((item['balance'] for item in revenues), ZERO).quantize(TWO_PLACES)
    total_expense = sum((item['balance'] for item in expenses), ZERO).quantize(TWO_PLACES)
    net_income = (total_revenue - total_expense).quantize(TWO_PLACES)

    return render(request, 'accounting/financial_summary.html', {
        'total_assets': total_assets,
        'total_liabilities': total_liabilities,
        'total_revenue': total_revenue,
        'total_expense': total_expense,
        'net_income': net_income,
    })


def income_statement(request):
    revenues = _get_accounts_with_totals('revenue')
    expenses = _get_accounts_with_totals('expense')

    revenue_rows = _format_report_rows(revenues)
    expense_rows = _format_report_rows(expenses)

    total_revenue = sum((item['balance'] for item in revenues), ZERO).quantize(TWO_PLACES)
    total_expense = sum((item['balance'] for item in expenses), ZERO).quantize(TWO_PLACES)
    net_income = (total_revenue - total_expense).quantize(TWO_PLACES)

    return render(request, 'accounting/income_statement.html', {
        'revenues': revenue_rows,
        'expenses': expense_rows,
        'revenue_list': revenue_rows,
        'expense_list': expense_rows,
        'total_revenue': total_revenue,
        'total_expense': total_expense,
        'net_income': net_income,
    })


def balance_sheet(request):
    assets = _get_accounts_with_totals('asset')
    liabilities = _get_accounts_with_totals('liability')
    equity_accounts = _get_accounts_with_totals('equity')
    revenues = _get_accounts_with_totals('revenue')
    expenses = _get_accounts_with_totals('expense')

    asset_list = _format_report_rows([i for i in assets if i['balance'] != ZERO])
    liability_list = _format_report_rows([i for i in liabilities if i['balance'] != ZERO])
    equity_list = _format_report_rows([i for i in equity_accounts if i['balance'] != ZERO])

    total_assets = sum((i['balance'] for i in assets), ZERO).quantize(TWO_PLACES)
    total_liabilities = sum((i['balance'] for i in liabilities), ZERO).quantize(TWO_PLACES)
    total_equity = sum((i['balance'] for i in equity_accounts), ZERO).quantize(TWO_PLACES)

    total_revenue = sum((i['balance'] for i in revenues), ZERO).quantize(TWO_PLACES)
    total_expense = sum((i['balance'] for i in expenses), ZERO).quantize(TWO_PLACES)
    net_income = (total_revenue - total_expense).quantize(TWO_PLACES)

    total_equity_final = (total_equity + net_income).quantize(TWO_PLACES)
    total_liabilities_and_equity = (total_liabilities + total_equity_final).quantize(TWO_PLACES)
    balance_diff = (total_assets - total_liabilities_and_equity).quantize(TWO_PLACES)

    return render(request, 'accounting/balance_sheet.html', {
        'assets': asset_list,
        'liabilities': liability_list,
        'equity': equity_list,
        'asset_list': asset_list,
        'liability_list': liability_list,
        'equity_list': equity_list,
        'total_assets': total_assets,
        'total_liabilities': total_liabilities,
        'total_equity': total_equity,
        'net_income': net_income,
        'total_equity_final': total_equity_final,
        'total_liabilities_and_equity': total_liabilities_and_equity,
        'balance_diff': balance_diff,
        'is_balanced': total_assets == total_liabilities_and_equity,
    })


def trial_balance(request):
    items = _get_accounts_with_totals()
    rows = []
    sum_debit = ZERO
    sum_credit = ZERO

    for item in items:
        acc = item['account']
        bal = item['balance']
        debit_col = ZERO
        credit_col = ZERO

        if acc.account_type in ('asset', 'expense'):
            if bal >= ZERO:
                debit_col = bal
            else:
                credit_col = abs(bal).quantize(TWO_PLACES)
        else:
            if bal >= ZERO:
                credit_col = bal
            else:
                debit_col = abs(bal).quantize(TWO_PLACES)

        sum_debit += debit_col
        sum_credit += credit_col
        rows.append({
            'code': acc.code,
            'name': acc.name,
            'account': acc,
            'debit': debit_col,
            'credit': credit_col,
            'balance': bal,
        })

    sum_debit = sum_debit.quantize(TWO_PLACES)
    sum_credit = sum_credit.quantize(TWO_PLACES)

    return render(request, 'accounting/trial_balance.html', {
        'rows': rows,
        'accounts': rows,
        'total_debit': sum_debit,
        'total_credit': sum_credit,
        'is_balanced': sum_debit == sum_credit,
    })