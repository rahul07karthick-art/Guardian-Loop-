import React, { useState } from 'react'
import { createRoot } from 'react-dom/client'
import { connectGuardian, upsertIncident } from './guardian.js'

function App() {
  const [token, setToken] = useState('')
  const [key, setKey] = useState('')
  const [events, setEvents] = useState([])
  const [status, setStatus] = useState('Enter guardian credentials to connect.')
  const [disconnect, setDisconnect] = useState(null)
  async function connect(event) {
    event.preventDefault()
    disconnect?.()
    setEvents([])
    setStatus('Connecting…')
    try {
      const close = await connectGuardian(token, key, item => setEvents(current => upsertIncident(current, item)), setStatus)
      setDisconnect(() => close)
    }
    catch (error) { setStatus(`Connection failed: ${error.message}`) }
  }
  return <main style={{ fontFamily: 'system-ui', maxWidth: 620, margin: '2rem auto', padding: 20 }}>
    <h1>Guardian connection</h1><p>This integration shell receives encrypted incidents. Dashboard screens will follow.</p>
    <form onSubmit={connect}><label>Guardian token <input type="password" required value={token} onChange={e => setToken(e.target.value)} /></label><br />
      <label>Alert key <input type="password" required value={key} onChange={e => setKey(e.target.value)} /></label><br />
      <button type="submit">Connect</button></form><p role="status">{status}</p>
    <p>{events.length} unique incident(s) received</p>
  </main>
}
createRoot(document.getElementById('root')).render(<App />)
