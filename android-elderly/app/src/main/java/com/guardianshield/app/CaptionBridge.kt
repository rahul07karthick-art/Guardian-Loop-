package com.guardianshield.app

import android.content.Context
import okhttp3.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.time.Instant
import java.util.UUID
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/** One authenticated, call-scoped bridge session. Caption text stays in memory only. */
internal class CaptionBridge(context: Context, private val status: (String) -> Unit, private val warning: (String) -> Unit) {
    private val store = DeviceStore(context.applicationContext)
    private val prefs = context.getSharedPreferences("caption_bridge", Context.MODE_PRIVATE)
    private val worker = Executors.newSingleThreadScheduledExecutor()
    private val http = OkHttpClient.Builder().followRedirects(false).followSslRedirects(false)
        .pingInterval(15, TimeUnit.SECONDS).callTimeout(15, TimeUnit.SECONDS).build()
    private var running = false
    private var ready = false
    private var sessionId = ""
    private var ownsSession = false
    private var origin = ""
    private var token = ""
    private var socket: WebSocket? = null
    private var sequence = 0L
    private var generation = 0
    private var retrySeconds = 1L
    private var callEpoch = 0

    private fun request(path: String, id: String) {
        val body = JSONObject().put("session_id", id).toString().toRequestBody("application/json".toMediaType())
        val call = Request.Builder().url(origin + path).header("Authorization", "Bearer $token").post(body).build()
        http.newCall(call).execute().use { check(it.isSuccessful) { "Bridge unavailable" } }
    }

    fun start() = worker.execute {
        if (running) return@execute
        running = true
        callEpoch++
        retrySeconds = 1
        attemptStart(callEpoch)
    }

    private fun attemptStart(epoch: Int) {
        if (!running || epoch != callEpoch) return
        try {
            val credential = store.read()
            origin = credential.getString("url")
            token = credential.getString("token")
            prefs.getString("pending_session", null)?.let { old ->
                request("/api/v1/session/end", old)
                prefs.edit().remove("pending_session").apply()
            }
            val existingSession = credential.optString("session")
            if (sessionId.isEmpty()) sessionId = existingSession.ifEmpty { UUID.randomUUID().toString() }
            if (existingSession.isEmpty()) {
                request("/api/v1/session/start", sessionId)
                ownsSession = true
                prefs.edit().putString("pending_session", sessionId).apply()
            }
            if (running) connect() else endSession()
        } catch (_: Exception) {
            status("Call protection unavailable: local bridge not connected. Retrying.")
            retryStart(epoch)
        }
    }

    private fun retryStart(epoch: Int) {
        worker.schedule({ attemptStart(epoch) }, retrySeconds, TimeUnit.SECONDS)
        retrySeconds = (retrySeconds * 2).coerceAtMost(30)
    }

    private fun connect() {
        if (!running) return
        ready = false
        val current = ++generation
        val url = origin.replaceFirst("https://", "wss://").replaceFirst("http://", "ws://") + "/ws/elderly"
        val request = Request.Builder().url(url).header("Authorization", "Bearer $token").build()
        socket = http.newWebSocket(request, object : WebSocketListener() {
            override fun onMessage(webSocket: WebSocket, text: String) { runCatching { worker.execute {
                if (!running || current != generation) return@execute
                runCatching {
                    val event = JSONObject(text)
                    when (event.optString("event_type")) {
                        "connection_state" -> {
                            val session = event.getJSONObject("sessions").optJSONObject(sessionId)
                            ready = session != null
                            sequence = session?.optLong("sequence", sequence) ?: sequence
                            retrySeconds = 1
                            status(if (ready) "Call captions: waiting for Samsung text." else "Call protection unavailable: session not active.")
                        }
                        "risk_update" -> if (ready && event.optString("session_id") == sessionId &&
                            shouldWarnDuringCall(event.optInt("risk_score"), event.optString("risk_level"))) {
                            warning(event.optString("recommended_action").take(240).ifBlank { "Pause and contact someone you trust." })
                        }
                        "error" -> {
                            ready = false
                            status("Call protection unavailable: caption processor did not accept data. Retrying.")
                            webSocket.close(1012, null)
                        }
                    }
                }
            } } }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { reconnect(current) }
            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) { reconnect(current) }
        })
    }

    private fun reconnect(current: Int) { runCatching { worker.execute {
        if (!running || current != generation) return@execute
        ready = false
        status("Call protection unavailable: reconnecting to local bridge.")
        worker.schedule({ if (running && current == generation) connect() }, retrySeconds, TimeUnit.SECONDS)
        retrySeconds = (retrySeconds * 2).coerceAtMost(30)
    } } }

    fun send(speaker: String, text: String, accepted: (Boolean) -> Unit) = worker.execute {
        if (!running || !ready || text.isBlank() || text.length > 2000) { accepted(false); return@execute }
        val ws = socket ?: run { accepted(false); return@execute }
        if (ws.queueSize() > 64000) { status("Call protection unavailable: local bridge is slow."); accepted(false); return@execute }
        val event = JSONObject().put("schema_version", "1.0").put("event_type", "transcript")
            .put("session_id", sessionId).put("sequence", ++sequence).put("timestamp", Instant.now().toString())
            .put("speaker", speaker).put("source", "SAMSUNG_CAPTIONS").put("language", "und").put("text", text)
            .put("confidence", 0.0).put("is_final", true)
        val sent = ws.send(event.toString())
        accepted(sent)
        if (sent) status("Caption sent to local bridge. No scam warning received yet.")
    }

    private fun endSession() {
        if (sessionId.isEmpty()) return
        if (ownsSession) runCatching { request("/api/v1/session/end", sessionId) }
            .onSuccess { prefs.edit().remove("pending_session").apply() }
        sessionId = ""
        ownsSession = false
    }

    fun stop() = worker.execute {
        running = false
        callEpoch++
        ready = false
        generation++
        socket?.close(1000, null)
        socket = null
        endSession()
        status("Call ended. Caption monitoring off.")
    }

    fun close() {
        stop()
        worker.execute {
            http.dispatcher.executorService.shutdown()
            http.connectionPool.evictAll()
        }
        worker.shutdown()
    }
}
