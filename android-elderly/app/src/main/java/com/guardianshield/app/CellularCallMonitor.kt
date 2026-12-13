package com.guardianshield.app

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.telephony.PhoneStateListener
import android.telephony.TelephonyCallback
import android.telephony.TelephonyManager

internal enum class CellularCallState { IDLE, RINGING, OFFHOOK, UNAVAILABLE }

internal fun cellularCallStateFromTelephony(state: Int): CellularCallState = when (state) {
    TelephonyManager.CALL_STATE_IDLE -> CellularCallState.IDLE
    TelephonyManager.CALL_STATE_RINGING -> CellularCallState.RINGING
    TelephonyManager.CALL_STATE_OFFHOOK -> CellularCallState.OFFHOOK
    else -> CellularCallState.UNAVAILABLE
}

internal fun canStartCallScan(callState: CellularCallState, paired: Boolean, connected: Boolean): Boolean =
    callState == CellularCallState.OFFHOOK && paired && connected

internal fun shouldEndScanSession(scanCreatedSession: Boolean): Boolean = scanCreatedSession

/** Observes cellular call state only while the app is foregrounded. */
internal class CellularCallMonitor(context: Context, private val onState: (CellularCallState) -> Unit) {
    private val app = context.applicationContext
    private val telephony = app.getSystemService(TelephonyManager::class.java)
    private var callback: TelephonyCallback? = null
    private var legacyListener: PhoneStateListener? = null

    fun start() {
        stop()
        if (telephony == null || !app.packageManager.hasSystemFeature(PackageManager.FEATURE_TELEPHONY) ||
            app.checkSelfPermission(Manifest.permission.READ_PHONE_STATE) != PackageManager.PERMISSION_GRANTED) {
            onState(CellularCallState.UNAVAILABLE)
            return
        }
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                val listener = object : TelephonyCallback(), TelephonyCallback.CallStateListener {
                    override fun onCallStateChanged(state: Int) = onState(cellularCallStateFromTelephony(state))
                }
                callback = listener
                telephony.registerTelephonyCallback(app.mainExecutor, listener)
            } else {
                @Suppress("DEPRECATION")
                val listener = object : PhoneStateListener() {
                    @Deprecated("Deprecated by Android; retained for API 26–30 support")
                    override fun onCallStateChanged(state: Int, phoneNumber: String?) {
                        onState(cellularCallStateFromTelephony(state))
                    }
                }
                legacyListener = listener
                @Suppress("DEPRECATION")
                telephony.listen(listener, PhoneStateListener.LISTEN_CALL_STATE)
            }
            onState(cellularCallStateFromTelephony(telephony.callState))
        } catch (_: SecurityException) {
            stop()
            onState(CellularCallState.UNAVAILABLE)
        } catch (_: RuntimeException) {
            stop()
            onState(CellularCallState.UNAVAILABLE)
        }
    }

    fun stop() {
        callback?.let { runCatching { telephony?.unregisterTelephonyCallback(it) } }
        callback = null
        legacyListener?.let {
            @Suppress("DEPRECATION")
            runCatching { telephony?.listen(it, PhoneStateListener.LISTEN_NONE) }
        }
        legacyListener = null
    }
}
