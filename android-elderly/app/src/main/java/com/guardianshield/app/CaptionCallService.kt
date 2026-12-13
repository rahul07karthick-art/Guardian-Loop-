package com.guardianshield.app

import android.Manifest
import android.accessibilityservice.AccessibilityService
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.telephony.PhoneStateListener
import android.telephony.TelephonyManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo

/** Optional Samsung-only caption reader. Never reads non-caption text or stores conversation text. */
class CaptionCallService : AccessibilityService() {
    private val main = Handler(Looper.getMainLooper())
    private lateinit var bridge: CaptionBridge
    private lateinit var telephony: TelephonyManager
    private lateinit var notifications: NotificationManager
    private lateinit var modePrefs: SharedPreferences
    private var inCall = false
    private var latest = emptyList<CaptionLine>()
    private val tracker = CaptionTracker()
    private var pending: Runnable? = null
    private val statusChannel = "guardian_caption_status"
    private val warningChannel = "guardian_caption_warning"
    private var captionSeen = false
    private var callGeneration = 0
    private var callStartedAt = 0L
    private var phoneListenerRegistered = false
    private val modeListener = SharedPreferences.OnSharedPreferenceChangeListener { _, key ->
        if (key == "scan_requested") main.post {
            if (modePrefs.getBoolean("scan_requested", false) && telephony.callState == TelephonyManager.CALL_STATE_OFFHOOK) beginCall()
            else if (!modePrefs.getBoolean("scan_requested", false)) endCall()
        }
    }
    private val listener = object : PhoneStateListener() {
        @Deprecated("Telephony callback compatibility for Android 8+")
        override fun onCallStateChanged(state: Int, phoneNumber: String?) {
            if (state == TelephonyManager.CALL_STATE_OFFHOOK && modePrefs.getBoolean("scan_requested", false)) beginCall()
            else if (state != TelephonyManager.CALL_STATE_OFFHOOK) endCall()
        }
    }

    override fun onServiceConnected() {
        bridge = CaptionBridge(this, { message -> main.post {
            if (inCall) {
                val noCaptions = message == "Call captions: waiting for Samsung text." && !captionSeen &&
                    SystemClock.elapsedRealtime() - callStartedAt >= 15000
                showStatus(if (noCaptions) "No call captions detected. Protection unavailable; tap Samsung Call Captions." else message)
                if (message == "Call captions: waiting for Samsung text.") {
                    flushCaptions()
                }
            }
        } }, { _ ->
            main.post { if (inCall) showWarning() }
        })
        telephony = getSystemService(Context.TELEPHONY_SERVICE) as TelephonyManager
        notifications = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        modePrefs = getSharedPreferences("caption_mode", MODE_PRIVATE)
        modePrefs.registerOnSharedPreferenceChangeListener(modeListener)
        notifications.createNotificationChannel(NotificationChannel(statusChannel, "Call caption status", NotificationManager.IMPORTANCE_LOW))
        notifications.createNotificationChannel(NotificationChannel(warningChannel, "Scam warnings", NotificationManager.IMPORTANCE_HIGH))
        ensurePhoneListener()
        if (modePrefs.getBoolean("scan_requested", false) && telephony.callState == TelephonyManager.CALL_STATE_OFFHOOK) beginCall()
    }

    private fun ensurePhoneListener() {
        if (!phoneListenerRegistered && checkSelfPermission(Manifest.permission.READ_PHONE_STATE) == PackageManager.PERMISSION_GRANTED) {
            @Suppress("DEPRECATION")
            telephony.listen(listener, PhoneStateListener.LISTEN_CALL_STATE)
            phoneListenerRegistered = true
        } else if (!phoneListenerRegistered) modePrefs.edit().putString("status", "Call captions unavailable: phone-state permission is off.").apply()
    }

    private fun canNotify(): Boolean = Build.VERSION.SDK_INT < 33 ||
        checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    private fun beginCall() {
        if (inCall) return
        if (!Build.MANUFACTURER.equals("samsung", ignoreCase = true) || !modePrefs.getBoolean("scan_requested", false)) return
        if (!canNotify()) {
            modePrefs.edit().putString("status", "Call captions unavailable: notification permission is off.").apply()
            return
        }
        inCall = true
        val current = ++callGeneration
        callStartedAt = SystemClock.elapsedRealtime()
        latest = emptyList(); tracker.reset(); captionSeen = false
        showStatus("Waiting for Samsung Call Captions. Tap Call Captions in Phone.")
        bridge.start()
        main.postDelayed({ if (inCall && current == callGeneration && !captionSeen) showStatus("No call captions detected. Protection unavailable; tap Samsung Call Captions.") }, 15000)
    }

    private fun endCall() {
        if (!inCall) return
        flushCaptions()
        inCall = false
        callGeneration++
        pending?.let(main::removeCallbacks)
        pending = null; latest = emptyList(); tracker.reset(); captionSeen = false
        bridge.stop()
        notifications.cancel(1153)
        notifications.cancel(1154)
        modePrefs.edit().putString("status", "Call ended. Caption monitoring off.").apply()
        modePrefs.edit().putBoolean("scan_requested", false).apply()
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent) {
        ensurePhoneListener()
        if (!inCall || event.packageName?.toString() != "com.samsung.android.incallui") return
        val root = rootInActiveWindow?.takeIf { it.packageName?.toString() == "com.samsung.android.incallui" } ?: return
        val nodes = ArrayDeque<AccessibilityNodeInfo>().apply { add(root) }
        var inspected = 0
        val found = mutableListOf<CaptionLine>()
        while (nodes.isNotEmpty() && inspected++ < 500) {
            val node = nodes.removeFirst()
            val speaker = captionSpeaker(node.packageName?.toString(), node.viewIdResourceName)
            val text = if (speaker != null) node.text?.toString() else null
            if (speaker != null && !text.isNullOrBlank() && text.length <= 2000) found.add(CaptionLine(speaker, text.trim()))
            for (index in 0 until node.childCount) node.getChild(index)?.let(nodes::add)
        }
        if (found.isEmpty() && latest.isNotEmpty()) {
            pending?.let(main::removeCallbacks)
            pending = null
            latest = emptyList()
            showStatus("Call captions unavailable. Turn on Samsung Call Captions to resume.")
        } else if (found.isNotEmpty() && found != latest) {
            captionSeen = true
            latest = found
            pending?.let(main::removeCallbacks)
            pending = Runnable { pending = null; flushCaptions() }.also { main.postDelayed(it, 2000) }
        }
    }

    private fun flushCaptions() {
        if (!inCall) return
        tracker.additions(latest).forEach { (source, delta) ->
            bridge.send(delta.speaker, delta.text) { accepted -> main.post {
                if (accepted) tracker.accept(source)
                else if (inCall && source in latest && pending == null) {
                    pending = Runnable { pending = null; flushCaptions() }.also { main.postDelayed(it, 2000) }
                }
            } }
        }
    }

    private fun showStatus(message: String) {
        modePrefs.edit().putString("status", message).apply()
        if (!canNotify()) return
        notifications.notify(1153, Notification.Builder(this, statusChannel)
            .setSmallIcon(android.R.drawable.ic_menu_info_details).setContentTitle("Guardian Shield call captions")
            .setContentText(message).setVisibility(Notification.VISIBILITY_PRIVATE).setOngoing(true).build())
    }

    private fun showWarning() {
        if (!canNotify()) return
        notifications.notify(1154, Notification.Builder(this, warningChannel)
            .setSmallIcon(android.R.drawable.ic_dialog_alert).setContentTitle("Possible scam warning")
            .setContentText("Do not share codes, passwords, or money. Pause and contact someone you trust.")
            .setVisibility(Notification.VISIBILITY_PRIVATE).setAutoCancel(true).build())
    }

    override fun onInterrupt() = Unit
    override fun onDestroy() {
        endCall()
        modePrefs.unregisterOnSharedPreferenceChangeListener(modeListener)
        if (::telephony.isInitialized && phoneListenerRegistered) {
            @Suppress("DEPRECATION")
            telephony.listen(listener, PhoneStateListener.LISTEN_NONE)
        }
        if (::bridge.isInitialized) bridge.close()
        super.onDestroy()
    }
}
