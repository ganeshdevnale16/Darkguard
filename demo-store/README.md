# DeskNest demonstration store

A fictional laptop-accessories shop built to show DarkGuard AI working. It **deliberately** contains dark
patterns, and every page says so in its footer. Nothing is sold and no payment is possible.

| Pattern | Where |
| --- | --- |
| False urgency (countdown resets on reload, "Only 3 left") | `/` and `/product` |
| Confirm shaming ("No thanks, I prefer paying full price") | popup on `/product` |
| Basket sneaking (pre-ticked ₹199 warranty) | `/cart` |
| Drip pricing (platform ₹49 + convenience ₹29 fees appear only at checkout) | `/checkout` |
| Subscription trap (card for "free" trial, pre-ticked auto-renew, 4-step cancel vs 1-click signup) | `/club`, `/account` → `/cancel-1..3` |
| Labelling claims for the checklist auto-check ("Doctor recommended", MRP, origin…) | `/product` |

## Deploy on Vercel

1. Vercel → **Add New → Project** → import the `Darkguard` repo.
2. **Root Directory**: `demo-store/public`. Framework preset: **Other**. No build command, no environment variables.
3. Deploy. You get `https://<name>.vercel.app`.

## Verify it in DarkGuard

1. In DarkGuard add a digital asset with the Vercel URL and copy its verification token.
2. Put the token in `TOKEN` at the top of `demo-store/build.py`, run `python demo-store/build.py`, commit (or edit `demo-store/public/.well-known/darkguard-verify.txt` on GitHub).
3. Vercel redeploys in ~30 s. In DarkGuard click **Check** (method: well-known file).

Rebuild the pages after editing `build.py`: `python demo-store/build.py`.
