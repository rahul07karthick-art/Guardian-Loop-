package com.guardianshield.app

internal data class GuardianCommand(val sessionId: String, val action: String)
internal data class PairingHandover(val sessionId: String?, val clearContact: Boolean, val endOldSession: Boolean, val cleanupNotice: Boolean)

internal fun pairingHandover(previouslyPaired: Boolean, oldInstallationId: String?, oldSessionId: String?, newInstallationId: String, activeSessionIds: List<String>): PairingHandover {
    val knownDifferent = !oldInstallationId.isNullOrEmpty() && oldInstallationId != newInstallationId
    if (!previouslyPaired) return PairingHandover(activeSessionIds.singleOrNull(), true, false, false)
    if (oldInstallationId == newInstallationId) {
        val session = oldSessionId?.takeIf(activeSessionIds::contains) ?: activeSessionIds.singleOrNull()
        return PairingHandover(session, false, false, false)
    }
    val oldSession = oldSessionId?.takeIf(String::isNotEmpty)
    return PairingHandover(null, true, knownDifferent && oldSession != null, oldSession != null && !knownDifferent)
}

internal fun validTrustedContact(name: String, phone: String): Boolean {
    val cleanName = name.trim()
    val cleanPhone = phone.trim()
    val digits = cleanPhone.count(Char::isDigit)
    return cleanName.isNotEmpty() && cleanName.length <= 80 && name.none(Char::isISOControl) &&
        cleanPhone.length in 7..24 && digits in 7..15 && Regex("^\\+?[0-9][0-9 ()-]*[0-9]$").matches(cleanPhone)
}

internal fun guardianMessage(currentSession: String, command: GuardianCommand): String? {
    if (currentSession.isEmpty() || command.sessionId != currentSession) return null
    return when (command.action) {
        "PLAY_WARNING" -> "Pause and speak to someone you trust before sharing codes or sending money."
        "CONTACT_ELDERLY" -> "Your guardian asks you to contact them using a phone number you already know."
        "SEND_SAFETY_GUIDANCE" -> "Pause the conversation. Do not share codes, passwords, or send money. Ask someone you trust for help."
        else -> null
    }
}
