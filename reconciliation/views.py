import csv
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_http_methods

from .analysis_tools import analyse, compare_runs
from .matching import InvalidRows, MAX_BYTES, inspect_csv, read_csv, reconcile
from .models import Run


class UploadForm(forms.Form):
    ledger = forms.FileField(label="Internal ledger")
    provider = forms.FileField(label="Payment provider")


def sample_bytes(source):
    return (Path(__file__).parent / "samples" / f"{source}.csv").read_bytes()


def save_run(payloads, entries):
    run, _ = Run.objects.get_or_create(
        ledger_hash=sha256(payloads["ledger"]).hexdigest(),
        provider_hash=sha256(payloads["provider"]).hexdigest(),
        defaults={"findings": lambda: reconcile(entries["ledger"], entries["provider"])},
    )
    # Existing runs keep their original findings and decisions. Re-uploading
    # the same source pair can populate analysis for runs from older versions.
    if run.analysis is None:
        run.analysis = analyse(entries["ledger"], entries["provider"], run.findings)
        Run.objects.filter(pk=run.pk, analysis__isnull=True).update(analysis=run.analysis)
    return run


def sample_run(provider="provider"):
    payloads = {"ledger": sample_bytes("ledger"), "provider": sample_bytes(provider)}
    return save_run(payloads, {key: read_csv(value) for key, value in payloads.items()})


@require_http_methods(["GET", "POST"])
def dashboard(request):
    action = request.POST.get("action") if request.method == "POST" else None
    if action == "sample":
        return render_dashboard(request, UploadForm(), sample_run())
    if action == "corrected-sample":
        baseline = sample_run()
        corrected = sample_run("provider-corrected")
        return render_dashboard(request, UploadForm(), corrected, baseline=baseline)

    upload = request.method == "POST"
    form = UploadForm(request.POST, request.FILES) if upload else UploadForm()
    run = None
    if upload and form.is_valid():
        payloads, entries = {}, {}
        for source in ("ledger", "provider"):
            data = form.cleaned_data[source].read(MAX_BYTES + 1)
            try:
                entries[source] = read_csv(data)
                payloads[source] = data
            except ValueError as error:
                form.add_error(source, str(error))

        if not form.errors:
            run = save_run(payloads, entries)
    return render_dashboard(request, form, run)


@login_required
@require_http_methods(["GET"])
def run_results(request, run_id):
    run = get_object_or_404(Run, pk=run_id)
    baseline = None
    baseline_query = request.GET.get("baseline", "")
    if baseline_query:
        baseline_id = parse_run_id(baseline_query)
        if baseline_id is None:
            raise Http404("Run not found.")
        baseline = get_object_or_404(Run, pk=baseline_id)
    return render_dashboard(request, UploadForm(), run, baseline)


def parse_run_id(value):
    if value.isascii() and value.isdecimal() and len(value) <= 19:
        number = int(value)
        if 0 < number <= 2**63 - 1:
            return number
    return None


@login_required
@require_http_methods(["GET"])
def run_history(request):
    runs = Run.objects.order_by("-created_at", "-pk")
    run_query = request.GET.get("run", "").strip()
    date_query = request.GET.get("date", "").strip()
    if run_query:
        run_id = parse_run_id(run_query)
        runs = runs.filter(pk=run_id) if run_id is not None else runs.none()
    if date_query:
        try:
            runs = runs.filter(created_at__date=date.fromisoformat(date_query))
        except ValueError:
            runs = runs.none()
    return render(request, "run_history.html", {
        "page": Paginator(runs, 20).get_page(request.GET.get("page")),
        "run_query": run_query,
        "date_query": date_query,
    })


@require_http_methods(["GET"])
def download_sample(request, source):
    if source not in ("ledger", "provider", "provider-corrected"):
        raise Http404("Sample file not found.")
    path = Path(__file__).parent / "samples" / f"{source}.csv"
    return FileResponse(path.open("rb"), as_attachment=True, filename=f"sample-{source}.csv",
                        content_type="text/csv; charset=utf-8")


@require_http_methods(["POST"])
def preview_uploads(request):
    results = {}
    for source in ("ledger", "provider"):
        upload = request.FILES.get(source)
        if upload is None:
            results[source] = {"errors": ["Select a CSV file."]}
            continue
        data = upload.read(MAX_BYTES + 1)
        try:
            columns, entries = inspect_csv(data)
            results[source] = {"name": upload.name, "columns": columns, "count": len(entries)}
        except InvalidRows as error:
            results[source] = {"name": upload.name, "errors": error.errors}
        except ValueError as error:
            results[source] = {"name": upload.name, "errors": [str(error)]}
    return JsonResponse(results)

@login_required
@require_http_methods(["GET"])
def export_exceptions(request, run_id):
    run = get_object_or_404(Run, pk=run_id)
    resolved = set(run.decisions.values_list("finding_index", flat=True))
    response = csv_response(f"reconciliation-{run.pk}-exceptions.csv")
    writer = csv.writer(response)
    writer.writerow(["Reference", "Currency", "Ledger", "Provider", "Result", "Review status"])
    for index, item in enumerate(run.findings):
        if item["status"] == "Matched":
            continue
        reference = safe_reference(item["reference"])
        writer.writerow([
            reference, item["currency"], "; ".join(item["ledger"]),
            "; ".join(item["provider"]), item["status"],
            "Resolved" if index in resolved else "Open",
        ])
    return response


def safe_reference(reference):
    if reference.startswith(("\t", "\r", "\n")) or reference.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + reference
    return reference


def csv_response(filename):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "private, no-store"
    response.write("\ufeff")
    return response


@login_required
@require_http_methods(["GET"])
def export_comparison(request, run_id, baseline_id):
    run = get_object_or_404(Run, pk=run_id)
    baseline = get_object_or_404(Run, pk=baseline_id)
    response = csv_response(f"reconciliation-{baseline.pk}-to-{run.pk}.csv")
    writer = csv.writer(response)
    writer.writerow(["Reference", "Currency", "Baseline result", "Current result", "Change"])
    for item in compare_runs(baseline, run):
        writer.writerow([safe_reference(item["reference"]), item["currency"],
                         item["before"], item["after"], item["change"]])
    return response


def amount_variance(finding):
    ledger = Decimal(finding["ledger"][0].rsplit(" (row ", 1)[0])
    provider = Decimal(finding["provider"][0].rsplit(" (row ", 1)[0])
    return ledger - provider


def render_dashboard(request, form, run, baseline=None):
    findings = []
    resolved = set()
    if run:
        resolved = set(run.decisions.values_list("finding_index", flat=True))
        findings = [
            {**item, "index": index, "resolved": index in resolved}
            for index, item in enumerate(run.findings)
        ]
    analysis = (run.analysis or {}) if run else {}
    suggestions = analysis.get("suggestions", {})
    for finding in findings:
        finding["candidates"] = suggestions.get(str(finding["index"]))
        if finding["status"] == "Amount mismatch":
            variance = amount_variance(finding)
            finding["variance"] = format(variance, "f")
            finding["variance_order"] = str(int(abs(variance) * 10000))

    matched = sum(item["status"] == "Matched" for item in run.findings) if run else 0
    exceptions = len(findings) - matched
    return render(request, "dashboard.html", {
        "form": form,
        "baseline": baseline,
        "changes": compare_runs(baseline, run) if baseline and run else None,
        "currency_totals": analysis.get("currency_totals", []),
        "run": run,
        "findings": findings,
        "matched": matched,
        "open_exceptions": exceptions - len(resolved),
        "resolved_exceptions": len(resolved),
    })
