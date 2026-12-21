@login_required
def general_ledger(request):
    accounts = Account.objects.all().order_by('code', 'id')
    account_id = (request.GET.get('account_id') or '').strip()
    date_from = (request.GET.get('date_from') or '').strip()
    date_to = (request.GET.get('date_to') or '').strip()

    selected_account = None
    lines_data = []
    total_debit = ZERO
    total_credit = ZERO
    final_balance = ZERO
    balance_side = 'متوازن'

    if account_id:
        selected_account = get_object_or_404(Account, pk=account_id)
        norm_type = _normalize_account_type(selected_account.account_type)

        entries_qs = JournalEntryLine.objects.filter(
            account=selected_account
        ).select_related('entry', 'account')

        if date_from:
            entries_qs = entries_qs.filter(entry__date__gte=date_from)
        if date_to:
            entries_qs = entries_qs.filter(entry__date__lte=date_to)

        entries_lines = entries_qs.order_by('entry__date', 'entry__id', 'id')
        running_balance = ZERO

        for line in entries_lines:
            d = _to_decimal(line.debit)
            c = _to_decimal(line.credit)
            total_debit += d
            total_credit += c

            if norm_type in ('asset', 'expense'):
                running_balance = (running_balance + d - c).quantize(TWO_PLACES)
            else:
                running_balance = (running_balance + c - d).quantize(TWO_PLACES)

            lines_data.append({
                'date': line.entry.date,
                'entry_id': line.entry.id,
                'reference': line.entry.reference or '-',
                'description': line.entry.description or '-',
                'debit': d,
                'credit': c,
                'balance': running_balance,
            })

        total_debit = total_debit.quantize(TWO_PLACES)
        total_credit = total_credit.quantize(TWO_PLACES)
        final_balance = running_balance.quantize(TWO_PLACES)

        if norm_type in ('asset', 'expense'):
            balance_side = 'مدين' if final_balance >= ZERO else 'دائن'
        else:
            balance_side = 'دائن' if final_balance >= ZERO else 'مدين'

    return render(request, 'accounting/general_ledger.html', {
        'date_from': date_from,
        'date_to': date_to,
        'accounts': accounts,
        'account': selected_account,
        'lines': lines_data,
        'total_debit': total_debit,
        'total_credit': total_credit,
        'final_balance': abs(final_balance).quantize(TWO_PLACES),
        'balance_side': balance_side,
    })