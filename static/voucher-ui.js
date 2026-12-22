const body = document.body;
const csrfToken = body.dataset.csrfToken;
const form = document.querySelector('#check-form');
const input = document.querySelector('#voucher-input');
const resultSection = document.querySelector('#result-section');
const emptyState = document.querySelector('#empty-state');
const dialog = document.querySelector('#confirm-dialog');
const confirmCopy = document.querySelector('#confirm-copy');
const cancelKick = document.querySelector('#cancel-kick');
const confirmKick = document.querySelector('#confirm-kick');
const toast = document.querySelector('#toast');
let selectedVoucher = '';
let toastTimer;

const statusCopy = {
  active: 'Voucher sedang aktif dan memiliki sesi hotspot.',
  offline_valid: 'Voucher sudah pernah dipakai, tetapi saat ini offline.',
  offline_unused: 'Voucher belum pernah digunakan untuk login.',
  expired: 'Masa berlaku voucher sudah berakhir.',
  not_found: 'Voucher tidak ditemukan di RouterOS.',
};

function escapeHtml(value) {
  return String(value ?? '-').replace(/[&<>'"]/g, (character) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;',
  }[character]));
}

function showToast(message) {
  toast.textContent = message;
  toast.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove('show'), 3500);
}

function detail(label, value) {
  return `<div class="detail-item"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`;
}

function renderResult(data) {
  emptyState.classList.add('hidden');
  resultSection.classList.remove('hidden');
  const kickButton = data.can_kick ? '<button class="button danger" id="kick-button">Putuskan Sesi</button>' : '';
  resultSection.innerHTML = `
    <article class="result-card">
      <div class="result-header">
        <p class="result-id">Voucher ${escapeHtml(data.voucher)}</p>
        <span class="status-badge status-${escapeHtml(data.status)}">${escapeHtml(data.status_label || data.status)}</span>
      </div>
      <div class="detail-grid">
        ${detail('Profil', data.profile)}
        ${detail('Waktu aktif', data.uptime)}
        ${detail('Upload', data.data_in)}
        ${detail('Download', data.data_out)}
        ${detail('Alamat IP', data.ip)}
        ${detail('Alamat MAC', data.mac)}
        ${detail('Mulai aktif', data.active_at)}
        ${detail('Masa berlaku', data.expired)}
      </div>
      <div class="result-footer">
        <p class="result-message">${escapeHtml(statusCopy[data.status] || 'Data voucher diterima.')}</p>
        ${kickButton}
      </div>
    </article>`;
  document.querySelector('#kick-button')?.addEventListener('click', () => openKick(data.voucher));
}

function openKick(voucher) {
  selectedVoucher = voucher;
  confirmCopy.textContent = `Sesi ${voucher} akan diputus dari RouterOS.`;
  dialog.showModal();
}

async function checkVoucher(voucher) {
  const button = form.querySelector('button');
  button.disabled = true;
  button.textContent = 'Memuat...';
  try {
    const response = await fetch('/api/vouchers/check', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({voucher}),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.message || 'Gagal mengecek voucher.');
    renderResult(data);
  } catch (error) {
    showToast(error.message);
  } finally {
    button.disabled = false;
    button.textContent = 'Cek Voucher';
  }
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  checkVoucher(input.value.trim());
});

cancelKick.addEventListener('click', () => dialog.close());
confirmKick.addEventListener('click', async () => {
  confirmKick.disabled = true;
  confirmKick.textContent = 'Memuat...';
  try {
    const response = await fetch(`/api/vouchers/${encodeURIComponent(selectedVoucher)}/kick`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken},
      body: JSON.stringify({confirm: true}),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.message || 'Gagal memutus sesi.');
    dialog.close();
    showToast(data.status === 'ok' ? 'Sesi berhasil diputuskan.' : 'Sesi sudah tidak ditemukan.');
    await checkVoucher(selectedVoucher);
  } catch (error) {
    showToast(error.message);
  } finally {
    confirmKick.disabled = false;
    confirmKick.textContent = 'Ya, putuskan sesi';
  }
});
