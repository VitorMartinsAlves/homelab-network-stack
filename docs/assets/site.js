document.querySelectorAll("[data-copy]").forEach(button => {
  if (!navigator.clipboard || !window.isSecureContext) return;
  button.hidden = false;
  button.addEventListener("click", async () => {
    const source = document.getElementById(button.dataset.copy);
    if (!source) return;
    try { await navigator.clipboard.writeText(source.textContent); button.textContent = "Copied"; }
    catch { button.textContent = "Select and copy manually"; }
    setTimeout(() => { button.textContent = "Copy commands"; }, 2200);
  });
});