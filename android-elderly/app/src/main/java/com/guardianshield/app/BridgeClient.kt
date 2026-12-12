package com.guardianshield.app

import android.content.Context
import android.os.Handler
import android.os.Looper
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
private class DeviceStore(context: Context) {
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
    val busy: Boolean = false, val guidance: String = "", val paired: Boolean = false, val sessionRequested: Boolean = false)

class BridgeClient(context: Context, private val update: (BridgeState) -> Unit) {
    private val main = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadScheduledExecutor()
    private val http = OkHttpClient.Builder().pingInterval(15, TimeUnit.SECONDS).callTimeout(15, TimeUnit.SECONDS).build()
    private val store = DeviceStore(context.applicationContext)
    private var saved = runCatching { store.read() }.getOrElse { JSONObject() }
    private var state = BridgeState(paired = saved.has("token"), sessionRequested = saved.has("session"))
    private var socket: WebSocket? = null
    private var generation = 0
    private var visible = false
    private var delay = 1L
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
    private fun request(path: String, body: JSONObject? = null, authenticated: Boolean = true): JSONObject {
        val builder = Request.Builder().url(saved.getString("url") + path)
        if (authenticated) builder.header("Authorization", "Bearer " + saved.getString("token"))
        if (body != null) builder.post(body.toString().toRequestBody("application/json".toMediaType()))
        return http.newCall(builder.build()).execute().use {
            if (it.code == 401 || it.code == 403) throw SecurityException("Pairing or credentials rejected")
            check(it.isSuccessful) { "Backend request failed" }
            JSONObject(it.body!!.string())
        }
    }
    fun pair(url: String, code: String) = enqueue {
        if (state.paired) return@enqueue
        emit(state.copy(busy = true, connection = "Pairing…"))
        try {
            val parsed = java.net.URI(url.trim().trimEnd('/'))
            require(parsed.scheme in listOf("http", "https") && parsed.host != null && parsed.rawUserInfo == null &&
                parsed.rawQuery == null && parsed.rawFragment == null && parsed.path.isNullOrEmpty())
            saved = JSONObject().put("url", parsed.toString()).put("device_id", UUID.randomUUID().toString())
            val result = request("/api/v1/pair", JSONObject().put("device_id", saved.getString("device_id")).put("pairing_code", code.trim()), false)
            saved.put("token", result.getString("device_token"))
            store.write(saved)
            emit(state.copy(paired = true, busy = false, connection = "Connecting…"))
            connect()
        } catch (_: Exception) {
            emit(state.copy(busy = false, connection = "Pairing failed. Check the address and use a fresh code."))
        }
    }
    fun foreground() = enqueue { visible = true; if (state.paired) connect() else emit(state) }
    fun background() = enqueue { visible = false; generation++; socket?.cancel(); socket = null; emit(state.copy(connection = "Connection paused", active = false)) }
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
            val status = request("/api/v1/session/status").getJSONObject("sessions")
            val id = saved.optString("session")
            if (id.isNotEmpty() && !status.has(id)) { saved.remove("session"); store.write(saved) }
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
                            "guardian_command" -> if (event.optString("session_id") == saved.optString("session") && event.optString("action") == "PLAY_WARNING")
                                emit(state.copy(guidance = "Pause and speak to someone you trust before sharing codes or sending money."))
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
