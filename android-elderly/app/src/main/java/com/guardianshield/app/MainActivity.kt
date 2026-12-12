package com.guardianshield.app

import android.os.Bundle
import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
import android.content.ActivityNotFoundException
import androidx.activity.result.contract.ActivityResultContracts
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import org.json.JSONObject
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

private data class GuardianQr(val type: String, val backendUrl: String, val code: String)

class MainActivity : ComponentActivity() {
    private var state by mutableStateOf(BridgeState())
    private lateinit var bridge: BridgeClient
    private lateinit var microphone: MicrophoneCapture
    private var recording by mutableStateOf(false)
    private var microphoneStatus by mutableStateOf("Microphone off")
    private var scanStatus by mutableStateOf("")
    private var scanned by mutableStateOf<GuardianQr?>(null)
    private var foreground = false
    private val microphonePermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted && foreground && state.active && !state.busy) microphone.start()
        else microphoneStatus = "Microphone off. Permission is required to record; you can enable it in app settings."
    }
    private val scanner = registerForActivityResult(ScanContract()) { result ->
        scanned = null
        if (result.contents != null) {
            try {
                require(result.contents.length <= 2048)
                val value = JSONObject(result.contents)
                require(value.getString("type") in setOf("guardian_pairing", "guardian_settings_unlock") && value.getString("schema_version") == "1.0")
                val address = value.getString("backend_url")
                val uri = java.net.URI(address)
                require(uri.scheme in listOf("https", "http") && uri.host != null && uri.rawUserInfo == null &&
                    uri.rawQuery == null && uri.rawFragment == null && uri.path.isNullOrEmpty())
                val type = value.getString("type")
                val code = value.getString(if (type == "guardian_pairing") "pairing_code" else "unlock_code")
                require(code.length in if (type == "guardian_pairing") 8..128 else 16..128)
                scanned = GuardianQr(type, address, code)
                scanStatus = if (type == "guardian_pairing") "Pairing QR read. Confirm before replacing this bridge link." else "Settings code read. Confirm to unlock settings for five minutes."
            } catch (_: Exception) { scanStatus = "This is not a valid Guardian pairing QR code." }
        } else scanStatus = "Scan cancelled or camera permission unavailable. Manual pairing is still available."
    }
    private fun openScanner() = scanner.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE)
        .setBeepEnabled(false).setBarcodeImageEnabled(false).setPrompt("Scan a one-time Guardian QR"))
    private val cameraPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted && foreground) openScanner()
        else scanStatus = "Camera permission denied. Manual pairing is still available."
    }
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        microphone = MicrophoneCapture(this, { active, text -> recording = active; microphoneStatus = text }, { bytes -> bridge.sendAudio(bytes) })
        bridge = BridgeClient(this) { state = it; if (!it.active) microphone.stop() }
        setContent { GuardianHome(state, bridge, recording, microphoneStatus, scanned, scanStatus,
            onScan = {
                if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) openScanner()
                else cameraPermission.launch(Manifest.permission.CAMERA)
            },
            onRecord = {
                if (recording) microphone.stop()
                else if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) microphone.start()
                else microphonePermission.launch(Manifest.permission.RECORD_AUDIO)
            },
            onPair = { qr -> bridge.pair(qr.backendUrl, qr.code); scanned = null },
            onUnlock = { qr -> bridge.unlockSettings(qr.backendUrl, qr.code); scanned = null },
            onSaveContact = { name, phone -> bridge.saveTrustedContact(name, phone) },
            onLockSettings = { bridge.lockSettings() },
            onDialHelp = {
                val number = bridge.trustedPhoneForDial()
                if (number == null) false else try {
                    val dialNumber = number.filter { it.isDigit() || it == '+' }
                    startActivity(Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", dialNumber, null))); true
                } catch (_: ActivityNotFoundException) { false }
            },
            onPermissionSettings = { startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName"))) }
        ) }
    }
    override fun onStart() { super.onStart(); foreground = true; bridge.foreground() }
    override fun onStop() { foreground = false; microphone.stop(); bridge.background(); super.onStop() }
    override fun onDestroy() { microphone.close(); bridge.close(); super.onDestroy() }
}

@Composable
private fun GuardianHome(state: BridgeState, bridge: BridgeClient, recording: Boolean, microphoneStatus: String,
    scanned: GuardianQr?, scanStatus: String, onScan: () -> Unit, onRecord: () -> Unit,
    onPair: (GuardianQr) -> Unit, onUnlock: (GuardianQr) -> Unit, onSaveContact: (String, String) -> Unit,
    onLockSettings: () -> Unit, onDialHelp: () -> Boolean, onPermissionSettings: () -> Unit) {
    var url by remember { mutableStateOf("") }
    var code by remember { mutableStateOf("") }
    var help by remember { mutableStateOf(false) }
    var settingsPanel by rememberSaveable { mutableStateOf(false) }
    var contactName by remember { mutableStateOf("") }
    var contactPhone by remember { mutableStateOf("") }
    var helpMessage by remember { mutableStateOf("") }
    LaunchedEffect(scanned) { scanned?.takeIf { it.type == "guardian_pairing" }?.let { url = it.backendUrl; code = it.code } }
    LaunchedEffect(state.settingsUnlocked) { if (state.settingsUnlocked) { contactName = state.trustedName; contactPhone = state.trustedPhone } }
    LaunchedEffect(settingsPanel) { if (!settingsPanel) onLockSettings() }
    MaterialTheme {
        Surface(Modifier.fillMaxSize()) {
            Column(Modifier.fillMaxSize().safeDrawingPadding().verticalScroll(rememberScrollState()).padding(24.dp),
                verticalArrangement = Arrangement.spacedBy(20.dp)) {
                Text("Guardian Shield", fontSize = 32.sp, fontWeight = FontWeight.Bold)
                Text(state.connection, fontSize = 22.sp)
                if (state.notice.isNotEmpty()) Text(state.notice, fontSize = 19.sp)
                if (!state.paired) {
                    Text("Ask your guardian to enter the bridge address and one-time pairing code.", fontSize = 20.sp)
                    Button(onClick = onScan, enabled = !state.busy, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Scan pairing QR", fontSize = 22.sp) }
                    if (scanStatus.isNotEmpty()) Text(scanStatus, fontSize = 20.sp)
                    if (scanned?.type == "guardian_pairing") Button(onClick = { onPair(scanned!!) }, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Confirm pairing QR", fontSize = 22.sp) }
                    OutlinedTextField(url, { url = it }, label = { Text("Bridge address") }, placeholder = { Text("https://bridge-address") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                    OutlinedTextField(code, { code = it }, label = { Text("Pairing code") }, singleLine = true, visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
                    Text("Use HTTPS, or HTTP only on your private demo Wi-Fi.", fontSize = 18.sp)
                    Button(onClick = { bridge.pair(url, code); code = "" }, enabled = !state.busy && url.isNotBlank() && code.isNotBlank(), modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Pair device", fontSize = 22.sp) }
                } else {
                    Text(if (state.active) "Session connected" else "No confirmed active session", fontSize = 24.sp)
                    Text(microphoneStatus, fontSize = 20.sp)
                    Text("Record only with everyone's consent. Audio is sent to your paired local processor, never to the guardian. Temporary audio is cleared when capture stops. Limit: two minutes. Cellular calls are not captured. Detection requires the team’s AI module.", fontSize = 18.sp)
                    Button(onClick = onRecord, enabled = recording || state.active, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) {
                        Text(if (recording) "Stop microphone" else "Record microphone", fontSize = 22.sp)
                    }
                    TextButton(onClick = onPermissionSettings) { Text("Microphone permission settings", fontSize = 18.sp) }
                    Button(onClick = { if (recording) onRecord(); bridge.session(!state.sessionRequested) }, enabled = !state.busy && (state.sessionRequested || state.connection == "Connected"), modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) {
                        Text(if (state.sessionRequested) "End session" else "Start session", fontSize = 22.sp)
                    }
                    Button(onClick = { settingsPanel = !settingsPanel }, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text(if (settingsPanel) "Close guardian settings" else "Guardian settings (locked)", fontSize = 22.sp) }
                    if (settingsPanel) {
                        Text(if (state.settingsUnlocked) "Settings unlocked temporarily" else "Settings are locked. Scan a one-time code from your guardian." , fontSize = 20.sp)
                        if (!state.settingsUnlocked) Button(onClick = onScan, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Scan settings or recovery QR", fontSize = 22.sp) }
                        if (scanned?.type == "guardian_settings_unlock") Button(onClick = { onUnlock(scanned!!) }, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Unlock settings for five minutes", fontSize = 22.sp) }
                        if (scanned?.type == "guardian_pairing") Button(onClick = { onPair(scanned!!) }, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Replace bridge pairing", fontSize = 22.sp) }
                        if (state.settingsUnlocked) {
                            OutlinedTextField(contactName, { contactName = it }, label = { Text("Trusted contact name") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                            OutlinedTextField(contactPhone, { contactPhone = it }, label = { Text("Trusted contact phone") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                            Button(onClick = { onSaveContact(contactName, contactPhone) }, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Save trusted contact", fontSize = 22.sp) }
                            TextButton(onClick = onLockSettings) { Text("Lock settings", fontSize = 18.sp) }
                        }
                        if (state.settingsMessage.isNotEmpty()) Text(state.settingsMessage, fontSize = 18.sp)
                        if (scanStatus.isNotEmpty()) Text(scanStatus, fontSize = 18.sp)
                    }
                }
                if (state.guidance.isNotEmpty()) {
                    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer)) {
                        Text(state.guidance, fontSize = 24.sp, modifier = Modifier.padding(20.dp))
                    }
                }
                Button(onClick = { help = !help }, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Get help", fontSize = 22.sp) }
                if (help) {
                    Text("Pause the conversation. Do not share passwords or codes. Ask someone you trust for help.", fontSize = 22.sp)
                    if (state.hasTrustedContact) Button(onClick = { helpMessage = if (onDialHelp()) "Review the number in your phone app and tap Call if you choose." else "No phone app is available. Use a number you already know." }, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Open trusted contact in phone app", fontSize = 20.sp) }
                    Text(if (helpMessage.isNotEmpty()) helpMessage else "This button does not call anyone automatically.", fontSize = 18.sp)
                }
            }
        }
    }
}
