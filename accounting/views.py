@login_required
def general_ledger(request):
    accounts = Account.objects.all().order_by('code', 'id')
    account_id = request.GET.get('account_id')
    date_from = (request.GET.get('date_from') or '').strip()
    date_to = (request.GET.get('date_to') or '').strip()
    selected_account = None
    target_accounts = []
    lines_data = []
    total_debit = ZERO
    total_credit = ZERO
    final_balance = ZERO
    balance_side = 'متوازن'

    if account_id:
        selected_account = get_object_or_404(Account, pk=account_id)
        norm_type = _normalize_account_type(selected_account.account_type)

        base_code = (selected_account.code or '').strip()
        if base_code.endswith('00'):
            prefix = base_code[:-2]
            target_accounts = [
                acc for acc in accounts
                if acc.pk == selected_account.pk
                or (
                    acc.code != base_code
                    and acc.code.startswith(prefix)
                    and len(acc.code) > len(base_code)
                    and acc.code[len(base_code):len(base_code) + 1] in ('-', '_')
                )
            ]
            if len(target_accounts) == 1:
                target_accounts = [
                    acc for acc in accounts
                    if acc.code.startswith(base_code)
                ]
        else:
            target_accounts = [selected_account]

        entries_qs = JournalEntryLine.objects.filter(
            account__in=target_accounts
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
            line_type = _normalize_account_type(line.account.account_type)
            if line_type in ('asset', 'expense'):
                running_balance = (running_balance + d - c).quantize(TWO_PLACES)
            else:
                running_balance = (running_balance + c - d).quantize(TWO_PLACES)

            lines_data.append({
                'date': line.entry.date,
                'entry_id': line.entry.id,
                'reference': line.entry.reference or '-',
                'description': f"{line.account.code} - {line.entry.description}" if len(target_accounts) > 1 else (line.entry.description or '-'),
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