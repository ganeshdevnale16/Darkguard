// Stage A extraction. Runs inside the page; returns structured, size-bounded data.
() => {
  const PRICE_RE = /(₹|Rs\.?|INR)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)/i;
  const TIMER_RE = /\b(\d{1,2}):(\d{2})(?::(\d{2}))?\b/;
  const vis = (el) => {
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const clean = (t) => (t || '').replace(/\s+/g, ' ').trim();
  const box = (el) => { const r = el.getBoundingClientRect(); return {x: Math.round(r.x), y: Math.round(r.y + scrollY), w: Math.round(r.width), h: Math.round(r.height)}; };
  const cssPath = (el) => {
    if (el.id) return '#' + CSS.escape(el.id);
    const parts = [];
    while (el && el.nodeType === 1 && parts.length < 5) {
      let p = el.tagName.toLowerCase();
      const sib = el.parentElement ? [...el.parentElement.children].filter(c => c.tagName === el.tagName) : [];
      if (sib.length > 1) p += `:nth-of-type(${sib.indexOf(el) + 1})`;
      parts.unshift(p); el = el.parentElement;
    }
    return parts.join(' > ');
  };
  const parsePrice = (t) => { const m = t.match(PRICE_RE); return m ? parseFloat(m[2].replace(/,/g, '')) : null; };
  const rowOf = (el) => {
    let cur = el;
    for (let i = 0; i < 4 && cur.parentElement; i++) {
      cur = cur.parentElement;
      const t = clean(cur.innerText);
      if (t.length > clean(el.innerText).length + 2 && t.length < 160) return cur;
    }
    return el.parentElement || el;
  };
  const inCart = (el) => { let c = el; while (c) { const k = ((c.id || '') + ' ' + (c.className && c.className.baseVal === undefined ? c.className : '')).toLowerCase(); if (/cart|basket|bag|order-summary|summary|checkout/.test(k)) return true; c = c.parentElement; } return false; };

  const leaves = [...document.querySelectorAll('body *')].filter(el => el.children.length === 0 || [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()));
  const prices = []; const seenRows = new Set();
  for (const el of leaves) {
    if (!vis(el)) continue;
    const own = clean([...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join(' ')) || clean(el.innerText);
    if (!PRICE_RE.test(own) || own.length > 60) continue;
    const row = rowOf(el); const rowText = clean(row.innerText);
    if (seenRows.has(row)) continue; seenRows.add(row);
    prices.push({value: parsePrice(own), text: own, row: rowText.slice(0, 160), label: clean(rowText.replace(own, '')).slice(0, 100),
                 in_cart: inCart(el), struck: getComputedStyle(el).textDecorationLine.includes('line-through') || el.closest('s,del,strike') !== null,
                 selector: cssPath(el)});
    if (prices.length >= 120) break;
  }
  const checkboxes = [...document.querySelectorAll('input[type=checkbox], input[type=radio]')].filter(vis).slice(0, 80).map(cb => {
    const lab = cb.labels && cb.labels[0] ? clean(cb.labels[0].innerText) : clean((cb.closest('label') || rowOf(cb)).innerText);
    return {type: cb.type, label: lab.slice(0, 200), checked: cb.checked, default_checked: cb.defaultChecked,
            name: cb.name || null, price: parsePrice(lab), in_cart: inCart(cb), selector: cssPath(cb)};
  });
  const controls = [...document.querySelectorAll('button, a, [role=button], input[type=submit], input[type=button]')].filter(vis).slice(0, 200).map(el => {
    const s = getComputedStyle(el);
    return {tag: el.tagName.toLowerCase(), text: clean(el.innerText || el.value || el.getAttribute('aria-label')).slice(0, 120),
            href: el.getAttribute('href'), ...box(el), font_size: parseFloat(s.fontSize), font_weight: s.fontWeight,
            color: s.color, bg: s.backgroundColor, opacity: parseFloat(s.opacity), text_decoration: s.textDecorationLine,
            in_dialog: !!el.closest('[role=dialog],[aria-modal=true],dialog,.modal,.popup'), selector: cssPath(el)};
  });
  const timers = [];
  for (const el of leaves) {
    if (!vis(el)) continue;
    const t = clean(el.innerText);
    if (t.length <= 40 && TIMER_RE.test(t)) timers.push({text: t, context: clean(rowOf(el).innerText).slice(0, 160), selector: cssPath(el)});
    if (timers.length >= 20) break;
  }
  const dialogs = [...document.querySelectorAll('[role=dialog],[aria-modal=true],dialog[open],.modal,.popup')].filter(vis).slice(0, 10)
    .map(d => ({text: clean(d.innerText).slice(0, 600), selector: cssPath(d)}));
  const links = [...document.querySelectorAll('a[href]')].map(a => a.href).filter(h => h.startsWith(location.origin)).slice(0, 300);
  const text = clean(document.body ? document.body.innerText : '').slice(0, 20000);
  const sponsored = [...document.querySelectorAll('[data-sponsored],[class*=sponsor i],[class*=promoted i],[id*=sponsor i]')].filter(vis).slice(0, 30)
    .map(el => ({text: clean(el.innerText).slice(0, 200), has_label: /\b(ad|ads|sponsored|promoted)\b/i.test(clean(el.innerText))}));
  return {title: document.title, url: location.href, text, prices, checkboxes, controls, timers, dialogs, links, sponsored,
          headings: [...document.querySelectorAll('h1,h2,h3')].filter(vis).slice(0, 30).map(h => clean(h.innerText).slice(0, 160)),
          viewport: {w: innerWidth, h: innerHeight}};
}
