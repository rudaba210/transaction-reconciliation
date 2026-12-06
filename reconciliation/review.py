from django import forms
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import F
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .models import ReviewDecision, Run


class ResolutionForm(forms.Form):
    note = forms.CharField(
        label="Resolution note", max_length=1000,
        widget=forms.Textarea(attrs={"rows": 4}),
    )
    candidate = forms.TypedChoiceField(
        label="Decision", coerce=int, empty_value=None, required=False,
    )

    def __init__(self, *args, choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["candidate"].choices = [("", "Resolve with note only"), *choices]


def match_choices(run, finding_index, candidates):
    if not candidates:
        return []
    target_status = {
        "Missing from ledger": "Missing from provider",
        "Missing from provider": "Missing from ledger",
    }.get(run.findings[finding_index]["status"])
    indexes = {
        (finding["reference"], finding["currency"]): index
        for index, finding in enumerate(run.findings) if finding["status"] == target_status
    }
    choices = []
    for candidate in candidates["items"]:
        target = indexes.get((candidate["reference"], candidate["currency"]))
        if target is not None:
            label = f'Confirm match with {candidate["reference"]} (row {candidate["row"]})'
            choices.append((target, label))
    return choices


@transaction.atomic
def save_resolution(run, finding_index, candidate, reviewer, note):
    # Lock the run before checking availability. UPDATE also acquires the
    # SQLite write lock, where SELECT FOR UPDATE has no effect.
    Run.objects.filter(pk=run.pk).update(created_at=F("created_at"))
    decisions = run.decisions
    if decisions.filter(finding_index=finding_index).exists():
        return True
    if candidate is not None and decisions.filter(finding_index=candidate).exists():
        return False

    decisions.create(
        finding_index=finding_index, reviewer_name=reviewer, note=note,
        matched_finding_index=candidate,
    )
    if candidate is not None:
        decisions.create(
            finding_index=candidate, reviewer_name=reviewer, note=note,
            matched_finding_index=finding_index,
        )
    return True


@login_required
@require_http_methods(["GET", "POST"])
def detail(request, run_id, finding_index):
    run = get_object_or_404(Run, pk=run_id)
    if finding_index >= len(run.findings):
        raise Http404("Exception not found.")
    finding = run.findings[finding_index]
    if finding["status"] == "Matched":
        raise Http404("Exception not found.")

    decisions = {decision.finding_index: decision for decision in run.decisions.all()}
    decision = decisions.get(finding_index)
    can_resolve = request.user.has_perm("reconciliation.add_reviewdecision")
    candidates = (run.analysis or {}).get("suggestions", {}).get(str(finding_index))
    choices = [(index, label) for index, label in match_choices(run, finding_index, candidates)
               if index not in decisions]
    form = ResolutionForm(choices=choices)
    if request.method == "POST":
        if not can_resolve:
            return HttpResponseForbidden("Reviewer permission is required.")
        if decision:
            return redirect("exception-detail", run_id=run.pk, finding_index=finding_index)
        form = ResolutionForm(request.POST, choices=choices)
        if form.is_valid():
            saved = save_resolution(run, finding_index, form.cleaned_data["candidate"],
                                    request.user.get_username(), form.cleaned_data["note"])
            if saved:
                return redirect("exception-detail", run_id=run.pk, finding_index=finding_index)
            form.add_error("candidate", "That candidate was resolved. Reload to see the latest choices.")

    partner = None
    if decision and decision.matched_finding_index is not None:
        partner = run.findings[decision.matched_finding_index]
    return render(request, "exception_detail.html", {
        "finding": finding,
        "candidates": candidates,
        "decision": decision,
        "partner": partner,
        "can_resolve": can_resolve,
        "form": form,
        "run": run,
    })
