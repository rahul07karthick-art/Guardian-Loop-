package com.guardianshield.app

import android.telephony.TelephonyManager
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class CallScanPolicyTest {
    @Test fun mapsCellularCallStatesWithoutTreatingRingingAsActive() {
        assertEquals(CellularCallState.IDLE, cellularCallStateFromTelephony(TelephonyManager.CALL_STATE_IDLE))
        assertEquals(CellularCallState.RINGING, cellularCallStateFromTelephony(TelephonyManager.CALL_STATE_RINGING))
        assertEquals(CellularCallState.OFFHOOK, cellularCallStateFromTelephony(TelephonyManager.CALL_STATE_OFFHOOK))
        assertEquals(CellularCallState.UNAVAILABLE, cellularCallStateFromTelephony(-1))
    }

    @Test fun scanRequiresOffhookPairedConnectedState() {
        assertTrue(canStartCallScan(CellularCallState.OFFHOOK, paired = true, connected = true))
        assertFalse(canStartCallScan(CellularCallState.IDLE, paired = true, connected = true))
        assertFalse(canStartCallScan(CellularCallState.RINGING, paired = true, connected = true))
        assertFalse(canStartCallScan(CellularCallState.OFFHOOK, paired = false, connected = true))
        assertFalse(canStartCallScan(CellularCallState.OFFHOOK, paired = true, connected = false))
    }

    @Test fun scanStopEndsOnlySessionCreatedForThatScan() {
        assertTrue(shouldEndScanSession(scanCreatedSession = true))
        assertFalse(shouldEndScanSession(scanCreatedSession = false))
    }
}
