package com.guardianshield.app

import android.os.Bundle
import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

class MainActivity : ComponentActivity() {
    private var state by mutableStateOf(BridgeState())
    private lateinit var bridge: BridgeClient
    private lateinit var microphone: MicrophoneCapture
    private var recording by mutableStateOf(false)
    private var microphoneStatus by mutableStateOf("Microphone off")
    private var scanStatus by mutableStateOf("")
    private var scanned by mutableStateOf<Pair<String, String>?>(null)
    private var foreground = false
    private val microphonePermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted && foreground && state.active && !state.busy) microphone.start()
        else microphoneStatus = "Microphone off. Permission is required to record; you can enable it in app settings."
    }
    private val scanner = registerForActivityResult(ScanContract()) { result ->
        if (result.contents != null) {
            try {
                require(result.contents.length <= 2048)
                val value = JSONObject(result.contents)
                require(value.getString("type") == "guardian_pairing" && value.getString("schema_version") == "1.0")
                val address = value.getString("backend_url")
                val uri = java.net.URI(address)
                require(uri.scheme in listOf("https", "http") && uri.host != null && uri.rawUserInfo == null &&
                    uri.rawQuery == null && uri.rawFragment == null && uri.path.isNullOrEmpty())
                val code = value.getString("pairing_code")
                require(code.length in 8..128)
                scanned = address to code
                scanStatus = "QR read. Confirm the bridge address before pairing."
            } catch (_: Exception) { scanStatus = "This is not a valid Guardian pairing QR code." }
        } else scanStatus = "Scan cancelled or camera permission unavailable. Manual pairing is still available."
    }
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        microphone = MicrophoneCapture(this, { active, text -> recording = active; microphoneStatus = text }, { bytes -> bridge.sendAudio(bytes) })
        bridge = BridgeClient(this) { state = it; if (!it.active) microphone.stop() }
        setContent { GuardianHome(state, bridge, recording, microphoneStatus, scanned, scanStatus,
            onScan = { scanner.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE).setBeepEnabled(false).setBarcodeImageEnabled(false).setPrompt("Scan your guardian's pairing QR")) },
            onRecord = {
                if (recording) microphone.stop()
                else if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) microphone.start()
                else microphonePermission.launch(Manifest.permission.RECORD_AUDIO)
            },
            onSettings = { startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName"))) }
        ) }
    }
    override fun onStart() { super.onStart(); foreground = true; bridge.foreground() }
    override fun onStop() { foreground = false; microphone.stop(); bridge.background(); super.onStop() }
    override fun onDestroy() { microphone.close(); bridge.close(); super.onDestroy() }
}

@Composable
private fun GuardianHome(state: BridgeState, bridge: BridgeClient, recording: Boolean, microphoneStatus: String,
    scanned: Pair<String, String>?, scanStatus: String, onScan: () -> Unit, onRecord: () -> Unit, onSettings: () -> Unit) {
    var url by remember { mutableStateOf("") }
    var code by remember { mutableStateOf("") }
    var help by remember { mutableStateOf(false) }
    LaunchedEffect(scanned) { scanned?.let { url = it.first; code = it.second } }
    MaterialTheme {
        Surface(Modifier.fillMaxSize()) {
            Column(Modifier.fillMaxSize().safeDrawingPadding().verticalScroll(rememberScrollState()).padding(24.dp),
                verticalArrangement = Arrangement.spacedBy(20.dp)) {
                Text("Guardian Shield", fontSize = 32.sp, fontWeight = FontWeight.Bold)
                Text(state.connection, fontSize = 22.sp)
                if (!state.paired) {
                    Text("Ask your guardian to enter the bridge address and one-time pairing code.", fontSize = 20.sp)
                    Button(onClick = onScan, enabled = !state.busy, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Scan pairing QR", fontSize = 22.sp) }
                    if (scanStatus.isNotEmpty()) Text(scanStatus, fontSize = 20.sp)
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
                    TextButton(onClick = onSettings) { Text("Microphone permission settings", fontSize = 18.sp) }
                    Button(onClick = { if (recording) onRecord(); bridge.session(!state.sessionRequested) }, enabled = !state.busy && (state.sessionRequested || state.connection == "Connected"), modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) {
                        Text(if (state.sessionRequested) "End session" else "Start session", fontSize = 22.sp)
                    }
                }
                if (state.guidance.isNotEmpty()) {
                    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer)) {
                        Text(state.guidance, fontSize = 24.sp, modifier = Modifier.padding(20.dp))
                    }
                }
                Button(onClick = { help = !help }, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Get help", fontSize = 22.sp) }
                if (help) Text("Pause the conversation. Do not share passwords or codes. Call someone you trust using a number you already know. This button has not contacted anyone.", fontSize = 22.sp)
            }
        }
    }
}
