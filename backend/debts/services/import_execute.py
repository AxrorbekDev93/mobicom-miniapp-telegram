from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone

from customers.models import Customer
from stores.models import Store

from debts.models import DebtAuditLog, DebtImportBatch, DebtLedgerEntry


@dataclass
class ExecuteImportResult:
    created_count: int
    skipped_count: int
    errors: list[str]


class DebtImportExecuteService:
    def __init__(self, batch: DebtImportBatch, user=None):
        self.batch = batch
        self.user = user

    def _parse_decimal(self, value: Any) -> Decimal:
        return Decimal(str(value))

    def _build_entry_payload(self, item: dict) -> dict:
        normalized = item.get("normalized", {})

        sap_id = normalized["sap_id"]
        store_code = normalized["store_code"]

        customer = Customer.objects.get(sap_id=sap_id)
        store = Store.objects.get(store_code=store_code)

        due_date = normalized.get("due_date") or None
        debt_days = int(normalized.get("debt_days") or 0)

        payload = {
            "external_debt_id": normalized["external_debt_id"],
            "customer": customer,
            "sap_id": sap_id,
            "store": store,
            "tx_type": (
                DebtLedgerEntry.TX_TYPE_DEBT
                if self.batch.import_type == DebtImportBatch.IMPORT_TYPE_DEBT
                else DebtLedgerEntry.TX_TYPE_PAYMENT
            ),
            "amount_usd": self._parse_decimal(normalized["amount_usd"]),
            "tx_date": normalized["tx_date"],
            "due_date": due_date,
            "debt_days": debt_days,
            "note": normalized.get("note", ""),
            "source": DebtLedgerEntry.SOURCE_EXCEL,
            "status": DebtLedgerEntry.STATUS_PENDING_CUSTOMER,
            "import_batch": self.batch,
            "created_by": self.user,
            "updated_by": self.user,
        }
        return payload

    @transaction.atomic
    def execute(self) -> ExecuteImportResult:
        preview = self.batch.preview_json or {}
        valid_items = preview.get("valid_items", [])

        errors: list[str] = []
        created_count = 0
        skipped_count = 0
        affected_customers = set()

        if self.batch.status != DebtImportBatch.STATUS_PREVIEWED:
            return ExecuteImportResult(
                created_count=0,
                skipped_count=0,
                errors=[f"Batch status previewed emas: {self.batch.status}"],
            )

        if self.batch.imported_rows > 0:
            return ExecuteImportResult(
                created_count=0,
                skipped_count=0,
                errors=["Bu batch allaqachon import qilingan."],
            )

        for item in valid_items:
            row_number = item.get("row_number")
            normalized = item.get("normalized", {})
            external_debt_id = normalized.get("external_debt_id")

            if not external_debt_id:
                errors.append(f"Row {row_number}: external_debt_id topilmadi.")
                continue

            if (
                self.batch.import_type == DebtImportBatch.IMPORT_TYPE_DEBT
                and DebtLedgerEntry.objects.filter(external_debt_id=external_debt_id).exists()
            ):
                skipped_count += 1
                continue

            try:
                payload = self._build_entry_payload(item)

                # Payment shu debt ID bo‘yicha kelsa, unique constraint urmasligi uchun
                # payment transaction ID alohida saqlanadi.
                if self.batch.import_type == DebtImportBatch.IMPORT_TYPE_PAYMENT:
                    original_debt_id = payload.get("external_debt_id")
                    debt_marker = f"debt_id={original_debt_id}"

                    existing_payment = DebtLedgerEntry.objects.filter(
                        tx_type=DebtLedgerEntry.TX_TYPE_PAYMENT,
                        sap_id=payload["sap_id"],
                        store=payload["store"],
                        amount_usd=payload["amount_usd"],
                        tx_date=payload["tx_date"],
                        note__contains=debt_marker,
                    ).exists()

                    if existing_payment:
                        skipped_count += 1
                        continue

                    payload["note"] = (payload.get("note") or "") + f" | {debt_marker}"
                    base_payment_id = f"{original_debt_id}-PAY-{self.batch.id}-{row_number}"
                    payment_id = base_payment_id
                    n = 1
                    while DebtLedgerEntry.objects.filter(external_debt_id=payment_id).exists():
                        n += 1
                        payment_id = f"{base_payment_id}-{n}"
                    payload["external_debt_id"] = payment_id
                else:
                    if DebtLedgerEntry.objects.filter(external_debt_id=payload.get("external_debt_id")).exists():
                        skipped_count += 1
                        continue

                entry = DebtLedgerEntry.objects.create(**payload)
                affected_customers.add(entry.customer_id)

                DebtAuditLog.objects.create(
                    ledger_entry=entry,
                    action_type=DebtAuditLog.ACTION_IMPORTED,
                    old_data={},
                    new_data={
                        "external_debt_id": entry.external_debt_id,
                        "sap_id": entry.sap_id,
                        "store_id": entry.store_id,
                        "tx_type": entry.tx_type,
                        "amount_usd": str(entry.amount_usd),
                        "tx_date": str(entry.tx_date),
                        "due_date": str(entry.due_date) if entry.due_date else "",
                        "debt_days": entry.debt_days,
                        "note": entry.note or "",
                        "source": entry.source,
                        "status": entry.status,
                        "batch_id": self.batch.id,
                    },
                    performed_by=self.user,
                )
                created_count += 1

            except Customer.DoesNotExist:
                errors.append(f"Row {row_number}: sap_id bo'yicha mijoz topilmadi.")
            except Store.DoesNotExist:
                errors.append(f"Row {row_number}: store_code bo'yicha do'kon topilmadi.")
            except Exception as exc:
                errors.append(f"Row {row_number}: {exc}")

        self.batch.imported_rows = created_count
        self.batch.completed_at = timezone.now()
        self.batch.result_log = {
            "created_count": created_count,
            "skipped_count": skipped_count,
            "errors": errors,
        }

        if errors:
            self.batch.status = DebtImportBatch.STATUS_FAILED
        else:
            self.batch.status = DebtImportBatch.STATUS_COMPLETED

        self.batch.save(update_fields=["imported_rows", "completed_at", "result_log", "status"])

        return ExecuteImportResult(
            created_count=created_count,
            skipped_count=skipped_count,
            errors=errors,
        )
