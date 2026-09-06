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
        // On the multi-step issue screen, Enter should only trigger the
        // lookup for that field, not submit the whole form.
        if (form && form.id === 'issue-form') {
          input.dispatchEvent(new Event('change', { bubbles: true }));
          return;
        }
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

// Switch identification method on the issue screen
function switchMethod(which, method) {
  document.querySelectorAll('#method-' + which + '-barcode, #method-' + which + '-roll, #method-' + which + '-id, #method-' + which + '-code, #method-' + which + '-search')
    .forEach(function (panel) { panel.classList.add('hidden'); });
  var target = document.getElementById('method-' + which + '-' + method);
  if (target) target.classList.remove('hidden');
  var buttons = document.querySelectorAll('.tabs');
  var container = target ? target.closest('.info-panel') : null;
  if (container) {
    container.querySelectorAll('.tab').forEach(function (t, i) {
      var key = which === 'student' ? ['barcode', 'roll', 'id'][i] : ['barcode', 'code', 'search'][i];
      t.classList.toggle('active', key === method);
    });
  }
}

// AJAX student lookup (for issue screen) - searches ID, roll number, or barcode
function lookupStudent(identifier) {
  const panel = document.getElementById('student-info-panel');
  const loading = document.getElementById('student-loading');
  const noMatch = document.getElementById('student-no-match');
  const hidden = document.getElementById('hidden-student-identifier');
  if (!identifier) { if (noMatch) noMatch.classList.remove('hidden'); return; }
  if (loading) loading.classList.remove('hidden');
  if (noMatch) noMatch.classList.add('hidden');
  fetch('/admin/api/student-lookup?id=' + encodeURIComponent(identifier))
    .then(function (r) { return r.json(); })
    .then(function (data) {
      if (loading) loading.classList.add('hidden');
      if (data.found) {
        if (hidden) hidden.value = data.student_id;
        if (noMatch) noMatch.classList.add('hidden');
        populateStudentInfo(data);
      } else {
        if (hidden) hidden.value = identifier;
        if (panel) panel.classList.add('hidden');
        if (noMatch) noMatch.classList.remove('hidden');
      }
      checkEligibility();
    })
    .catch(function () {
      if (loading) loading.classList.add('hidden');
      if (hidden) hidden.value = identifier;
      checkEligibility();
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
  checkEligibility();
}

// AJAX book lookup by barcode (for issue screen)
function lookupBook(barcode) {
  const loading = document.getElementById('book-loading');
  const noMatch = document.getElementById('book-no-match');
  const hidden = document.getElementById('hidden-book-barcode');
  if (!barcode) { if (noMatch) noMatch.classList.remove('hidden'); return; }
  if (loading) loading.classList.remove('hidden');
  if (noMatch) noMatch.classList.add('hidden');
  fetch('/admin/api/book-lookup?barcode=' + encodeURIComponent(barcode))
    .then(function (r) { return r.json(); })
    .then(function (data) {
      if (loading) loading.classList.add('hidden');
      if (data.found) {
        if (hidden) hidden.value = data.barcode;
        if (noMatch) noMatch.classList.add('hidden');
        populateBookInfo(data);
      } else {
        if (hidden) hidden.value = barcode;
        hideBookInfo();
      }
    })
    .catch(function () {
      if (loading) loading.classList.add('hidden');
      if (hidden) hidden.value = barcode;
      checkEligibility();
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
  checkEligibility();
}

function hideBookInfo() {
  const panel = document.getElementById('book-info-panel');
  if (panel) panel.classList.add('hidden');
  document.getElementById('book-no-match').classList.remove('hidden');
  checkEligibility();
}

// Look up a book by book code and list its physical copies
function lookupBookCode(code) {
  const noMatch = document.getElementById('book-no-match');
  const loading = document.getElementById('book-loading');
  const container = document.getElementById('book-code-results');
  if (loading) loading.classList.remove('hidden');
  fetch('/admin/api/book-code-lookup?code=' + encodeURIComponent(code))
    .then(function (r) { return r.json(); })
    .then(function (data) {
      if (loading) loading.classList.add('hidden');
      if (data.found) {
        renderCopyOptions(data, container, 'Pick a physical copy of ' + data.title);
        if (noMatch) noMatch.classList.add('hidden');
      } else {
        container.innerHTML = '<p class="text-danger">No book found for code "' + code + '".</p>';
      }
    })
    .catch(function () {
      if (loading) loading.classList.add('hidden');
      container.innerHTML = '<p class="text-danger">Lookup failed.</p>';
    });
}

// Search books by title/author and list matching books
function searchBooks(q) {
  const loading = document.getElementById('book-loading');
  const container = document.getElementById('book-search-results');
  if (loading) loading.classList.remove('hidden');
  fetch('/admin/api/book-search?q=' + encodeURIComponent(q))
    .then(function (r) { return r.json(); })
    .then(function (data) {
      if (loading) loading.classList.add('hidden');
      if (!data.books || data.books.length === 0) {
        container.innerHTML = '<p class="text-danger">No books matched "' + q + '".</p>';
        return;
      }
      var html = '<div class="block-title" style="margin-top:12px;">Matching Books</div>';
      data.books.forEach(function (b) {
        var avail = b.available_copies + ' of ' + b.total_copies + ' available';
        var copiesHtml = b.copies.map(function (c) {
          return '<button type="button" class="badge badge-' + c.status +
            '" style="cursor:pointer; margin:2px;" title="' + c.status +
            '" onclick="lookupBook(\'' + c.barcode.replace(/'/g, '') + '\')">' +
            c.barcode + ' · ' + c.status + '</button>';
        }).join(' ');
        html += '<div class="article-card">' +
          '<div><strong>' + b.title + '</strong> <span class="text-muted">by ' + b.author + '</span></div>' +
          '<div class="text-muted" style="font-size:13px;">Code: <code>' + b.book_code + '</code> · ' + avail + '</div>' +
          '<div style="margin-top:8px;">' + copiesHtml + '</div>' +
          '</div>';
      });
      container.innerHTML = html;
    })
    .catch(function () {
      if (loading) loading.classList.add('hidden');
      container.innerHTML = '<p class="text-danger">Search failed.</p>';
    });
}

// Render selectable physical copies for a book (used by book code lookup)
function renderCopyOptions(data, container, heading) {
  if (container) {
    var copyButton = function (c) {
      return '<div style="display:flex; align-items:center; justify-content:space-between; padding:8px 0; border-bottom:1px solid var(--border);">' +
        '<div><code>' + c.barcode + '</code> <span class="badge badge-' + c.status + '">' + c.status + '</span> ' +
        '<span class="text-muted">Shelf ' + (c.shelf || '-') + ' / Rack ' + (c.rack || '-') + '</span></div>' +
        '<button type="button" class="btn btn-sm btn-primary" onclick="lookupBook(\'' + c.barcode.replace(/'/g, '') + '\')">Select</button>' +
        '</div>';
    };
    var html = '<div class="block-title" style="margin-top:12px;">' + heading +
      ' · ' + data.available_copies + ' of ' + data.total_copies + ' available</div>';
    html += data.copies.map(copyButton).join('');
    container.innerHTML = html;
  }
}

function checkEligibility() {
  const studentId = document.getElementById('hidden-student-identifier');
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