# KTA PDA Device Registry & PIN Session Desk Isolation Design

**Date:** 2026-12-11  
**Branch:** `feat/pda-device-registry`  
**Status:** Approved

## Intent
Prevent unauthenticated or personal-device visitors from enumerating PDA operators via persistent automatic device cookies, make shared terminal authorization DB-backed and instantaneously revocable, and isolate 4-digit PIN sessions so they cannot access ERPNext Desk (`/app`) or non-PDA APIs.

## Approaches Considered
1. **DB-Backed `KTA PDA Device` Registry + Option A Card List on Registered Terminals Only + PIN Session Isolation (Selected):** Remove automatic `set_pda_device_cookie()` on `/pda`. Require explicit `System Manager` password-session registration (`KTA PDA Device`, hashed token, `enabled` kill-switch, 180-day cookie) for shared terminals; preserve Option A operator cards exclusively on registered shared terminals; enforce `before_request` isolation on PIN-authenticated sessions (`pda_pin_only`).
2. **Badge/Barcode Operator Entry + Device Registry:** Rejected because shopfloor operators do not carry barcode badges.
3. **Standard `/login` Everywhere:** Rejected because frequent shift handovers on shared shopfloor terminals require fast PIN switching.

## Key Architectural Rules
- **New DocType `KTA PDA Device` (`kta_stock`):** Stores `device_name`, `enabled`, `notes`, hashed `token_hash` (SHA-256 of 32-byte URL-safe random token), `authorized_by`, `authorized_on`, `last_seen_on` (throttled), `last_operator`, `last_ip`, `user_agent`. Permissions: `System Manager` only.
- **Unregistered / Personal Devices:** No automatic `kta_pda_device` cookie is issued. Unauthenticated `Guest` redirects to `/login?redirect-to=/pda`. Authenticated users see `/pda` with `is_registered_device: false`, `operators: []`, no auto-lock countdown, and logout (`Çıkış`) redirects to `/login?redirect-to=/pda`.
- **Registered Shared Terminals:** Keep existing Option A operator cards (`only_with_pin=True`), 5-min auto-lock, and `Devret` handover to `PinLockScreen`. Disabling `KTA PDA Device` (`enabled=0`) revokes access immediately.
- **Device Admin Governance:** Only `System Manager` in a **password-authenticated** session (`not is_pda_pin_session()`) may register or revoke a device via Settings (`PdaDeviceSettingsCard.vue`).
- **PIN Session Desk Isolation (`pda_session_guard.py` + `hooks.py`):** `verify_pda_pin()` marks `sid` in Redis (`pda_pin_sid:{sid}`) and `session.data["pda_pin_only"] = 1`. `before_request` redirects non-PDA browser routes (`/app`, `/desk`) to `/pda` and raises `PermissionError` on non-PDA API calls. Password login (`on_session_creation`) and logout (`on_logout`) clear the flag.
