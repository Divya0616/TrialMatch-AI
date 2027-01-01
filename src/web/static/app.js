// Small extras. Every page also works with JavaScript turned off.

// Show that a search is running, because the registry can take a few seconds.
document.querySelectorAll("form[data-loading]").forEach((form) => {
  const button = form.querySelector("button");
  const label = button.textContent;
  form.addEventListener("submit", () => {
    button.textContent = form.dataset.loading;
    button.disabled = true;
  });
  // Restore the button when the page is shown again with the Back button.
  window.addEventListener("pageshow", () => {
    button.textContent = label;
    button.disabled = false;
  });
});

// Deleting needs a second click on the same button.
document.querySelectorAll("button[data-confirm]").forEach((button) => {
  const label = button.textContent;
  let ready = false;
  button.addEventListener("click", (event) => {
    if (ready) return;
    event.preventDefault();
    ready = true;
    button.textContent = button.dataset.confirm;
  });
  button.addEventListener("blur", () => {
    ready = false;
    button.textContent = label;
  });
});

// Comparison page: show one kind of result at a time.
const filters = document.querySelector(".filters");
if (filters) {
  filters.hidden = false;
  filters.addEventListener("click", (event) => {
    const chosen = event.target.closest("button");
    if (!chosen) return;
    filters.querySelectorAll("button").forEach((button) => {
      button.setAttribute("aria-pressed", String(button === chosen));
    });
    document.querySelectorAll("[data-outcome]").forEach((section) => {
      const wanted = chosen.dataset.filter;
      section.hidden = wanted !== "all" && section.dataset.outcome !== wanted;
    });
  });
}
