// Progressive enhancement: reveal copy buttons only where the Clipboard API exists.
for (const btn of document.querySelectorAll('[data-copy]')) {
  if (!navigator.clipboard) continue;
  btn.hidden = false;
  btn.addEventListener('click', async () => {
    const text = document.querySelector(btn.dataset.copy).textContent;
    try {
      await navigator.clipboard.writeText(text);
      btn.textContent = 'Copied';
    } catch {
      btn.textContent = 'Copy failed';
    }
    setTimeout(() => { btn.textContent = 'Copy'; }, 1600);
  });
}
