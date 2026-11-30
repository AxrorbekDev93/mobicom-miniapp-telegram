document.addEventListener("click", async function (e) {
  const btn = e.target.closest(".copy-miniapp-link");
  if (!btn) return;

  const fullUrl = btn.dataset.link;
  if (!fullUrl) return;

  try {
    await navigator.clipboard.writeText(fullUrl);
    const oldText = btn.innerText;
    btn.innerText = "✅ Nusxalandi";
    setTimeout(() => {
      btn.innerText = oldText;
    }, 1500);
  } catch (err) {
    console.error(err);
    window.prompt("Linkni qo'lda nusxalang:", fullUrl);
  }
});
