const uploadForm = document.querySelector("#upload-form");

if (uploadForm) {
  const previewButton = document.querySelector("#preview-button");
  const preview = document.querySelector("#preview-results");
  const download = document.querySelector("#download-validation-errors");
  const messages = document.querySelector("#preview-status");
  const reportRows = document.querySelector("#preview-rows");
  const sources = { ledger: "Internal ledger", provider: "Payment provider" };
  let reportUrl;
  let pending;

  function clearPreview() {
    pending?.abort();
    preview.hidden = true;
    download.hidden = true;
    messages.textContent = "";
    reportRows.replaceChildren();
    if (reportUrl) URL.revokeObjectURL(reportUrl);
  }

  function asCsvCell(value) {
    return '"' + value.replaceAll('"', '""') + '"';
  }

  for (const input of uploadForm.querySelectorAll('input[type="file"]')) {
    input.addEventListener("change", clearPreview);
  }

  previewButton.hidden = false;
  previewButton.addEventListener("click", async () => {
    clearPreview();
    if (!uploadForm.reportValidity()) return;
    const request = new AbortController();
    pending = request;
    preview.hidden = false;
    messages.textContent = "Validating files…";

    try {
      const response = await fetch(uploadForm.dataset.previewUrl, {
        method: "POST", body: new FormData(uploadForm), signal: request.signal,
      });
      if (!response.ok) throw new Error("Preview unavailable");
      const data = await response.json();
      const errors = [];

      for (const [source, label] of Object.entries(sources)) {
        const result = data[source];
        const item = document.createElement("li");
        if (result.errors) {
          item.textContent = label + ": " + result.errors.slice(0, 4).join(" ");
          for (const error of result.errors) errors.push([label, error]);
        } else {
          item.textContent = label + " — " + result.name + " · " +
            result.count + " transaction rows · Columns: " + result.columns.join(", ");
        }
        reportRows.append(item);
      }

      messages.textContent = errors.length
        ? "Fix the validation errors before comparing the files."
        : "Both files passed validation and are ready to compare.";
      if (errors.length) {
        const lines = [["Source", "Validation error"], ...errors]
          .map(row => row.map(asCsvCell).join(","));
        reportUrl = URL.createObjectURL(new Blob(["\ufeff", lines.join("\r\n")], {
          type: "text/csv;charset=utf-8",
        }));
        download.href = reportUrl;
        download.hidden = false;
      }
    } catch (error) {
      if (error.name !== "AbortError") messages.textContent = "Preview could not load. Try again.";
    }
  });
}
