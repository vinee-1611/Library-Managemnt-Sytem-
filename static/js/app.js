document.addEventListener('DOMContentLoaded', function () {
  // Auto dismiss flash messages
  document.querySelectorAll('.flash').forEach(function (flash) {
    setTimeout(function () {
      flash.style.opacity = '0';
      flash.style.transition = 'opacity 0.3s ease';
      setTimeout(function () {
        flash.remove();
      }, 300);
    }, 5000);
  });

  // Disable buttons on submit to prevent double submission
  document.querySelectorAll('form').forEach(function (form) {
    form.addEventListener('submit', function () {
      const submitBtn = form.querySelector('[type="submit"]');
      if (submitBtn && !submitBtn.dataset.noDisable) {
        setTimeout(function () {
          submitBtn.disabled = true;
          submitBtn.dataset.originalText = submitBtn.textContent;
          submitBtn.textContent = 'Processing...';
        }, 10);
      }
    });
  });

  // Barcode scanner behavior for inputs with class scanner-input
  const scannerInputs = document.querySelectorAll('.scanner-input');
  scannerInputs.forEach(function (input) {
    // Enter key typically fires after USB scanner input
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') {
        e.preventDefault();
        const form = input.closest('form');
        if (form) {
          form.dispatchEvent(new Event('submit', { cancelable: true }));
        } else {
          input.dispatchEvent(new Event('scan', { bubbles: true }));
        }
      }
    });
  });

  // Confirm dialogs for destructive actions
  document.querySelectorAll('[data-confirm]').forEach(function (el) {
    el.addEventListener('click', function (e) {
      if (!window.confirm(el.dataset.confirm)) {
        e.preventDefault();
      }
    });
  });
});

// AJAX student lookup (for issue screen)
function lookupStudent(identifier) {
  const panel = document.getElementById('student-info-panel');
  const loading = document.getElementById('student-loading');
  const url = '/admin/api/student-lookup?id=' + encodeURIComponent(identifier);
  if (loading) loading.classList.remove('hidden');
  fetch(url)
    .then(function (r) { return r.json(); })
    .then(function (data) {
      if (loading) loading.classList.add('hidden');
      if (data.found) {
        populateStudentInfo(data);
      } else {
        if (panel) {
          document.getElementById('student-no-match').classList.remove('hidden');
          panel.classList.add('hidden');
        }
      }
    })
    .catch(function () {
      if (loading) loading.classList.add('hidden');
    });
}

function populateStudentInfo(data) {
  const panel = document.getElementById('student-info-panel');
  if (!panel) return;
  panel.classList.remove('hidden');
  document.getElementById('student-no-match').classList.add('hidden');
  document.getElementById('stu-name').textContent = data.name;
  document.getElementById('stu-id').textContent = data.student_id + ' / ' + data.roll;
  document.getElementById('stu-dept').textContent = data.department +
    (data.year ? ' · ' + data.year : '') + (data.section ? ' ' + data.section : '');
  document.getElementById('stu-loans').textContent = data.active_loans;
  document.getElementById('stu-overdue').textContent = data.overdue;
  document.getElementById('stu-dues').textContent = '₹' + Number(data.outstanding).toFixed(2);
  document.getElementById('hidden-student-id').value = data.student_id;
  checkEligibility();
}

// AJAX book lookup (for issue screen)
function lookupBook(barcode) {
  const panel = document.getElementById('book-info-panel');
  const loading = document.getElementById('book-loading');
  const url = '/admin/api/book-lookup?barcode=' + encodeURIComponent(barcode);
  if (loading) loading.classList.remove('hidden');
  fetch(url)
    .then(function (r) { return r.json(); })
    .then(function (data) {
      if (loading) loading.classList.add('hidden');
      if (data.found) {
        populateBookInfo(data);
      } else {
        if (panel) {
          document.getElementById('book-no-match').classList.remove('hidden');
          panel.classList.add('hidden');
        }
      }
    })
    .catch(function () {
      if (loading) loading.classList.add('hidden');
    });
}

function populateBookInfo(data) {
  const panel = document.getElementById('book-info-panel');
  if (!panel) return;
  panel.classList.remove('hidden');
  document.getElementById('book-no-match').classList.add('hidden');
  document.getElementById('bk-title').textContent = data.title;
  document.getElementById('bk-author').textContent = data.author;
  document.getElementById('bk-code').textContent = data.book_code;
  document.getElementById('bk-barcode').textContent = data.barcode;
  document.getElementById('bk-shelf').textContent = (data.shelf || '-') + ' · Rack ' + (data.rack || '-');
  document.getElementById('bk-status').textContent = data.status;
  document.getElementById('bk-status').className = 'badge badge-' + data.status;
  document.getElementById('bk-copies').textContent = data.available_copies + ' / ' + data.total_copies + ' available';
  document.getElementById('hidden-book-barcode').value = data.barcode;
  checkEligibility();
}

function checkEligibility() {
  const studentId = document.getElementById('hidden-student-id');
  const bookBarcode = document.getElementById('hidden-book-barcode');
  const confirmBtn = document.getElementById('confirm-issue-btn');
  if (!confirmBtn) return;
  const enabled = studentId && studentId.value && bookBarcode && bookBarcode.value;
  confirmBtn.disabled = !enabled;
}

// Due date auto-calculate based on loan period
function updateDueDate() {
  const periodSelect = document.getElementById('loan-period');
  const dueDateInput = document.getElementById('due-date');
  if (!periodSelect || !dueDateInput) return;
  const today = new Date();
  const days = parseInt(periodSelect.value, 10);
  if (isNaN(days) || days <= 0) return;
  const due = new Date(today.getTime() + (days * 24 * 60 * 60 * 1000));
  const yyyy = due.getFullYear();
  const mm = String(due.getMonth() + 1).padStart(2, '0');
  const dd = String(due.getDate()).padStart(2, '0');
  dueDateInput.value = yyyy + '-' + mm + '-' + dd;
}