const filters = document.querySelector("#results-filters");

if (filters) {
  const query = filters.querySelector("#reference-query");
  const status = filters.querySelector("#status-filter");
  const currency = filters.querySelector("#currency-filter");
  const sort = filters.querySelector("#sort-order");
  const clear = filters.querySelector("#clear-filters");
  const count = filters.querySelector("#visible-count");
  const rows = Array.from(document.querySelectorAll("tr[data-reference]"));
  const resultBody = document.querySelector("tr[data-reference]")?.parentElement;
  const empty = document.querySelector("#empty-results");

  for (const code of [...new Set(rows.map(row => row.dataset.currency))].sort()) {
    currency.add(new Option(code, code));
  }

  function updateResults() {
    const term = query.value.trim().toLowerCase();
    const selected = status.value;
    let visible = 0;

    for (const row of rows) {
      const matchesReference = row.dataset.reference.toLowerCase().includes(term);
      const matchesStatus = !selected || row.dataset.status === selected ||
        row.dataset.reviewState === selected ||
        (selected === "exceptions" && Boolean(row.dataset.reviewState));
      const matchesCurrency = !currency.value || row.dataset.currency === currency.value;
      row.hidden = !(matchesReference && matchesStatus && matchesCurrency);
      if (!row.hidden) visible += 1;
    }

    count.textContent = `${visible} of ${rows.length} shown`;
    empty.hidden = visible !== 0;
  }

  function sortResults() {
    if (!resultBody) return;
    const ordered = sort.value === "variance" ? [...rows].sort((left, right) => {
      const a = left.dataset.variance;
      const b = right.dataset.variance;
      if (!a || !b) return Number(Boolean(b)) - Number(Boolean(a));
      const byCurrency = left.dataset.currency.localeCompare(right.dataset.currency);
      if (byCurrency) return byCurrency;
      const leftAmount = BigInt(a);
      const rightAmount = BigInt(b);
      return leftAmount > rightAmount ? -1 : Number(leftAmount < rightAmount);
    }) : rows;
    resultBody.append(...ordered);
  }

  sort.addEventListener("change", sortResults);
  query.addEventListener("input", updateResults);
  status.addEventListener("change", updateResults);
  currency.addEventListener("change", updateResults);
  for (const button of document.querySelectorAll("[data-filter-currency]")) {
    button.addEventListener("click", () => {
      query.value = "";
      status.value = "";
      currency.value = button.dataset.filterCurrency;
      updateResults();
      currency.focus();
    });
    button.hidden = false;
  }
  clear.addEventListener("click", () => {
    query.value = "";
    status.value = "";
    currency.value = "";
    sort.value = "";
    sortResults();
    updateResults();
    query.focus();
  });
  filters.hidden = false;
  updateResults();
}
