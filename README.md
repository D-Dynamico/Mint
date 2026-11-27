# Mint: WhatsApp refurb-preview bot

Send a photo of a damaged car on WhatsApp. The bot replies with a before/after image showing the car refurbished: scratches, dents, scuffs, mud, faded headlights or a flat tyre fixed. Everything else stays the same.

The hard part is keeping it the **same car**. Image models like to "improve" a photo by changing the wheels, adding a number plate or reframing the shot. This bot checks every edit and only sends one it is confident is the same car in the same photo. If it can't make one, it says so instead of sending a fake.

> The first reply after the bot has been idle can take a few extra seconds while the server wakes up.

## How it works

```
WhatsApp photo
  -> webhook (signature checked, deduped, 200 returned at once)
  -> background job: one photo per user at a time, rate limit, spend cap
  -> prepare: rotate upright, shrink to 1600px, strip metadata (GPS etc.)
  -> inspect (Gemini vision): is it a car? usable? what is damaged? too severe?
  -> edit (Gemini image): fix list + "must never change" list
  -> verify (below); fail -> one retry with a stricter prompt naming what failed
  -> side-by-side Before/After + caption with the fixes and an AI-preview disclaimer
```

Photos that aren't cars, are too dark or blurry, show the interior, show crash damage, or have nothing to fix get a short honest reply and no edit.

## How verification works

An edit is sent only if **all** of these pass:

| Check | Kind | Catches |
|---|---|---|
| Aspect ratio within 2% | deterministic | crops and reframes |
| Whole-image SSIM >= `SIMILARITY_MIN` | deterministic | changed angle, zoom or scene |
| Whole-image SSIM < `SIMILARITY_MAX` | deterministic | an "edit" that repaired nothing |
| Every 12% border strip SSIM >= `EDGE_SIMILARITY_MIN` | deterministic | things invented at the frame edge (seen: a wheel the photo never showed) |
| AI judge: same make, shape, colour, wheels, plate, angle, background; repairs done; nothing added | Gemini vision | identity changes, added lights or plates, unrepaired damage |

The judge lists every difference before answering, and the bot computes pass/fail from its answers. The model is never asked for an overall verdict.

The thresholds and the judge model were calibrated on real edits with manual labels (`fixtures/calibration/`): 0 bad edits got through across 30+ checks. Details and numbers are in `docs/DECISIONS.md`.

## Safety and cost guards

- Every paid model call goes through one gateway (`app/pipeline/gemini.py`) and a daily spend cap, checked **before** the call. A test fails if any other module calls the model.
- `GENERATION_ENABLED=false` is a kill switch. `PIPELINE_ENABLED=false` falls back to echoing the photo (no model calls).
- At most 2 edit calls per photo, 5 photos per user per hour, one at a time.
- No tokens, media URLs or full phone numbers in logs. Photo metadata is stripped before anything leaves the server. Nothing is stored.
- Meta WhatsApp Cloud API only, never a personal account.

Typical cost: about 5 to 8 cents per damaged-car photo (edit ~3.4 cents, judge ~1 cent, inspection ~0.1 cent, plus a retry when needed).

## Setup

Needs Python 3.12, a Meta developer app with the WhatsApp product, and a **paid** Gemini API key (image models have no free tier, and free-tier content may be used by Google).

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env     # fill in the values
pytest -q
uvicorn app.main:app --port 8000
ngrok http 8000            # dev only: set https://<ngrok>/webhook as the callback URL in Meta
```

Meta setup (test number, webhook, system-user token, subscribing the WABA) is in `docs/WORKFLOWS.md`. All settings are listed in `.env.example`.

## Deploy

- **Render** (main): `render.yaml` blueprint. Secrets are entered in the dashboard. Keep it awake with a `/health` ping every ~10 minutes (UptimeRobot or cron-job.org), then point the Meta webhook at `https://<service>.onrender.com/webhook`.
- **Hugging Face Space** (backup): `Dockerfile`, port 7860, secrets in the Space settings.

## Scripts (fixtures only, paid calls through the same guards)

| Command | Does |
|---|---|
| `python -m scripts.inspect_fixtures` | inspection verdict for every photo in `fixtures/cars/` |
| `python -m scripts.edit_fixtures [--tag run1]` | full edit + verify on the fixable fixtures, saves every attempt to `out/edit/` |
| `python -m scripts.calibrate_verifier --runs 3` | verify on the labelled edits; must report 0 leaks |

## Limits

- It is a preview, not a repair quote. Every reply says so.
- Photos taken from the internet are sometimes refused by the image model (it won't reproduce an image it recognises). Photos you take yourself work best.
- Lamp internals behind a hazy headlight, and paint under heavy mud, are the model's best guess.
- State is in memory on one instance: a restart resets dedupe and counters.

## Docs

`docs/SYSTEM_DESIGN.md` is the index. Architecture, API contracts, preservation rules, decisions, workflows and the test plan are alongside it.

## License

See `LICENSE`.
