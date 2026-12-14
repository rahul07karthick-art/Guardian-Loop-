# Guardian integration shell

Run `npm install` and `npm run dev` from this directory with the bridge at `127.0.0.1:8000`. Enter `GUARDIAN_TOKEN` and `GUARDIAN_ALERT_KEY` from the private guardian provisioning file. Credentials remain in browser memory. The shell fetches encrypted incident history, obtains a one-use WebSocket ticket, decrypts alerts in the browser, and deduplicates by event ID. The dashboard UI is deferred.

The Android Get help panel takes visual cues (dark call card and prominent call action) from the [MIT-licensed Dailer kit](https://github.com/codesks4/Dailer). No kit source code or assets are included.
