# Galaxy S24 device test — 12 December 2026

Device: Samsung Galaxy S24, SM-S921B, Android release reported by ADB: 17. Primary Android user 0 only. Protected Samsung profiles were not accessed. Device serial omitted.

## Observed results

- ADB detected and authorized the phone. Installed the debug APK successfully; app opened and remained running.
- User completed QR pairing and granted camera permission. App-private credential preference was verified to contain a Base64 IV/ciphertext envelope without displaying its contents.
- Microphone permission was initially denied. User explicitly started a session, tapped recording, and granted permission.
- Phone audio reached the local mock AI worker over an ADB reverse tunnel. The worker does not transcribe or analyze speech.
- A synthetic `MOCK DEMO` warning was visible on the phone. One encrypted incident was created; the guardian receiver verified and acknowledged it; pending guardian outbox count became zero.
- Sending the app to the background stopped recording. Android app-ops showed a completed recording duration of about 26 seconds, with no ongoing recording marker. App cache contained zero temporary microphone files.
- The app was brought back to foreground while the test USB tunnel was removed, then the tunnel was restored. After scrolling to the top, UI confirmed `Connected`, `Session connected`, the restored mock warning, and `Microphone off. Temporary audio cleared.`
- The first automated reconnect text lookup missed connection labels because they were offscreen. Those negative text matches are not evidence of a connection failure. The disconnected-status message itself was not visually verified during this run.
- End session was tapped in the app; backend active-session count became zero. App cache remained empty. A scoped log check found no fatal app crash in the inspected log tail.

## Cleanup and local artifacts

Stopped the test backend, mock AI worker, and guardian receiver. Removed the test ADB reverse mapping and the consumed pairing QR. Left the app, pairing, and user-selected camera/microphone permissions installed; no unrelated apps, personal data, or protected profiles were modified.

Private `.env` and `guardian.env` files were generated locally with owner-only permissions and are ignored by Git. The local database retains encrypted synthetic incident history and paired-device hashes. No raw phone audio or secret was committed. No changes were pushed.

## Still to test

Permission denial/permanent denial and recovery, scan cancellation, full two-minute recording limit, repeated rotation/process recreation, actual Wi-Fi loss and disconnected-message visibility, and extended battery/resource behavior. Actual speech models, scam classification, and the guardian web dashboard remain team dependencies. Passing this smoke test is not a guarantee of zero device risk or production readiness.
