package com.guardianshield.app

internal fun captionSpeaker(packageName: String?, viewId: String?): String? {
    if (packageName != "com.samsung.android.incallui") return null
    return when (viewId) {
        "com.samsung.android.incallui:id/remote_message" -> "UNKNOWN_CALLER"
        "com.samsung.android.incallui:id/local_message" -> "ELDERLY_USER"
        else -> null
    }
}

internal fun captionDelta(previous: String, current: String): String? {
    val clean = current.trim()
    if (clean.isEmpty() || clean == previous) return null
    return (if (previous.isNotEmpty() && clean.startsWith(previous)) clean.removePrefix(previous) else clean)
        .trim().takeIf { it.isNotEmpty() }
}

internal fun shouldWarnDuringCall(score: Int, level: String): Boolean =
    score >= 50 && level in setOf("HIGH", "CRITICAL")

internal data class CaptionLine(val speaker: String, val text: String)

internal class CaptionTracker {
    private val seen = LinkedHashSet<CaptionLine>()

    fun reset() { seen.clear() }

    fun additions(current: List<CaptionLine>): List<Pair<CaptionLine, CaptionLine>> = current.mapNotNull { line ->
        if (line.text.isBlank() || line in seen) return@mapNotNull null
        val prefix = seen.asSequence().filter { it.speaker == line.speaker && line.text.startsWith(it.text) }
            .maxByOrNull { it.text.length }?.text.orEmpty()
        captionDelta(prefix, line.text)?.let { line to line.copy(text = it) }
    }

    fun accept(line: CaptionLine) {
        seen.add(line)
        // shortcut: an identical repeated caption bubble within one call is treated as a duplicate.
        while (seen.size > 500) seen.remove(seen.first())
    }
}
