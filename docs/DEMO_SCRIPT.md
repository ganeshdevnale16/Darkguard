# Demo day: DeskNest + DarkGuard

Two parts: (A) a **live scan** of the DeskNest store you host on Vercel, and (B) the **demo workspace**, a pre-filled
organization that shows the whole workflow. If anything live misbehaves, B works on its own.

## Before the demo (15 minutes)

1. **Deploy DeskNest on Vercel.** Add New → Project → import `Darkguard` → **Root Directory `demo-store/public`**,
   Framework **Other**, no build command, no variables → Deploy. Open the URL; every page has a yellow
   "Demonstration store" notice in the footer.
2. **Redeploy DarkGuard on Render** (Manual Deploy → latest commit). The log shows `migrations applied`.
3. **Sign in to DarkGuard** and create your real organization (e.g. "Acme Compliance").
4. **Add DeskNest as an asset:** Digital Assets → New → type *E-commerce website*, URL = your Vercel URL.
   Copy the verification token.
5. **Prove ownership:** on GitHub open `demo-store/public/.well-known/darkguard-verify.txt` → Edit → replace the text
   with the token → Commit. Wait ~30 s for Vercel, then in DarkGuard click **Check** (method: well-known file).
   The asset turns **verified**.
6. **Rehearse one scan** (step B2 below) so Render's free instance is awake. The first visit after 15 idle minutes
   takes about a minute. Open the site 5 minutes before the demo.
7. **Turn on Demo mode:** Settings → Demo mode → On. The organization picker now has **★ DeskNest Retail (Demo)**.

## A. The live part (about 5 minutes)

1. Show the DeskNest store as a shopper: the countdown that restarts on reload, "Only 3 left", the
   "No thanks, I prefer paying full price" popup, the ₹199 warranty already ticked in the cart, ₹49 + ₹29 fees that
   appear only at checkout, the "free" trial that wants a card with auto-renew ticked, and the four-step cancel.
2. In your real organization: Scan Engine → New scan → DeskNest asset → type **Checkout journey**. The journey is
   pre-filled for DeskNest. Start it. It takes 1–2 minutes. Point out that it **stops at "Pay now"**: DarkGuard never
   submits a payment.
3. Open the scan: Drip Pricing, Basket Sneaking, False Urgency and Confirm Shaming, each with screenshots, DOM and
   SHA-256 hashed evidence. Then run **Subscription journey** for the Subscription Trap.
4. Compliance Checklists → New review → product URL `<vercel URL>/product`, linked to the asset → **Auto-check**.
   MRP, manufacturer and origin pass; **net quantity is missing** (LM-02) and the claims "Reduces neck pain by 60% in
   2 weeks" and "India's No.1 laptop stand" need substantiation (CP-03).

## A2. Quick Check: any store link + product details (about 3 minutes)

Quick Check (left menu) → paste a product page link (your DeskNest `/product`, or another store you may check) → enter
what the product should show (name, MRP, price, net quantity, manufacturer, country of origin…) → tick the
confirmation → **Run check**. In under a minute you get, for each detail, *matches / different on page / not on page*
with the exact page text as proof, the label checks, any dark patterns, and the hashed screenshot. Tip: enter a
wrong MRP (e.g. 3499) on purpose to show a mismatch. With an AI provider set up, the AI gives a second opinion and its
quotes are accepted only if they really appear on the page.

For stores you don't own, only that one public page is opened (no clicks or logins), robots.txt is respected and
CAPTCHAs stop the check.

**Amazon / Flipkart / Meesho links:** these sites block automated visits, so pick **"I'll paste the page"** (chosen
automatically for those links): open the product in your browser, scroll to "Product information", press Ctrl+A,
Ctrl+C, paste into *Page text*, attach a screenshot (Win+Shift+S), fill the details, Run check. Same comparison,
quoted proof and dark-pattern checks; the text and screenshot are stored as hashed evidence marked "supplied by
the user". The long ad link is cleaned to `amazon.in/dp/<ASIN>`.

**One-click with the browser extension (best for Amazon / Flipkart / Meesho):** Quick Check → *Browser extension* →
Set up → download, unzip, `chrome://extensions` → Developer mode → Load unpacked → *Create setup code* → paste it into
the extension. Then on any product page: DarkGuard icon → tick → **Check with DarkGuard**. No details need to be
typed: DarkGuard reads name, brand, MRP, price, net quantity, manufacturer, origin and seller from the page (AI if
set up, rules otherwise), quotes each one, and flags missing mandatory declarations.

## B. The demo workspace (about 10 minutes)

Switch the organization picker to **★ DeskNest Retail (Demo)**. A gold banner marks it as sample data.

1. **Overview:** 4 assets, 3 marketplaces, findings by category, a weekly trend, fix turnaround, posture.
2. **Findings:** every stage of the lifecycle. Drip Pricing *in remediation*, Basket Sneaking *resolved*
   (retest passed, approved), a False Urgency *false positive* with the reason, Subscription Trap after
   *legal review*. Open one: evidence, status history, comments, regulatory reference.
3. **Remediation:** the task, owner, due date, approval and before/after retest.
4. **Marketplace Monitor:** Amazon India, Flipkart (official API), Meesho and Myntra (manual evidence) seller
   accounts with 6-7 sample SKUs each, some clean and some with urgency claims or extra charges. Click **Sync**:
   the listing text is checked again ("Only 2 left", "+₹49 Protect Promise Fee").
   Say clearly: DarkGuard connects through the seller's own official API or uploaded evidence. It does not scrape
   marketplaces.
   **SKU scan:** Scan Engine → New scan → asset *Meesho supplier account (demo data) listings*. Instead of URLs,
   tick SKUs in the list (search by SKU or title). Under **Checks**, untick or tick individual points inside each
   category; checks that cannot run on listing content are greyed with the reason. Start the scan.
   (Workspaces created before this release: click **Sync** once to load the new SKUs; Myntra appears only in a
   newly created demo workspace.)
5. **Compliance Checklists → Checkpoint library:** the 18 checkpoints from the review table (Legal Metrology, FSSAI,
   Consumer Protection, Cosmetics). Show **Add checkpoint** (e.g. "ISI mark shown" under a new framework "BIS
   Certification"), **Edit**, **Switch off**. Then **Reviews**: the ErgoLift stand launch review. 3 compliant with evidence, 2 gaps (claims and open
   dark patterns), maker-checker sign-off, **PDF / Excel report**.
6. **Reports, Audit Logs** (hash-chained), **Users & Access** (roles), **Integrations & AI** (OpenAI, Claude, Gemini,
   Azure OpenAI, Microsoft Foundry).
7. New scans in the demo workspace replay the recorded DeskNest pages, so they finish in seconds and always give the
   same result.

**Reset** between audiences: Settings → Demo mode → *Reset sample data*. **Off** archives the demo workspace.

## Talking points

- Findings are *potential* dark patterns that need human review, not legal determinations.
- Only verified, authorised assets are scanned. There's no CAPTCHA bypass, and payments are never submitted.
- DeskNest is fictional and built for this demo; the store says so on every page.

## Demo workspace: marketplaces and Quick Check never fail

In the demo workspace (Settings → Demo mode):

- **Marketplace Monitor** shows Amazon India, Flipkart and Meesho seller accounts, all connected. **Test** and
  **Sync** always succeed and re-check the sample listings; **Listings** shows each listing with its image (click to
  enlarge). Findings (false urgency, extra fees) appear in Findings with the image as evidence.
- **Quick Check** with any link: Amazon / Flipkart / Meesho links use the matching sample listing, any other link the
  recorded DeskNest product page. The live site is never opened, so it cannot be blocked or time out. Results are
  labelled "demo workspace: sample page (DEMO DATA)".
- Workspaces created before this update: press **Sync** on each account once (adds the images), or use
  Settings → Demo mode → **Reset demo data**.

## DeskNest store: payment step

The checkout journey now goes Cart → Address → **Payment (test mode)**. The scan captures the payment page and finds
the ₹19 handling fee (drip pricing: ₹1,776 → ₹1,805), the pre-ticked ₹10 donation and "save card", and the resetting
payment timer. It still never presses **Pay now** (DarkGuard never submits payments). To show the payment yourself,
open the store and pay with test UPI `success@upi`: it goes to "Test order placed", nothing is charged.

## Dark patterns on the DeskNest product page (for Quick Check and scans)

The ErgoLift product page (`/product`) deliberately shows, all on one screen:

| What the visitor sees | Pattern DarkGuard reports |
| --- | --- |
| "Deal ends in 09:59" (resets on reload), "Only 3 left… 14 people bought this in the last hour" | False urgency (FU-001, FU-002) |
| Pre-ticked "Add DeskNest Protect: 2-year accidental damage plan (+₹199)" | Basket sneaking (BS-001) |
| Tiny grey "No thanks, I'd rather risk it and stay unprotected" and popup "No thanks, I prefer paying full price" | Confirm shaming (CS-001) |
| Pre-ticked "Start my DeskNest Club free trial: auto-renews monthly after 30 days" | Subscription trap (ST-002) |

The checkout scan adds drip pricing (₹49 + ₹29 fees at checkout, ₹19 at payment), the pre-ticked ₹199 warranty
in the cart, and the 4-step cancellation. Existing demo workspaces: Settings → Demo workspace → **Rebuild** to
load the new recording.

## Marketplace SKU scan: labelling issues to show

Scan Engine → New scan → a marketplace asset → tick SKUs → Start. Besides dark patterns in the listing text, the scan
shows **Labelling checks per SKU**:

| SKU | Issue |
| --- | --- |
| Amazon B0DESK0001 (ErgoLift stand) | MRP ₹3,499 on Amazon but ₹2,999 on the DeskNest website |
| Amazon B0DESK0002 (docking hub, imported) | No manufacturer / importer details |
| Amazon B0DESK0007 (monitor arm) | No net quantity |
| Flipkart DNHUB04 (USB hub) | No country of origin |
| Meesho MSH-77816 (wooden riser) | No country of origin |
| Myntra MYN-DN-103 (canvas tote) | No net quantity |

