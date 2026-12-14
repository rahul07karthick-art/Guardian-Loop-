package com.guardianshield.app

import org.junit.Assert.*
import org.junit.Test

class ContactNumberTest {
    @Test fun acceptsFormattedPhoneNumbers() {
        assertEquals("+919876543210", dialableContactNumber("+91 98765-43210"))
        assertEquals("112", dialableContactNumber("112"))
    }

    @Test fun rejectsExtensionsAndMalformedNumbers() {
        assertNull(dialableContactNumber("98765 ext 123"))
        assertNull(dialableContactNumber("98765,123"))
        assertNull(dialableContactNumber("91+98765"))
        assertNull(dialableContactNumber("12"))
    }
}
