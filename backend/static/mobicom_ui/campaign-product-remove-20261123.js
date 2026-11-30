/* Remove only the selected campaign membership. Keep other form edits intact. */
(() => {
  'use strict';
  const style = document.createElement('style');
  style.textContent = '.campaign-product-remove{border:1px solid #fecdd3;border-radius:8px;background:#fff1f2;color:#be123c;cursor:pointer;font:inherit;font-size:12px;font-weight:600;padding:9px 13px;white-space:nowrap}.campaign-product-remove:disabled{cursor:wait;opacity:.6}.campaign-product-removal-status{margin:12px;padding:12px 15px;border-radius:8px;background:#eaf7f0;color:#17654c;font-size:13px}.campaign-product-removal-status.is-error{background:#fff1f2;color:#be123c}';
  document.head.appendChild(style);

  document.addEventListener('click', async event => {
    const button = event.target.closest('[data-campaign-remove-url]');
    if (!button || button.disabled) return;
    event.preventDefault();
    const row = button.closest('tr.form-row');
    const group = button.closest('.inline-group');
    const form = button.closest('form');
    const checkbox = row?.querySelector('input[name$="-DELETE"]');
    const csrf = form?.querySelector('[name="csrfmiddlewaretoken"]')?.value;
    if (!checkbox || !csrf || !group) return;
    if (!window.confirm(button.dataset.campaignRemoveLabel + ' mahsulotini shu aksiyadan olib tashlaysizmi?')) return;

    let status = group.querySelector('.campaign-product-removal-status');
    if (!status) {
      status = document.createElement('p');
      status.className = 'campaign-product-removal-status';
      status.setAttribute('role', 'status');
      group.prepend(status);
    }
    status.hidden = true;
    status.classList.remove('is-error');
    const originalText = button.textContent;
    button.disabled = true;
    button.textContent = 'Olib tashlanmoqda…';
    try {
      const response = await fetch(button.dataset.campaignRemoveUrl, {
        method: 'POST', credentials: 'same-origin',
        headers: {'X-CSRFToken': csrf, 'Accept': 'application/json'},
      });
      if (!response.ok || !(await response.json()).removed) throw new Error('Removal failed');
      // Keep the original form index and DELETE value for a later parent save.
      // Removing or renumbering controls would lose unsaved edits in other rows.
      checkbox.checked = true;
      checkbox.dispatchEvent(new Event('change', {bubbles: true}));
      const container = row.closest('tbody') || row;
      container.hidden = true;
      container.style.setProperty('display', 'none', 'important');
      status.textContent = 'Mahsulot aksiyadan olib tashlandi. Katalogdagi mahsulot saqlanadi.';
      status.hidden = false;
    } catch {
      button.disabled = false;
      button.textContent = originalText;
      status.classList.add('is-error');
      status.textContent = 'Olib tashlash bajarilmadi. Sahifani yangilab, qayta urinib ko‘ring.';
      status.hidden = false;
    }
  });
})();
