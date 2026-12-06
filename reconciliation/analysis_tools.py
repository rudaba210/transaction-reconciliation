from collections import defaultdict
from decimal import Decimal


def analyse(ledger, provider, findings):
    totals = defaultdict(lambda: [Decimal("0"), Decimal("0")])
    indexes = [{}, {}]
    by_side = [defaultdict(list), defaultdict(list)]
    for side, entries in enumerate((ledger, provider)):
        for entry in entries:
            totals[entry.currency][side] += entry.amount
            by_side[side][entry.reference, entry.currency].append(entry)

    missing = ("Missing from provider", "Missing from ledger")
    for finding in findings:
        if finding["status"] in missing:
            side = missing.index(finding["status"])
            entry, = by_side[side][finding["reference"], finding["currency"]]
            key = (entry.currency, entry.amount, entry.date.toordinal())
            indexes[side].setdefault(key, []).append(entry)

    suggestions = {}
    for index, finding in enumerate(findings):
        if finding["status"] not in missing:
            continue
        side = missing.index(finding["status"])
        entry, = by_side[side][finding["reference"], finding["currency"]]
        candidates = []
        for offset in (0, -1, 1):
            key = (entry.currency, entry.amount, entry.date.toordinal() + offset)
            candidates.extend(indexes[1 - side].get(key, ()))

        if candidates:
            suggestions[str(index)] = {
                "count": len(candidates),
                "items": [{
                    "reference": candidate.reference,
                    "date": candidate.date.isoformat(),
                    "row": candidate.row,
                    "amount": format(candidate.amount, "f"),
                    "currency": candidate.currency,
                } for candidate in candidates[:5]],
            }

    return {
        "currency_totals": [{
            "currency": currency,
            "ledger": format(left, "f"),
            "provider": format(right, "f"),
            "difference": format(left - right, "f"),
        } for currency, (left, right) in sorted(totals.items())],
        "suggestions": suggestions,
    }


def compare_runs(baseline, current):
    def exceptions(run):
        return {
            (entry["reference"], entry["currency"]): (
                entry["status"],
                sorted(value.rsplit(" (row ", 1)[0] for value in entry["ledger"]),
                sorted(value.rsplit(" (row ", 1)[0] for value in entry["provider"]),
            )
            for entry in run.findings if entry["status"] != "Matched"
        }

    before, after = exceptions(baseline), exceptions(current)
    matched_now = {
        (entry["reference"], entry["currency"])
        for entry in current.findings if entry["status"] == "Matched"
    }
    rows = []
    for reference, currency in sorted(before.keys() | after.keys()):
        key = (reference, currency)
        old, new = before.get(key), after.get(key)
        if old and new:
            change = "Still flagged" if old == new else "Changed discrepancy"
        elif new:
            change = "New exception"
        else:
            change = "Now matched" if key in matched_now else "Absent from corrected files"
        rows.append({
            "reference": reference,
            "currency": currency,
            "before": old[0] if old else None,
            "after": new[0] if new else None,
            "change": change,
        })
    return rows
