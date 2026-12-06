import csv
import io
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

FIELDS = {"reference", "date", "amount", "currency"}
MAX_BYTES = 256 * 1024
MAX_ROWS = 1000


@dataclass(frozen=True)
class Entry:
    row: int
    reference: str
    date: date
    amount: Decimal
    currency: str


class InvalidRows(ValueError):
    def __init__(self, errors):
        self.errors = errors
        message = " ".join(errors[:8])
        if len(errors) > 8:
            message += f" {len(errors) - 8} more rows have errors."
        super().__init__(message)


def read_csv(data):
    _, entries = inspect_csv(data)
    return entries


def inspect_csv(data):
    if len(data) > MAX_BYTES:
        raise ValueError("File exceeds 256 KB.")
    try:
        stream = io.StringIO(data.decode("utf-8-sig"), newline="")
    except UnicodeDecodeError as error:
        raise ValueError("Save the CSV as UTF-8 and upload it again.") from error

    reader = csv.reader(stream, strict=True)
    entries, errors = [], []
    try:
        header = next(reader, [])
        if len(header) != len(FIELDS) or set(header) != FIELDS:
            raise ValueError("Expected columns: reference, date, amount, currency.")
        for values in reader:
            if not values:
                continue
            if len(entries) + len(errors) >= MAX_ROWS:
                raise ValueError("File exceeds 1,000 transaction rows.")
            try:
                row = dict(zip(header, values, strict=True))
                reference = row["reference"].strip()
                currency = row["currency"].strip().upper()
                raw_date = row["date"].strip()
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date):
                    raise ValueError("Use YYYY-MM-DD for the date.")
                transaction_date = date.fromisoformat(raw_date)
                if not 1 <= len(reference) <= 80 or not re.fullmatch(r"[A-Z]{3}", currency):
                    raise ValueError("Enter a reference and a three-letter currency code.")
                raw_amount = row["amount"].strip()
                if not re.fullmatch(r"-?[0-9]{1,12}(\.[0-9]{1,4})?", raw_amount):
                    raise ValueError("Enter a decimal amount with up to four fractional digits.")
                entries.append(Entry(reader.line_num, reference, transaction_date,
                                     Decimal(raw_amount), currency))
            except (ValueError, InvalidOperation) as error:
                errors.append(f"Row {reader.line_num}: {error}")
    except csv.Error as error:
        raise ValueError(f"Row {reader.line_num}: invalid CSV syntax.") from error

    if errors:
        raise InvalidRows(errors)
    if not entries:
        raise ValueError("Include at least one transaction.")
    return header, entries


def reconcile(ledger, provider):
    groups = defaultdict(lambda: ([], []))
    for side, entries in enumerate((ledger, provider)):
        for entry in entries:
            groups[entry.reference, entry.currency][side].append(entry)

    results = []
    for (reference, currency), (left, right) in sorted(groups.items()):
        if len(left) > 1 or len(right) > 1:
            status = "Duplicate reference"
        elif not right:
            status = "Missing from provider"
        elif not left:
            status = "Missing from ledger"
        elif left[0].amount == right[0].amount:
            status = "Matched"
        else:
            status = "Amount mismatch"
        results.append({
            "reference": reference,
            "currency": currency,
            "ledger": [f"{entry.amount:f} (row {entry.row})" for entry in left],
            "provider": [f"{entry.amount:f} (row {entry.row})" for entry in right],
            "status": status,
        })
    return results
