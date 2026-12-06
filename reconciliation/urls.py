from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from . import review, views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("accounts/login/", LoginView.as_view(), name="login"),
    path("accounts/logout/", LogoutView.as_view(), name="logout"),
    path("preview/", views.preview_uploads, name="preview-uploads"),
    path("runs/", views.run_history, name="run-history"),
    path("samples/<str:source>/", views.download_sample, name="download-sample"),
    path("runs/<int:run_id>/exceptions.csv", views.export_exceptions, name="export-exceptions"),
    path("runs/<int:run_id>/compare/<int:baseline_id>.csv",
         views.export_comparison, name="export-comparison"),
    path("runs/<int:run_id>/", views.run_results, name="run-results"),
    path("runs/<int:run_id>/exceptions/<int:finding_index>/",
         review.detail, name="exception-detail"),
]
