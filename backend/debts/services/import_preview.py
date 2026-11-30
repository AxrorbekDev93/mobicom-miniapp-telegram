from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

import pandas as pd
from django.utils.dateparse import parse_date

from customers.models import Customer
from stores.models import Store

from debts.models import DebtImportBatch, DebtLedgerEntry


def normalize_column_name(name: Any) -> str:
    if name is None:
        return ""
    return str(name).strip().lower().replace(" ", "_")


def normalize_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and pd.isna(value):
        return ""
    return str(value).strip()


def parse_excel_date(value: Any):
    if value is None or value == "":
        return None

    if hasattr(value, "date"):
        try:
            return value.date()
        except Exception:
            pass

    text = normalize_cell(value)
    if not text:
        return None

    parts = text.split(".")
    if len(parts) == 3:
        day, month, year = parts
        iso_text = f"{year}-{month.zfill(2)}-{day.zfill(2)}"
        parsed = parse_date(iso_text)
        if parsed:
            return parsed

    parsed = parse_date(text)
    return parsed


def parse_decimal(value: Any):
    text = normalize_cell(value).replace(",", "")
    if not text:
        return None
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


@dataclass
class PreviewRowResult:
    row_number: int
    raw: dict
    normalized: dict
    is_valid: bool
    errors: list[str]
    is_duplicate: bool = False


class DebtImportPreviewService:
    REQUIRED_COLUMNS_BY_TYPE = {
        "debt": [
            "external_debt_id",
            "sap_id",
            "store_code",
            "tx_date",
            "amount_usd",
            "due_date",
        ],
        "payment": [
            "external_debt_id",
            "sap_id",
            "store_code",
            "tx_date",
            "amount_usd",
        ],
    }

    OPTIONAL_COLUMNS = [
        "note",
        "debt_days",
    ]

    def __init__(self, batch):
        self.batch = batch
        self.import_type = batch.import_type

    def read_dataframe(self):
        self.batch.file.open("rb")
        df = pd.read_excel(self.batch.file)
        df.columns = [normalize_column_name(c) for c in df.columns]
        return df

    def preview(self):
        df = self.read_dataframe()

        required_columns = self.REQUIRED_COLUMNS_BY_TYPE[self.import_type]
        missing_columns = [c for c in required_columns if c not in df.columns]

        result = {
            "ok": False,
            "import_type": self.import_type,
            "missing_columns": missing_columns,
            "columns": list(df.columns),
            "total_rows": 0,
            "valid_rows": 0,
            "invalid_rows": 0,
            "duplicate_rows": 0,
            "valid_items": [],
            "invalid_items": [],
        }

        if missing_columns:
            return result

        preview_rows: list[PreviewRowResult] = []

        for index, row in df.iterrows():
            row_number = int(index) + 2
            raw = {col: row.get(col) for col in df.columns}
            normalized = {}
            errors: list[str] = []

            external_debt_id = normalize_cell(row.get("external_debt_id"))
            sap_id = normalize_cell(row.get("sap_id"))
            store_code = normalize_cell(row.get("store_code"))
            tx_date = parse_excel_date(row.get("tx_date"))
            amount_usd = parse_decimal(row.get("amount_usd"))
            due_date = parse_excel_date(row.get("due_date")) if "due_date" in df.columns else None
            note = normalize_cell(row.get("note")) if "note" in df.columns else ""

            normalized["external_debt_id"] = external_debt_id
            normalized["sap_id"] = sap_id
            normalized["store_code"] = store_code
            normalized["tx_date"] = str(tx_date) if tx_date else ""
            normalized["amount_usd"] = str(amount_usd) if amount_usd is not None else ""
            normalized["due_date"] = str(due_date) if due_date else ""
            normalized["note"] = note

            if not external_debt_id:
                errors.append("external_debt_id bo'sh")
            if not sap_id:
                errors.append("sap_id bo'sh")
            if not store_code:
                errors.append("store_code bo'sh")
            if not tx_date:
                errors.append("tx_date xato")
            if amount_usd is None:
                errors.append("amount_usd xato")

            debt_days = 0
            if self.import_type == "debt":
                if not due_date:
                    errors.append("due_date xato yoki bo'sh")
                elif tx_date:
                    debt_days = (due_date - tx_date).days
                    if debt_days < 0:
                        errors.append("due_date tx_date dan oldin bo'lishi mumkin emas")

                normalized["debt_days"] = str(debt_days)

            customer_exists = False
            if sap_id:
                customer_exists = Customer.objects.filter(sap_id=sap_id).exists()
                if not customer_exists:
                    errors.append("SAP ID bo'yicha mijoz topilmadi")

            store_exists = False
            if store_code:
                store_exists = Store.objects.filter(store_code=store_code).exists()
                if not store_exists:
                    errors.append("store_code bo'yicha do'kon topilmadi")

            is_duplicate = False
            if external_debt_id and self.batch.import_type == DebtImportBatch.IMPORT_TYPE_DEBT:
                is_duplicate = DebtLedgerEntry.objects.filter(external_debt_id=external_debt_id).exists()
                if is_duplicate:
                    errors.append("duplicate external_debt_id")

            preview_rows.append(
                PreviewRowResult(
                    row_number=row_number,
                    raw={k: normalize_cell(v) for k, v in raw.items()},
                    normalized=normalized,
                    is_valid=len(errors) == 0,
                    errors=errors,
                    is_duplicate=is_duplicate,
                )
            )

        valid_items = []
        invalid_items = []
        duplicate_count = 0

        for item in preview_rows:
            item_payload = {
                "row_number": item.row_number,
                "raw": item.raw,
                "normalized": item.normalized,
                "errors": item.errors,
                "is_duplicate": item.is_duplicate,
            }
            if item.is_duplicate:
                duplicate_count += 1
            if item.is_valid:
                valid_items.append(item_payload)
            else:
                invalid_items.append(item_payload)

        result.update(
            {
                "ok": len(missing_columns) == 0,
                "total_rows": len(preview_rows),
                "valid_rows": len(valid_items),
                "invalid_rows": len(invalid_items),
                "duplicate_rows": duplicate_count,
                "valid_items": valid_items,
                "invalid_items": invalid_items,
            }
        )
        return result
