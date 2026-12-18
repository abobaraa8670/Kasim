from django.core.management.base import BaseCommand
from django.db import transaction

from accounting.models import Account


class Command(BaseCommand):
    help = "Migrate legacy 6xxx expense accounts to 5xxx while preserving expense_category."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview changes without modifying the database.",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        existing_codes = set(Account.objects.values_list("code", flat=True))
        changed = 0
        conflicts = 0

        accounts = Account.objects.filter(account_type="expense").order_by("code", "id")

        with transaction.atomic():
            for acc in accounts:
                raw_code = str(acc.code or "").strip()
                digits = "".join(ch for ch in raw_code if ch.isdigit())

                target_category = "cogs" if digits.startswith(("50", "51", "52")) else "operating"
                target_code = raw_code

                if digits.startswith("6"):
                    suffix = raw_code[1:] if raw_code.startswith("6") else digits[1:]
                    candidate = f"5{suffix}"
                    if candidate == raw_code:
                        pass
                    elif candidate not in existing_codes:
                        existing_codes.discard(raw_code)
                        existing_codes.add(candidate)
                        target_code = candidate
                    else:
                        conflicts += 1
                        self.stdout.write(
                            self.style.WARNING(
                                f"Conflict skipped for id={acc.id} ({raw_code} -> {candidate} already exists)"
                            )
                        )

                if target_code != raw_code or acc.expense_category != target_category:
                    changed += 1
                    self.stdout.write(
                        f"[{'DRY-RUN' if dry_run else 'APPLY'}] id={acc.id}: "
                        f"{raw_code} -> {target_code} | category={target_category}"
                    )
                    if not dry_run:
                        acc.code = target_code
                        acc.expense_category = target_category
                        acc.save(update_fields=["code", "expense_category"])

            if dry_run:
                transaction.set_rollback(True)

        self.stdout.write(
            self.style.SUCCESS(
                f"Done. Changed: {changed}, Conflicts skipped: {conflicts}, Dry-run: {dry_run}"
            )
        )