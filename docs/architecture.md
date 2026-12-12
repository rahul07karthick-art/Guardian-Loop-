# Architecture

## Current shape

The repository is organized around four independently developed modules: speech (`backend/audio`), scam intelligence (`backend/intelligence`), the Android/backend bridge (`android-elderly`, `backend/bridge`), and the guardian dashboard (`guardian-web`). Only the bridge and Android UI skeleton exist on `main` at this stage.

For the first integration, finalized transcript events flow from the elderly client to the AI WebSocket. Risk events flow from the AI client to the bridge, which stores an incident record and broadcasts the event to elderly and guardian clients. Guardian commands flow back to the elderly client. The shared event fields are described by JSON Schema files under `contracts/`.

## Boundaries and current limits

- Speech recognition and scam analysis are separate clients; the bridge does not perform AI inference.
- Android now pairs by one-time code, stores its credential using Keystore encryption, and connects to session HTTP endpoints and warning WebSocket.
- The bridge uses provisioned elderly credentials and environment-provided AI/guardian tokens; WebSockets require an Authorization header.
- Pairing accepts one pre-provisioned code once per database. It provisions an elderly device credential; Android scans QR enrollment codes and asks the user to review the address.
- SQLite stores risk event JSON and is expected to receive only events with redacted evidence. The bridge validates schemas but does not redact content itself.
- Use only on a controlled local demo network. TLS, encrypted alert payloads, short-lived WebSocket tickets, and stronger device/session authorization are not implemented yet.

## Event flow

```text
Android / audio source -> transcript -> AI analysis -> risk event
          ^                                      |         |
          +---------- guardian command ----------+         +-> incident history
          +---------------- warning broadcast ------------+-> guardian WebSocket
```
