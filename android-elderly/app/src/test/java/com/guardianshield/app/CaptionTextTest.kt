package com.guardianshield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class CaptionTextTest {
    @Test fun onlySamsungCaptionMessageViewsAreAccepted() {
        assertEquals("UNKNOWN_CALLER", captionSpeaker("com.samsung.android.incallui", "com.samsung.android.incallui:id/remote_message"))
        assertEquals("ELDERLY_USER", captionSpeaker("com.samsung.android.incallui", "com.samsung.android.incallui:id/local_message"))
        assertNull(captionSpeaker("com.samsung.android.incallui", "com.samsung.android.incallui:id/caller_name"))
        assertNull(captionSpeaker("com.other.app", "com.samsung.android.incallui:id/remote_message"))
    }

    @Test fun repeatedOrExtendedCaptionsDoNotResendOldWords() {
        assertEquals("Please send", captionDelta("", "Please send"))
        assertEquals("money", captionDelta("Please send", "Please send money"))
        assertNull(captionDelta("Please send money", "Please send money"))
        assertEquals("New sentence", captionDelta("Please send money", "New sentence"))
    }

    @Test fun onlyHighOrCriticalRiskCanInterruptCall() {
        assertEquals(false, shouldWarnDuringCall(50, "MODERATE"))
        assertEquals(true, shouldWarnDuringCall(50, "HIGH"))
        assertEquals(true, shouldWarnDuringCall(70, "CRITICAL"))
        assertEquals(false, shouldWarnDuringCall(49, "HIGH"))
    }

    @Test fun orderedCaptionBubblesKeepBothTurnsAndOnlyNewWords() {
        val tracker = CaptionTracker()
        val first = CaptionLine("UNKNOWN_CALLER", "Please send")
        val second = CaptionLine("UNKNOWN_CALLER", "a code")
        assertEquals(listOf(first, second), tracker.additions(listOf(first, second)).map { it.first })
        tracker.accept(first); tracker.accept(second)
        assertEquals(emptyList<CaptionLine>(), tracker.additions(listOf(first, second)))
        assertEquals(listOf(CaptionLine("UNKNOWN_CALLER", "money")), tracker.additions(
            listOf(CaptionLine("UNKNOWN_CALLER", "Please send money"), second)).map { it.second })
        assertEquals(listOf(CaptionLine("ELDERLY_USER", "No")),
            tracker.additions(listOf(second, CaptionLine("ELDERLY_USER", "No"))).map { it.second })
    }

    @Test fun rejectedCaptionCanBeRetriedWithoutLosingText() {
        val tracker = CaptionTracker()
        val line = CaptionLine("UNKNOWN_CALLER", "Send the code")
        assertEquals(listOf(line), tracker.additions(listOf(line)).map { it.second })
        assertEquals(listOf(line), tracker.additions(listOf(line)).map { it.second })
        tracker.accept(line)
        assertEquals(emptyList<CaptionLine>(), tracker.additions(listOf(line)))
    }
}
