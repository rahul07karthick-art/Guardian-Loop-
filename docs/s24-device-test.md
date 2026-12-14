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

Actual Wi-Fi-only loss and recovery, extended battery/resource behavior, and physical re-enrollment with a guardian recovery QR remain unverified. Member 1 and Member 2's modules have since been integrated on the host and verified with tests and prerecorded calls; an on-phone audio-to-risk acceptance run remains unverified. The guardian web dashboard is also still a separate deliverable. Passing these checks is not a guarantee of zero device risk or production readiness.

## Follow-up S24 check — 12 December 2026

- Installed the current debug APK over the existing app without clearing its pairing. The app connected and started a session without starting the microphone.
- With the owner's confirmation that everyone nearby consented, started microphone capture against the local synthetic mock worker. Android app-ops showed recording active. At the automatic two-minute limit, Android reported a completed 2:00 recording, the app displayed `Microphone off. Temporary audio cleared.`, and its private cache had no microphone file.
- Stopping the local bridge forced a real disconnect. The app displayed `Disconnected. Retrying… Guardian delivery unavailable.` and `No confirmed active session`. After restarting the same bridge and restoring the USB reverse route, the app displayed `Connected`, `Session connected`, and microphone off. Reconnection did not resume recording.
- The backend security and integration suites passed (10 and 21 tests), and Android unit tests plus debug and release builds passed. This mock check does not validate speech recognition, scam detection, or a Wi-Fi-only path.

## Permission and lifecycle follow-up — 12 December 2026

- Ended the session left active after the previous check. The app showed no confirmed active session and the guardian CLI found no active session.
- Cancelled the QR scanner on the S24. The settings panel initially closed on scanner return after an orientation change, hiding the cancellation message. Updated the panel to save its UI state; on the installed replacement APK, the panel stayed open and displayed the cancellation message.
- Revoked camera permission for this app only and denied its request. The scanner library previously showed an alarming camera error. Updated the app to request permission before opening the scanner; the replacement APK stayed in Guardian Shield and displayed `Camera permission denied. Manual pairing is still available.` Restored the original camera grant and cleared the temporary fixed-denial flag.
- Revoked microphone permission for this app only, started a session without recording, and denied its microphone request. The app displayed `Microphone off. Permission is required to record; you can enable it in app settings.` Android showed no active recording and the app cache had no audio file. Restored the original microphone grant and cleared the temporary fixed-denial flag.
- Rotated the app to landscape and portrait, then force-stopped and relaunched it. The connected session returned after each transition with the microphone off. Restored the phone's original automatic-rotation setting.
- Ended the final test session. The app displayed no confirmed active session and the guardian CLI found none.

## Guardian settings QR follow-up — 12 December 2026

- Issued an owner-only, five-minute guardian settings QR and scanned it on the S24. The app displayed the one-time unlock confirmation; after tapping it, the app showed `Settings unlocked temporarily` and `Settings unlocked for five minutes.` No trusted contact was entered or saved.
- Tapped `Lock settings` and confirmed the locked message returned. The first confirmation button appeared below the visible area after scanning, so it was moved ahead of the scan button for the next build. The reordered layout was compiled, but a second physical scan was not performed.

## Dialer UI verification — 14 December 2026

- Installed the dialer layout over the paired app without clearing data. The phone displayed `Scam processor connected`, an active session, and `Microphone off`; the authenticated guardian sessions API also reported one active session.
- The first layout hid the call action below the screen. Moved it to a persistent bottom bar, rebuilt, reinstalled, and visually confirmed that it stays visible on the S24.
- Entered `123` on the app keypad. The call action enabled and opened Samsung Phone with `123` prefilled. No call was placed. Returned to Guardian Shield and confirmed the connection and session were restored with the microphone off.
- Brought call detection and the active-call scan action next to the connection status, rebuilt, and installed the final APK. A live cellular call, microphone scan, and scam alert were not exercised in this pass.

## Samsung-inspired dialer layout — 14 December 2026

- The user could not perform a live test call and asked for a Samsung Phone style dialer screen instead. Restyled the keypad with a dark background, large centered digits, letter labels, and a green Call action while retaining Guardian Shield's status and controls.
- Installed the APK on the S24 and visually checked the keypad, Protection controls view, and Help dialog. Entering `123` updated the displayed number and enabled the Call action. No live call or microphone capture was started.

## Light theme — 14 December 2026

- Installed the Light/Dark theme update on the S24. Switched to Light and visually checked keypad contrast, protection status, footer controls, and dark status-bar icons.
- Force-stopped and relaunched the app. Light remained selected, pairing and the active session remained visible, and the microphone stayed off.

## Contacts tab — 14 December 2026

- Installed the Contacts build and confirmed `READ_CONTACTS` was denied before the user opened the tab. The tab displayed a permission explanation and left the keypad available.
- The user granted Android's contact permission. The in-app list loaded 861 phone-number rows on this device. A nonsense search returned zero rows; selecting one entry returned to the keypad with a number and enabled Call. No contact names or numbers were written to this report, and no call was placed.
- Added a separate system phone-number picker path that does not need the broad contact permission. The final build opened the phone's external picker. Selecting a number from that picker and revoking permission while the app is away remain to be checked on the S24.
