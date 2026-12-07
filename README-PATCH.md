# ShambaBot targeted registration patch

This patch changes **only `farmer_engine.py`**. It does not replace the project.

## What it fixes
- Normalizes WhatsApp sender IDs to digits-only keys, reducing mismatches caused by `+`, spaces or punctuation.
- Accepts a location bundle in one message, e.g. `Morogoro, wilaya ya Kilosa, kata ya Kimamba, kijiji cha Kimamba`.
- Saves the supplied region, district, ward and village, then asks for the next missing field (crops).
- Does not restart registration for a profile whose required fields are already complete.
- Keeps atomic JSON writes.

## Install
1. Back up the current `farmer_engine.py` and `farmers.json`.
2. Replace only `farmer_engine.py` with the file in this patch.
3. Keep the existing `farmers.json` in the same data directory.
4. Restart the application.

## Important: existing profile data
The uploaded project archive contained `farmers.json` with `{}` (an empty database). There was no Ahmedi profile in the uploaded copy to recover. If the live deployment also has an empty database, Ahmedi must register once again. This patch prevents the multi-field location message from being split incorrectly, but it cannot recreate data that is absent.

## Persistent storage
If the hosting platform uses an ephemeral filesystem, JSON files can disappear after redeploy/restart. Configure `SHAMBABOT_DATA_DIR` to a persistent mounted disk/directory on the host. The directory must be writable by the app. Do not point it at a temporary build directory.

## Quick test
- New sender sends `habari` -> bot asks for name.
- Sender replies `Ahmedi` -> bot asks for region.
- Sender replies `Morogoro, wilaya ya Kilosa, kata ya Kimamba, kijiji cha Kimamba` -> bot should save all four location fields and ask what crops they grow.
- Finish remaining fields, then send `WASIFU` -> profile should be returned.
- Restart app and send `WASIFU` again -> profile should still be present, provided persistent storage is configured.

The patch does not provide live TMA forecasts by itself; `weather_engine.py` remains a separate integration and needs verified TMA data access.
