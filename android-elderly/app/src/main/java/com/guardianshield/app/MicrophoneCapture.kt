package com.guardianshield.app

import android.content.Context
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.SystemClock
import android.os.Handler
import android.os.Looper
import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.UUID
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/** Foreground-only 16 kHz mono PCM capture. Streams to the paired local AI bridge. */
class MicrophoneCapture(context: Context, private val update: (Boolean, String) -> Unit, private val audioSink: (ByteArray) -> Boolean) {
    private val directory = File(context.cacheDir, "microphone").apply { mkdirs() }
    private val worker = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    private val running = AtomicBoolean(false)
    private var closed = false
    init { directory.listFiles()?.forEach { it.delete() } }
    private fun report(active: Boolean, text: String) { main.post { update(active, text) } }
    fun start() {
        if (closed || !running.compareAndSet(false, true)) return
        report(true, "Starting microphone…")
        worker.execute {
            var recorder: AudioRecord? = null
            val file = File(directory, "${UUID.randomUUID()}.wav")
            var message = "Microphone off. Temporary audio cleared."
            try {
                val minimum = AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
                check(minimum > 0)
                val size = maxOf(minimum * 2, 3200)
                recorder = AudioRecord.Builder().setAudioSource(MediaRecorder.AudioSource.MIC)
                    .setAudioFormat(AudioFormat.Builder().setSampleRate(16000).setChannelMask(AudioFormat.CHANNEL_IN_MONO)
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build()).setBufferSizeInBytes(size).build()
                check(recorder.state == AudioRecord.STATE_INITIALIZED)
                if (!running.get()) return@execute
                recorder.startRecording()
                check(recorder.recordingState == AudioRecord.RECORDSTATE_RECORDING)
                report(true, "Microphone on — sending audio to your paired local processor.")
                RandomAccessFile(file, "rw").use { output ->
                    output.setLength(0); output.write(ByteArray(44))
                    val bytes = ByteArray(size)
                    var count = 0
                    val limit = 16000 * 2 * 120 // Bound disk use and session duration to two minutes.
                    val deadline = SystemClock.elapsedRealtime() + 120000
                    while (running.get() && count < limit && SystemClock.elapsedRealtime() < deadline) {
                        val read = recorder.read(bytes, 0, minOf(size, 3200, limit - count), AudioRecord.READ_NON_BLOCKING)
                        check(read >= 0)
                        if (read > 0) {
                            output.write(bytes, 0, read)
                            if (!audioSink(bytes.copyOf(read))) { message = "Microphone off. Local processing connection unavailable."; break }
                            count += read
                        } else Thread.sleep(10)
                    }
                    output.seek(0)
                    output.write(wavHeader(count))
                }

            } catch (_: Exception) {
                message = "Microphone unavailable. Check permission and whether another app is recording."
            } finally {
                running.set(false)
                runCatching { recorder?.stop() }
                runCatching { recorder?.release() }
                file.delete()
                report(false, message)
            }
        }
    }
    fun stop() { running.set(false) }
    fun close() { closed = true; stop(); worker.shutdown() }
}

internal fun wavHeader(bytes: Int): ByteArray = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN).apply {
    put("RIFF".toByteArray()); putInt(36 + bytes); put("WAVEfmt ".toByteArray()); putInt(16)
    putShort(1); putShort(1); putInt(16000); putInt(32000); putShort(2); putShort(16)
    put("data".toByteArray()); putInt(bytes)
}.array()
