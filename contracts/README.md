# Shared event contract

All event messages use `schema_version: "1.0"` and the event formats in the project instructions. This bridge currently checks the envelope and required routing identifiers; JSON Schema validation is still to be added before module integration.

WebSocket clients must send `Authorization: Bearer <role token>` during the handshake. Browser clients need a future authenticated ticket flow. Use only on the isolated demo LAN; move to short-lived authenticated connection tickets and TLS before use on an untrusted network.
