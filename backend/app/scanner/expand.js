async () => {
  // Open collapsed "Product details / Specifications / Additional information" sections so their text is read.
  // Only disclosure widgets are touched: <details>, and buttons with aria-expanded=false whose label is about
  // product information. Never links that navigate, form submits, or anything inside a form.
  const INFO = /(product|item|additional|more)\s*(details|info|information|description)|specification|description|manufactur|importer|packer|country of origin|legal|disclaimer|delivery|return|warranty|about (this|the) (item|product)|highlights|features/i;
  let opened = 0;
  document.querySelectorAll('details:not([open])').forEach(d => { d.open = true; opened++; });
  const cands = [...document.querySelectorAll('[aria-expanded="false"]')].filter(el => {
    if (el.closest('form, nav, header')) return false;
    if (el.tagName === 'A' && (el.getAttribute('href') || '').replace(/^#.*/, '')) return false;
    if (el.form) return false;  // never a button that would submit a form
    return INFO.test((el.innerText || el.getAttribute('aria-label') || '').slice(0, 80));
  }).slice(0, 12);
  for (const el of cands) { try { el.click(); opened++; } catch (e) {} }
  if (opened) await new Promise(r => setTimeout(r, 900));
  // Text that is still in the page but hidden (closed accordions that keep their content in the DOM).
  const KEY = /m\.?r\.?p|manufactur|packed by|marketed by|importer|country of origin|net\s*(qty|quantity|weight|wt|content)|customer care/i;
  const seen = new Set(), hidden = [];
  for (const el of document.querySelectorAll('body div, body section, body li, body p, body dl, body table')) {
    if (el.offsetParent !== null || el.closest('script,style,noscript,template')) continue;
    const t = (el.textContent || '').replace(/\s+/g, ' ').trim();
    if (t.length < 8 || t.length > 3000 || !KEY.test(t) || seen.has(t)) continue;
    if ([...seen].some(s => s.includes(t))) continue;
    seen.add(t); hidden.push(t);
    if (hidden.join(' ').length > 8000) break;
  }
  return {opened, hidden_text: hidden.join('\n').slice(0, 8000)};
}
