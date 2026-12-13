package com.guardianshield.app

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import okhttp3.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.security.KeyStore
import java.util.UUID
import java.time.Instant
import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Credentials are encrypted with a non-exportable Android Keystore key. */
internal class DeviceStore(context: Context) {
    private val prefs = context.getSharedPreferences("bridge", Context.MODE_PRIVATE)
    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        return (store.getKey("device", null) as? SecretKey) ?: KeyGenerator.getInstance("AES", "AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder("device", KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setKeySize(256).setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
        }.generateKey()
    }
    fun read(): JSONObject {
        val saved = prefs.getString("credential", null) ?: return JSONObject()
        val parts = saved.split(":")
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, Base64.decode(parts[0], Base64.NO_WRAP)))
        return JSONObject(String(cipher.doFinal(Base64.decode(parts[1], Base64.NO_WRAP)), Charsets.UTF_8))
    }
    fun write(value: JSONObject) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val encrypted = cipher.doFinal(value.toString().toByteArray(Charsets.UTF_8))
        check(prefs.edit().putString("credential", Base64.encodeToString(cipher.iv, Base64.NO_WRAP) + ":" +
            Base64.encodeToString(encrypted, Base64.NO_WRAP)).commit())
    }
}

data class BridgeState(val connection: String = "Not paired", val active: Boolean = false,
    val busy: Boolean = false, val guidance: String = "", val paired: Boolean = false, val sessionRequested: Boolean = false,
    val settingsUnlocked: Boolean = false, val settingsMessage: String = "", val trustedName: String = "", val trustedPhone: String = "", val hasTrustedContact: Boolean = false, val notice: String = "")

data class TranscriptCaption(val sessionId: String, val speaker: String, val language: String, val text: String)

class BridgeClient(context: Context, private val update: (BridgeState) -> Unit,
    private val transcriptUpdate: (TranscriptCaption) -> Unit = {}) {
    private val main = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadScheduledExecutor()
    private val http = OkHttpClient.Builder().followRedirects(false).followSslRedirects(false)
        .pingInterval(15, TimeUnit.SECONDS).callTimeout(15, TimeUnit.SECONDS).build()
    private val store = DeviceStore(context.applicationContext)
    private var saved = runCatching { store.read() }.getOrElse { JSONObject() }
    @Volatile private var trustedDialNumber: String? = saved.optString("trusted_phone").takeIf { validTrustedContact(saved.optString("trusted_name"), it) }
    private var state = BridgeState(paired = saved.has("token"), sessionRequested = saved.has("session"), hasTrustedContact = validTrustedContact(saved.optString("trusted_name"), saved.optString("trusted_phone")))
    private var socket: WebSocket? = null
    private var generation = 0
    private var visible = false
    private var delay = 1L
    private var settingsExpiresAt = 0L
    private data class AudioConnection(val socket: WebSocket, val sessionId: String)
    @Volatile private var audioConnection: AudioConnection? = null
    private val audioSequence = AtomicLong(0)

    fun sendAudio(bytes: ByteArray): Boolean {
        val connection = audioConnection ?: return false
        if (connection.socket.queueSize() > 64000) return false
        val event = JSONObject().put("schema_version", "1.0").put("event_type", "audio_chunk")
            .put("session_id", connection.sessionId).put("sequence", audioSequence.incrementAndGet())
            .put("timestamp", Instant.now().toString()).put("encoding", "pcm_s16le")
            .put("sample_rate", 16000).put("channels", 1)
            .put("audio_base64", Base64.encodeToString(bytes, Base64.NO_WRAP))
        return connection.socket.send(event.toString())
    }

    private fun enqueue(action: () -> Unit) {
        runCatching { worker.execute(action) } // Socket callbacks may arrive after activity destruction.
    }
    private fun emit(value: BridgeState) {
        audioConnection = if (value.active && socket != null) AudioConnection(socket!!, saved.optString("session")) else null
        state = value; main.post { update(value) } }
    private fun requestAt(origin: String, token: String?, path: String, body: JSONObject? = null): JSONObject {
        val builder = Request.Builder().url(origin + path)
        if (token != null) builder.header("Authorization", "Bearer $token")
        if (body != null) builder.post(body.toString().toRequestBody("application/json".toMediaType()))
        return http.newCall(builder.build()).execute().use {
            if (it.code == 401 || it.code == 403) throw SecurityException("Pairing or credentials rejected")
            check(it.isSuccessful) { "Backend request failed" }
            JSONObject(it.body!!.string())
        }
    }
    private fun request(path: String, body: JSONObject? = null): JSONObject = requestAt(saved.getString("url"), saved.getString("token"), path, body)

    private fun bridgeOrigin(value: String): String {
        val uri = java.net.URI(value.trim().trimEnd('/'))
        require(uri.scheme in listOf("http", "https") && uri.host != null && uri.rawUserInfo == null &&
            uri.rawQuery == null && uri.rawFragment == null && uri.path.isNullOrEmpty())
        return uri.toString()
    }

    fun pair(url: String, code: String) = enqueue {
        generation++
        socket?.cancel()
        socket = null
        emit(state.copy(active = false, busy = true, connection = "Pairing…"))
        val previous = JSONObject(saved.toString())
        var serverRotated = false
        try {
            val origin = bridgeOrigin(url)
            require(code.trim().length in 8..128)
            val candidate = JSONObject().put("url", origin).put("device_id", UUID.randomUUID().toString())
            val paired = requestAt(origin, null, "/api/v1/pair", JSONObject().put("device_id", candidate.getString("device_id")).put("pairing_code", code.trim()))
            serverRotated = true
            val token = paired.getString("device_token")
            val status = requestAt(origin, token, "/api/v1/session/status")
            val installationId = status.getString("installation_id")
            val sessionIds = status.getJSONObject("sessions").keys().asSequence().toList()
            val handover = pairingHandover(previous.has("token"), previous.optString("installation_id").ifEmpty { null }, previous.optString("session").ifEmpty { null }, installationId, sessionIds)
            candidate.put("token", token).put("installation_id", installationId)
            handover.sessionId?.let { candidate.put("session", it) }
            if (handover.sessionId != null && handover.sessionId == previous.optString("session") && previous.optBoolean("pending_stop")) candidate.put("pending_stop", true)
            if (handover.clearContact) { candidate.remove("trusted_name"); candidate.remove("trusted_phone") }
            if (previous.has("trusted_name") && !handover.clearContact) candidate.put("trusted_name", previous.getString("trusted_name"))
            if (previous.has("trusted_phone") && !handover.clearContact) candidate.put("trusted_phone", previous.getString("trusted_phone"))
            store.write(candidate)
            saved = candidate
            trustedDialNumber = candidate.optString("trusted_phone").takeIf { validTrustedContact(candidate.optString("trusted_name"), it) }
            var cleanup = handover.cleanupNotice
            if (handover.endOldSession) {
                try {
                    requestAt(bridgeOrigin(previous.getString("url")), previous.getString("token"), "/api/v1/session/end", JSONObject().put("session_id", previous.getString("session")))
                } catch (_: Exception) { cleanup = true }
            }
            emit(state.copy(paired = true, busy = false, connection = "Connecting…", sessionRequested = candidate.has("session"), guidance = "",
                hasTrustedContact = validTrustedContact(candidate.optString("trusted_name"), candidate.optString("trusted_phone")),
                notice = if (cleanup) "The previous bridge may still have an active session. End it on that bridge when available." else ""))
            connect()
        } catch (_: Exception) {
            val message = if (serverRotated) "The bridge accepted pairing but secure recovery did not finish. Ask your guardian for a fresh code." else "Pairing failed. Check the address and use a fresh code."
            emit(state.copy(busy = false, paired = previous.has("token"), connection = message))
            if (previous.has("token") && !serverRotated && visible) connect()
        }
    }
    fun unlockSettings(qrOrigin: String, code: String) = enqueue {
        try {
            require(bridgeOrigin(qrOrigin) == saved.getString("url"))
            request("/api/v1/settings/unlock", JSONObject().put("unlock_code", code.trim()))
            settingsExpiresAt = SystemClock.elapsedRealtime() + TimeUnit.MINUTES.toMillis(5)
            emit(state.copy(settingsUnlocked = true, settingsMessage = "Settings unlocked for five minutes.", trustedName = saved.optString("trusted_name"), trustedPhone = saved.optString("trusted_phone")))
            worker.schedule({ if (settingsExpiresAt <= SystemClock.elapsedRealtime()) lockSettingsInternal("Settings locked after five minutes." ) }, 5, TimeUnit.MINUTES)
        } catch (_: Exception) {
            emit(state.copy(settingsUnlocked = false, settingsMessage = "Settings code expired or belongs to a different bridge. Ask your guardian for a new code."))
        }
    }
    fun saveTrustedContact(name: String, phone: String) = enqueue {
        if (!state.settingsUnlocked || SystemClock.elapsedRealtime() >= settingsExpiresAt) {
            lockSettingsInternal("Unlock settings before saving.")
            return@enqueue
        }
        val cleanName = name.trim()
        val cleanPhone = phone.trim()
        if ((cleanName.isEmpty()) != (cleanPhone.isEmpty()) || (cleanName.isNotEmpty() && !validTrustedContact(cleanName, cleanPhone))) {
            emit(state.copy(settingsMessage = "Enter a name and a valid phone number, or clear both fields."))
            return@enqueue
        }
        try {
            val candidate = JSONObject(saved.toString())
            if (cleanName.isEmpty()) { candidate.remove("trusted_name"); candidate.remove("trusted_phone") }
            else candidate.put("trusted_name", cleanName).put("trusted_phone", cleanPhone)
            store.write(candidate)
            saved = candidate
            trustedDialNumber = cleanPhone.ifEmpty { null }
            lockSettingsInternal("Trusted contact saved securely.")
            emit(state.copy(hasTrustedContact = cleanName.isNotEmpty()))
        } catch (_: Exception) {
            emit(state.copy(settingsMessage = "Could not save settings securely. Try again."))
        }
    }
    private fun lockSettingsInternal(message: String) {
        settingsExpiresAt = 0L
        emit(state.copy(settingsUnlocked = false, settingsMessage = message, trustedName = "", trustedPhone = ""))
    }
    fun lockSettings() = enqueue { lockSettingsInternal("Settings locked.") }
    fun trustedPhoneForDial(): String? = trustedDialNumber
    fun foreground() = enqueue { visible = true; if (state.paired) connect() else emit(state) }
    fun background() = enqueue { visible = false; generation++; socket?.cancel(); socket = null; lockSettingsInternal("Settings locked while the app was in the background."); emit(state.copy(connection = "Connection paused", active = false)) }
    private fun connect() {
        if (!visible) return
        generation++
        val current = generation
        socket?.cancel()
        socket = null
        emit(state.copy(connection = "Connecting…", active = false))
        try {
            // Retry an interrupted stop before opening the warning stream.
            if (saved.optBoolean("pending_stop")) {
                request("/api/v1/session/end", JSONObject().put("session_id", saved.getString("session")))
                saved.remove("session"); saved.remove("pending_stop"); store.write(saved)
            }
            val statusResponse = request("/api/v1/session/status")
            val installationId = statusResponse.getString("installation_id")
            val oldInstallation = saved.optString("installation_id")
            val sessions = statusResponse.getJSONObject("sessions")
            if (oldInstallation.isNotEmpty() && oldInstallation != installationId) {
                saved.remove("session"); saved.remove("trusted_name"); saved.remove("trusted_phone")
                trustedDialNumber = null
                state = state.copy(notice = "Bridge identity changed. Ask your guardian to pair this device again.", hasTrustedContact = false)
            }
            if (oldInstallation != installationId) { saved.put("installation_id", installationId); store.write(saved) }
            val id = saved.optString("session")
            if (id.isNotEmpty() && !sessions.has(id)) { saved.remove("session"); store.write(saved) }
            val req = Request.Builder().url(saved.getString("url") + "/ws/elderly")
                .header("Authorization", "Bearer " + saved.getString("token")).build()
            socket = http.newWebSocket(req, object : WebSocketListener() {
                override fun onOpen(webSocket: WebSocket, response: Response) { /* Wait for server state before showing connected. */ }
                override fun onMessage(webSocket: WebSocket, text: String) { enqueue {
                    if (current != generation || !visible) return@enqueue
                    runCatching {
                        val event = JSONObject(text)
                        when (event.optString("event_type")) {
                            "connection_state" -> {
                                delay = 1
                                val sessions = event.getJSONObject("sessions")
                                val active = sessions.has(saved.optString("session"))
                                audioSequence.set(sessions.optJSONObject(saved.optString("session"))?.optLong("audio_sequence", 0) ?: 0)
                                emit(state.copy(connection = "Connected", active = active, sessionRequested = saved.has("session"), guidance = if (active) state.guidance else ""))
                                event.optJSONObject("latest_risk")?.let { risk(it) }
                            }
                            "error" -> { audioConnection = null; emit(state.copy(active = false, guidance = "Audio processing unavailable. Stop and check the local AI processor.")) }
                            "risk_update" -> risk(event)
                            "transcript" -> if (event.optString("session_id") == saved.optString("session")) {
                                val text = event.optString("text").trim()
                                if (text.isNotEmpty()) main.post {
                                    transcriptUpdate(TranscriptCaption(saved.optString("session"), event.optString("speaker", "UNKNOWN"), event.optString("language"), text))
                                }
                            }
                            "guardian_command" -> if (state.active) {
                                val message = guardianMessage(saved.optString("session"), GuardianCommand(event.optString("session_id"), event.optString("action")))
                                if (message != null) emit(state.copy(guidance = message))
                            }
                        }
                    }
                } }
                override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { enqueue {
                    if (current == generation) retry(response?.code == 401 || response?.code == 403)
                } }
                override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { webSocket.close(code, null) }
                override fun onClosed(webSocket: WebSocket, code: Int, reason: String) { enqueue { if (current == generation) retry(code == 4403) } }
            })
        } catch (e: Exception) { retry(e is SecurityException) }
    }
    private fun risk(event: JSONObject) {
        if (event.optString("session_id") == saved.optString("session") && event.optInt("risk_score") >= 50)
            emit(state.copy(guidance = event.optString("recommended_action", "Pause and contact someone you trust.")))
    }
    private fun retry(authFailure: Boolean) {
        emit(state.copy(connection = if (authFailure) "Device authorization failed. Contact your guardian." else "Disconnected. Retrying… Guardian delivery unavailable.", active = false, busy = false))
        if (!visible || authFailure) return
        val current = generation
        worker.schedule({ if (visible && current == generation) connect() }, delay, TimeUnit.SECONDS)
        delay = (delay * 2).coerceAtMost(30)
    }
    fun ensureSessionForScan(onReady: (ready: Boolean, createdByScan: Boolean) -> Unit) = enqueue {
        if (state.active) {
            main.post { onReady(true, false) }
            return@enqueue
        }
        if (!visible || !state.paired || state.connection != "Connected" || state.busy) {
            main.post { onReady(false, false) }
            return@enqueue
        }
        val hadSavedSession = saved.has("session")
        val id = saved.optString("session").ifEmpty { UUID.randomUUID().toString() }
        try {
            if (!hadSavedSession) audioSequence.set(0)
            saved.put("session", id).remove("pending_stop")
            store.write(saved)
            request("/api/v1/session/start", JSONObject().put("session_id", id))
            emit(state.copy(active = true, sessionRequested = true, busy = false, guidance = ""))
            main.post { onReady(true, !hadSavedSession) }
        } catch (_: Exception) {
            if (!hadSavedSession) {
                saved.remove("session")
                runCatching { store.write(saved) }
            }
            emit(state.copy(active = false, busy = false, connection = "Could not start a secure session."))
            main.post { onReady(false, false) }
        }
    }
    fun session(start: Boolean) = enqueue {
        emit(state.copy(busy = true))
        try {
            val id = saved.optString("session").ifEmpty { UUID.randomUUID().toString() }
            if (!saved.has("session")) audioSequence.set(0)
            saved.put("session", id)
            if (!start) saved.put("pending_stop", true)
            store.write(saved)
            request(if (start) "/api/v1/session/start" else "/api/v1/session/end", JSONObject().put("session_id", id))
            if (!start) { saved.remove("session"); saved.remove("pending_stop") }
            store.write(saved)
            emit(state.copy(active = start, sessionRequested = start, busy = false, guidance = ""))
        } catch (e: Exception) { generation++; socket?.cancel(); retry(e is SecurityException) }
    }
    fun close() { enqueue { visible = false; generation++; socket?.cancel(); http.dispatcher.executorService.shutdown(); http.connectionPool.evictAll(); worker.shutdown() } }
}
