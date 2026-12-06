from django.db import models


class Run(models.Model):
    ledger_hash = models.CharField(max_length=64)
    provider_hash = models.CharField(max_length=64)
    findings = models.JSONField()
    analysis = models.JSONField(null=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["ledger_hash", "provider_hash"], name="unique_import_pair"
            )
        ]


class ReviewDecision(models.Model):
    run = models.ForeignKey(Run, related_name="decisions", on_delete=models.CASCADE)
    finding_index = models.PositiveIntegerField()
    matched_finding_index = models.PositiveIntegerField(null=True, editable=False)
    reviewer_name = models.CharField(max_length=150)
    note = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["run", "finding_index"], name="one_resolution_per_finding"
            )
        ]
