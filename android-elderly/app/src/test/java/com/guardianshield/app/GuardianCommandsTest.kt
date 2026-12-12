package com.guardianshield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class GuardianCommandsTest {
    @Test fun trustedContactRejectsUnsafePhoneInputs() {
        assertTrue(validTrustedContact("Sam", "+1 (555) 123-4567"))
        assertFalse(validTrustedContact("Sam", "javascript:alert(1)"))
        assertFalse(validTrustedContact("Sam", "5551234 ext 2"))
        assertFalse(validTrustedContact("\nSam", "5551234567"))
    }

    @Test fun remoteHelpIsFixedSessionScopedTextAndNeverStartsCall() {
        assertNull(guardianMessage("old-session", GuardianCommand("active-session", "CONTACT_ELDERLY")))
        assertEquals("Your guardian asks you to contact them using a phone number you already know.", guardianMessage("active-session", GuardianCommand("active-session", "CONTACT_ELDERLY")))
        assertEquals("Pause and speak to someone you trust before sharing codes or sending money.", guardianMessage("active-session", GuardianCommand("active-session", "PLAY_WARNING")))
        assertEquals("Pause the conversation. Do not share codes, passwords, or send money. Ask someone you trust for help.", guardianMessage("active-session", GuardianCommand("active-session", "SEND_SAFETY_GUIDANCE")))
        assertNull(guardianMessage("active-session", GuardianCommand("active-session", "ACKNOWLEDGE_ALERT")))
    }

    @Test fun pairingAdoptsOnlyForFreshOrKnownSameBridge() {
        assertEquals("only-session", pairingHandover(false, null, null, "bridge-a", listOf("only-session")).sessionId)
        val alias = pairingHandover(true, "bridge-a", "saved-session", "bridge-a", listOf("saved-session"))
        assertEquals("saved-session", alias.sessionId)
        assertFalse(alias.clearContact)
        val different = pairingHandover(true, "bridge-a", "saved-session", "bridge-b", listOf("new-session"))
        assertNull(different.sessionId)
        assertTrue(different.clearContact)
        assertTrue(different.endOldSession)
        val unknown = pairingHandover(true, null, "legacy-session", "bridge-b", listOf("new-session"))
        assertNull(unknown.sessionId)
        assertFalse(unknown.endOldSession)
        assertTrue(unknown.cleanupNotice)
    }
}
