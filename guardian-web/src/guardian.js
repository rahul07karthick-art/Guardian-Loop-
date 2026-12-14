const decode = value => Uint8Array.from(atob(value), c => c.charCodeAt(0))

export async function decryptAlert(envelope, base64Key) {
  const { schema_version, event_id, session_id, timestamp, event_type } = envelope
  if (event_type !== 'encrypted_alert') throw new Error('Unexpected guardian event')
  const header = { event_id, event_type, schema_version, session_id, timestamp }
  const key = await crypto.subtle.importKey('raw', decode(base64Key), 'AES-GCM', false, ['decrypt'])
  const data = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: decode(envelope.nonce), additionalData: new TextEncoder().encode(JSON.stringify(header)) }, key, decode(envelope.ciphertext))
  return JSON.parse(new TextDecoder().decode(data))
}

export function upsertIncident(events, event) {
  if (!event.event_id) return events
  const index = events.findIndex(item => item.event_id === event.event_id)
  return index < 0 ? [event, ...events] : events.map((item, i) => i === index ? event : item)
}

export async function connectGuardian(token, key, onUpdate, onStatus) {
  const headers = { Authorization: `Bearer ${token}` }
  const request = async (path, options) => {
    const response = await fetch(path, { ...options, headers })
    if (!response.ok) throw new Error(`${path}: ${response.status}`)
    return response.json()
  }
  const [history, sessions, grant] = await Promise.all([
    request('/api/v1/incidents'), request('/api/v1/guardian/sessions'), request('/api/v1/guardian/ws-ticket', { method: 'POST' })
  ])
  for (const envelope of history) onUpdate(await decryptAlert(envelope, key))
  onStatus(`Connected to bridge. ${sessions.sessions.length} active session(s).`)
  const url = new URL('/ws/guardian', location.href)
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
  url.searchParams.set('ticket', grant.ticket)
  const socket = new WebSocket(url)
  socket.onmessage = async message => {
    try {
      const event = JSON.parse(message.data)
      if (event.event_type === 'encrypted_alert') onUpdate(await decryptAlert(event, key))
    } catch { onStatus('Could not read a guardian event. Check the alert key.') }
  }
  socket.onclose = () => onStatus('Guardian connection closed. Reconnect to receive new alerts.')
  socket.onerror = () => onStatus('Guardian connection error.')
  return () => socket.close()
}
