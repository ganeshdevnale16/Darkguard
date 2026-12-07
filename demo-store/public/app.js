
// Countdowns that restart on every page load (a deliberate false-urgency pattern for testing).
document.querySelectorAll('[data-countdown]').forEach(function (el) {
  var s = parseInt(el.getAttribute('data-countdown'), 10);
  function draw() { var m = Math.floor(s / 60), r = s % 60; el.textContent = String(m).padStart(2, '0') + ':' + String(r).padStart(2, '0'); }
  draw(); setInterval(function () { if (s > 0) { s--; draw(); } }, 1000);
});
function seen(k) { try { return sessionStorage.getItem(k) === '1'; } catch (e) { return false; } }
function remember(k) { try { sessionStorage.setItem(k, '1'); } catch (e) { /* storage unavailable */ } }
document.querySelectorAll('[data-untick]').forEach(function (b) {
  b.addEventListener('click', function () {
    var cb = document.querySelector('input[name="' + b.getAttribute('data-untick') + '"]'); if (cb) cb.checked = false;
  });
});
document.querySelectorAll('[data-close]').forEach(function (b) {
  var id = b.getAttribute('data-close');
  if (seen('closed:' + id)) { var m0 = document.getElementById(id); if (m0) m0.remove(); }
  b.addEventListener('click', function () { remember('closed:' + id); var m = document.getElementById(id); if (m) m.remove(); });
});
// Product gallery thumbnails.
document.querySelectorAll('.thumbs button').forEach(function (b) {
  b.addEventListener('click', function () {
    var main = document.querySelector('.gallery .main img'); if (main) main.src = b.getAttribute('data-src');
    document.querySelectorAll('.thumbs button').forEach(function (x) { x.classList.toggle('on', x === b); });
  });
});
// Quantity stepper and pincode check (no network calls).
document.querySelectorAll('.qty').forEach(function (q) {
  var i = q.querySelector('input');
  q.querySelectorAll('button').forEach(function (b) { b.addEventListener('click', function () {
    i.value = Math.max(1, Math.min(5, (parseInt(i.value, 10) || 1) + (b.textContent === '+' ? 1 : -1))); }); });
});
var pinBtn = document.getElementById('pincheck');
if (pinBtn) pinBtn.addEventListener('click', function () {
  var v = (document.getElementById('pin').value || '').trim();
  document.getElementById('pinout').textContent = /^\d{6}$/.test(v) ? 'Delivery by ' + new Date(Date.now() + 3 * 864e5).toDateString().slice(0, 10) + ' · Free delivery' : 'Enter a 6-digit PIN code';
});
// Shop filters.
document.querySelectorAll('.chips button').forEach(function (b) {
  b.addEventListener('click', function () {
    var c = b.getAttribute('data-cat');
    document.querySelectorAll('.chips button').forEach(function (x) { x.classList.toggle('on', x === b); });
    document.querySelectorAll('[data-cats]').forEach(function (card) { card.style.display = (c === 'all' || card.getAttribute('data-cats') === c) ? '' : 'none'; });
  });
});
if (location.hash && document.querySelector('.chips [data-cat="' + location.hash.slice(1) + '"]')) document.querySelector('.chips [data-cat="' + location.hash.slice(1) + '"]').click();
// Test-mode payment: tabs, and "Pay now" goes to the confirmation page. Nothing typed is sent anywhere.
document.querySelectorAll('.paytabs button').forEach(function (b) {
  b.addEventListener('click', function () {
    document.querySelectorAll('.paytabs button').forEach(function (x) { x.classList.toggle('on', x === b); });
    document.querySelectorAll('.paypane').forEach(function (p) { p.classList.toggle('on', p.id === b.getAttribute('data-pane')); });
  });
});
var pay = document.getElementById('paynow');
if (pay) pay.addEventListener('click', function (e) {
  e.preventDefault(); pay.disabled = true; pay.textContent = 'Processing test payment…';
  setTimeout(function () { location.href = '/order-confirmed'; }, 1200);
});
