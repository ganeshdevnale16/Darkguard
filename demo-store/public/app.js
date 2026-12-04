
// Countdown that restarts on every page load (a deliberate false-urgency pattern for testing).
document.querySelectorAll('[data-countdown]').forEach(function (el) {
  var s = parseInt(el.getAttribute('data-countdown'), 10);
  function draw() { var m = Math.floor(s / 60), r = s % 60; el.textContent = String(m).padStart(2, '0') + ':' + String(r).padStart(2, '0'); }
  draw(); setInterval(function () { if (s > 0) { s--; draw(); } }, 1000);
});
function seen(k) { try { return sessionStorage.getItem(k) === '1'; } catch (e) { return false; } }
function remember(k) { try { sessionStorage.setItem(k, '1'); } catch (e) { /* storage unavailable */ } }
document.querySelectorAll('[data-close]').forEach(function (b) {
  var id = b.getAttribute('data-close');
  if (seen('closed:' + id)) { var m0 = document.getElementById(id); if (m0) m0.remove(); }
  b.addEventListener('click', function () { remember('closed:' + id); var m = document.getElementById(id); if (m) m.remove(); });
});
