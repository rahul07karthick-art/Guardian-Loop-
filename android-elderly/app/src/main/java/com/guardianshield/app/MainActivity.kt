package com.guardianshield.app

import android.os.Bundle
import android.os.Build
import android.os.Handler
import android.os.Looper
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.graphics.toArgb
import android.view.View

private data class GuardianQr(val type: String, val backendUrl: String, val code: String)

class MainActivity : ComponentActivity() {
    private var state by mutableStateOf(BridgeState())
    private lateinit var bridge: BridgeClient
    private lateinit var microphone: MicrophoneCapture
    private var recording by mutableStateOf(false)
    private var microphoneStatus by mutableStateOf("Microphone off")
    private var scanStatus by mutableStateOf("")
    private val captionPrefs by lazy { getSharedPreferences("caption_mode", MODE_PRIVATE) }
    private var samsungCaptionStatus by mutableStateOf("")
    private var samsungCaptionRunning by mutableStateOf(false)
    private val captionListener = android.content.SharedPreferences.OnSharedPreferenceChangeListener { _, key ->
        if (key == "status" || key == "scan_requested") refreshSamsungCaptionStatus()
    }
    private fun samsungCaptionAccessEnabled(): Boolean = Settings.Secure.getString(contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES)
        ?.contains("$packageName/$packageName.CaptionCallService", ignoreCase = true) == true
    private fun refreshSamsungCaptionStatus() {
        samsungCaptionRunning = captionPrefs.getBoolean("scan_requested", false)
        samsungCaptionStatus = captionPrefs.getString("status", null) ?: if (samsungCaptionAccessEnabled())
            "Samsung caption access enabled. Start a scan during a call." else "Enable Guardian Shield in Accessibility settings to use Samsung captions."
    }
    private val notificationPermissionRequest = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        else samsungCaptionStatus = "Samsung caption scan unavailable without notification permission."
    }
    private var scanned by mutableStateOf<GuardianQr?>(null)
    private var foreground = false
    private var contactsPermissionEpoch by mutableIntStateOf(0)
    private lateinit var cellularCallMonitor: CellularCallMonitor
    private var cellularCallState by mutableStateOf(CellularCallState.UNAVAILABLE)
    private var phoneStatePermission by mutableStateOf(false)
    private var showCallScanConsent by mutableStateOf(false)
    private var callScanStarting by mutableStateOf(false)
    private var callScanRunning by mutableStateOf(false)
    private var callScanOwnsSession = false
    private var pendingCallScanPermission = false
    private var callScanStatus by mutableStateOf("")
    private var callCaption by mutableStateOf<TranscriptCaption?>(null)
    private var transcriptCount = 0L
    private var scanTranscriptBaseline = 0L
    private var scanGeneration = 0
    private var scanTimeoutGeneration = 0
    private val scanHandler = Handler(Looper.getMainLooper())
    private val transcriptTimeout = Runnable {
        if (callScanRunning && scanTimeoutGeneration == scanGeneration && transcriptCount == scanTranscriptBaseline) {
            callScanStatus = "Caller audio unavailable. Check that speakerphone is on and the volume is up. Caller identity is not verified."
        }
    }
    private val microphonePermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        val requestedForCallScan = pendingCallScanPermission
        if (granted && foreground && pendingCallScanPermission) {
            pendingCallScanPermission = false
            startCallScanWithSession()
        } else if (granted && foreground && state.active && !state.busy) microphone.start()
        else {
            pendingCallScanPermission = false
            microphoneStatus = "Microphone off. Permission is required to record; you can enable it in app settings."
            if (requestedForCallScan) callScanStatus = "Call scan not started. Microphone permission was denied."
        }
    }
    private val phoneStatePermissionRequest = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        phoneStatePermission = granted
        if (granted && foreground) cellularCallMonitor.start()
        else {
            cellularCallState = CellularCallState.UNAVAILABLE
            callScanStatus = "Call detection unavailable. Enable phone-state permission to use call scan."
        }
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
        cellularCallMonitor = CellularCallMonitor(this) { state ->
            cellularCallState = state
            if ((callScanRunning || callScanStarting) && state != CellularCallState.OFFHOOK) stopCallScan("Call scan stopped because the cellular call ended or call state became unavailable.")
        }
        microphone = MicrophoneCapture(this, { active, text ->
            recording = active
            microphoneStatus = text
            if (callScanRunning && !active) {
                val scanEndMessage = if (text == "Microphone off. Temporary audio cleared.")
                    "Call scan stopped after reaching the two-minute capture limit."
                else text
                stopCallScan(scanEndMessage)
            }
        }, { bytes -> bridge.sendAudio(bytes) })
        bridge = BridgeClient(this, { updated ->
            state = updated
            if (!updated.active) {
                microphone.stop()
                if (callScanRunning || callScanStarting) stopCallScan("Call scan stopped because the secure processor connection was interrupted.")
            }
        }, { transcript ->
            if (callScanRunning && transcript.text.isNotBlank()) {
                callCaption = transcript
                transcriptCount++
                if (callScanStatus.startsWith("Checking") || callScanStatus.startsWith("Caller audio unavailable")) callScanStatus = "Speech reached transcription. Caller identity is not verified."
                scanHandler.removeCallbacks(transcriptTimeout)
            }
        })
        setContent { GuardianHome(state, bridge, recording, microphoneStatus, scanned, scanStatus,
            cellularCallState, phoneStatePermission, contactsPermissionEpoch, callScanStarting, callScanRunning, callScanStatus, callCaption, showCallScanConsent,
            Build.MANUFACTURER.equals("samsung", ignoreCase = true), samsungCaptionStatus, samsungCaptionRunning,
            onScan = {
                if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) openScanner()
                else cameraPermission.launch(Manifest.permission.CAMERA)
            },
            onRecord = {
                if (recording) microphone.stop()
                else if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) microphone.start()
                else microphonePermission.launch(Manifest.permission.RECORD_AUDIO)
            },
            onEnableCallDetection = { phoneStatePermissionRequest.launch(Manifest.permission.READ_PHONE_STATE) },
            onSamsungSetup = {
                if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
                    notificationPermissionRequest.launch(Manifest.permission.POST_NOTIFICATIONS)
                else startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
            },
            onSamsungScan = {
                if (samsungCaptionRunning) captionPrefs.edit().putBoolean("scan_requested", false).apply()
                else if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
                    samsungCaptionStatus = "Allow notifications before starting the Samsung caption scan."
                else if (cellularCallState == CellularCallState.OFFHOOK && samsungCaptionAccessEnabled() && !recording && !callScanRunning && !callScanStarting) {
                    captionPrefs.edit().putString("status", "Switch to Samsung Phone and tap Call Captions. Waiting for visible caption text.")
                        .putBoolean("scan_requested", true).apply()
                } else samsungCaptionStatus = "Samsung captions unavailable. Keep the call active, enable Accessibility, and stop microphone capture."
            },
            onCallScan = {
                if (callScanRunning || callScanStarting) stopCallScan("Call scan stopped by you.")
                else if (samsungCaptionRunning) callScanStatus = "Stop the Samsung caption scan before starting a microphone scan."
                else if (canStartCallScan(cellularCallState, state.paired, state.connection == "Connected")) showCallScanConsent = true
                else callScanStatus = "Call scan is available only during a connected cellular call."
            },
            onConfirmCallScan = {
                showCallScanConsent = false
                if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) startCallScanWithSession()
                else {
                    pendingCallScanPermission = true
                    microphonePermission.launch(Manifest.permission.RECORD_AUDIO)
                }
            },
            onCancelCallScan = { showCallScanConsent = false },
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
            onDialNumber = { number ->
                try {
                    startActivity(Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", number, null))); true
                } catch (_: ActivityNotFoundException) { false }
            },
            onPermissionSettings = { startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName"))) }
        ) }
    }
    private fun startCallScanWithSession() {
        if (!foreground || !canStartCallScan(cellularCallState, state.paired, state.connection == "Connected")) {
            callScanStatus = "Call scan not started. Confirm the call is active and Guardian Shield is connected."
            return
        }
        if (recording) {
            callScanStatus = "Stop microphone recording before starting a call scan."
            return
        }
        callScanStarting = true
        callScanStatus = "Starting the secure call scan…"
        val attempt = ++scanGeneration
        bridge.ensureSessionForScan { ready, createdByScan ->
            if (attempt != scanGeneration) {
                if (createdByScan && !callScanStarting && !callScanRunning) bridge.session(false)
                return@ensureSessionForScan
            }
            callScanStarting = false
            if (!ready) {
                callScanStatus = "Call scan unavailable. Connect to the paired local processor and try again."
                return@ensureSessionForScan
            }
            if (!foreground || cellularCallState != CellularCallState.OFFHOOK) {
                if (createdByScan) bridge.session(false)
                callScanStatus = "Call scan not started because the call ended."
                return@ensureSessionForScan
            }
            callScanOwnsSession = createdByScan
            callScanRunning = true
            callScanStatus = "Checking whether speakerphone speech reaches the microphone…"
            callCaption = null
            scanTranscriptBaseline = transcriptCount
            scanTimeoutGeneration = scanGeneration
            scanHandler.removeCallbacks(transcriptTimeout)
            scanHandler.postDelayed(transcriptTimeout, 10_000)
            microphone.start()
        }
    }

    private fun stopCallScan(message: String) {
        val endSession = shouldEndScanSession(scanCreatedSession = callScanOwnsSession)
        callScanOwnsSession = false
        callScanStarting = false
        callScanRunning = false
        pendingCallScanPermission = false
        scanGeneration++
        scanHandler.removeCallbacks(transcriptTimeout)
        microphone.stop()
        callCaption = null
        callScanStatus = message
        if (endSession) bridge.session(false)
    }

    override fun onStart() {
        super.onStart()
        contactsPermissionEpoch++
        foreground = true
        captionPrefs.registerOnSharedPreferenceChangeListener(captionListener)
        refreshSamsungCaptionStatus()
        phoneStatePermission = checkSelfPermission(Manifest.permission.READ_PHONE_STATE) == PackageManager.PERMISSION_GRANTED
        if (phoneStatePermission) cellularCallMonitor.start() else cellularCallState = CellularCallState.UNAVAILABLE
        bridge.foreground()
    }
    override fun onStop() {
        foreground = false
        captionPrefs.unregisterOnSharedPreferenceChangeListener(captionListener)
        if (callScanRunning || callScanStarting) stopCallScan("Call scan stopped when Guardian Shield left the foreground.")
        microphone.stop()
        cellularCallMonitor.stop()
        bridge.background()
        super.onStop()
    }
    override fun onDestroy() { cellularCallMonitor.stop(); microphone.close(); bridge.close(); super.onDestroy() }
}

@Composable
private fun GuardianHome(state: BridgeState, bridge: BridgeClient, recording: Boolean, microphoneStatus: String,
    scanned: GuardianQr?, scanStatus: String, cellularCallState: CellularCallState, phoneStatePermission: Boolean, contactsPermissionEpoch: Int,
    callScanStarting: Boolean, callScanRunning: Boolean, callScanStatus: String, callCaption: TranscriptCaption?, showCallScanConsent: Boolean,
    samsungPhone: Boolean, samsungCaptionStatus: String, samsungCaptionRunning: Boolean,
    onScan: () -> Unit, onRecord: () -> Unit, onEnableCallDetection: () -> Unit, onSamsungSetup: () -> Unit, onSamsungScan: () -> Unit, onCallScan: () -> Unit,
    onConfirmCallScan: () -> Unit, onCancelCallScan: () -> Unit,
    onPair: (GuardianQr) -> Unit, onUnlock: (GuardianQr) -> Unit, onSaveContact: (String, String) -> Unit,
    onLockSettings: () -> Unit, onDialHelp: () -> Boolean, onDialNumber: (String) -> Boolean, onPermissionSettings: () -> Unit) {
    var url by remember { mutableStateOf("") }
    var code by remember { mutableStateOf("") }
    var help by remember { mutableStateOf(false) }
    var settingsPanel by rememberSaveable { mutableStateOf(false) }
    var contactName by remember { mutableStateOf("") }
    var contactPhone by remember { mutableStateOf("") }
    var helpMessage by remember { mutableStateOf("") }
    var dialedNumber by remember { mutableStateOf("") }
    var dialMessage by remember { mutableStateOf("") }
    var protectionDetails by rememberSaveable { mutableStateOf(false) }
    var contactsOpen by rememberSaveable { mutableStateOf(false) }
    val activity = LocalContext.current as ComponentActivity
    val themePrefs = remember { activity.getSharedPreferences("ui_theme", android.content.Context.MODE_PRIVATE) }
    var lightTheme by remember { mutableStateOf(themePrefs.getBoolean("light", false)) }
    SideEffect {
        activity.window.statusBarColor = (if (lightTheme) Color(0xFFF7F8FA) else Color(0xFF151517)).toArgb()
        activity.window.navigationBarColor = (if (lightTheme) Color(0xFFF7F8FA) else Color(0xFF151517)).toArgb()
        activity.window.decorView.systemUiVisibility = if (lightTheme) View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR else 0
    }
    LaunchedEffect(scanned) { scanned?.takeIf { it.type == "guardian_pairing" }?.let { url = it.backendUrl; code = it.code } }
    LaunchedEffect(state.settingsUnlocked) { if (state.settingsUnlocked) { contactName = state.trustedName; contactPhone = state.trustedPhone } }
    LaunchedEffect(settingsPanel) { if (!settingsPanel) onLockSettings() }
    MaterialTheme(colorScheme = if (lightTheme) lightColorScheme(background = Color(0xFFF7F8FA), surface = Color(0xFFF7F8FA), onSurface = Color(0xFF17191B), primary = Color(0xFF087B4E), onPrimary = Color.White) else darkColorScheme(background = Color(0xFF151517), surface = Color(0xFF151517), onSurface = Color.White, primary = Color(0xFF18B26B), onPrimary = Color.White)) {
        Scaffold(bottomBar = {
            Surface {
                Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 12.dp), horizontalArrangement = Arrangement.SpaceEvenly, verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    TextButton(onClick = { contactsOpen = false; help = true }) { Text("Help", fontSize = 15.sp) }
                    Button(onClick = { dialMessage = if (onDialNumber(dialedNumber)) "Review the number and tap Call in your phone app." else "No phone app is available on this device." }, enabled = !contactsOpen && dialedNumber.count { it.isDigit() } >= 3, shape = CircleShape, colors = ButtonDefaults.buttonColors(disabledContainerColor = Color(0xFF075F3D), disabledContentColor = Color.LightGray), contentPadding = PaddingValues(0.dp), modifier = Modifier.size(76.dp)) { Text("Call", fontSize = 20.sp) }
                    TextButton(onClick = { contactsOpen = !contactsOpen; protectionDetails = false }) { Text(if (contactsOpen) "Keypad" else "Contacts", fontSize = 15.sp) }
                    TextButton(onClick = { contactsOpen = false; protectionDetails = !protectionDetails }) { Text(if (protectionDetails) "Keypad" else "Protection", fontSize = 15.sp) }
                }
            }
        }) { contentPadding ->
            if (contactsOpen) {
                ContactsSection(Modifier.fillMaxSize().padding(contentPadding).safeDrawingPadding().padding(24.dp), contactsPermissionEpoch) { number ->
                    dialedNumber = number
                    dialMessage = ""
                    contactsOpen = false
                    true
                }
            } else {
            Column(Modifier.fillMaxSize().padding(contentPadding).safeDrawingPadding().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    Text("Guardian Shield", fontSize = 23.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                    TextButton(onClick = { lightTheme = !lightTheme; themePrefs.edit().putBoolean("light", lightTheme).apply() }) { Text(if (lightTheme) "Dark theme" else "Light theme") }
                }
                Card(colors = CardDefaults.cardColors(containerColor = if (lightTheme) Color(0xFFE5F4EC) else Color(0xFF0D1F3C)), modifier = Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(if (state.paired && state.connection == "Connected") "● Scam processor connected" else "○ Scam processor unavailable", color = if (lightTheme) Color(0xFF102A1F) else Color.White, fontSize = 17.sp, fontWeight = FontWeight.Bold)
                        Text(if (state.active) "Session active · $microphoneStatus" else "No active scan · $microphoneStatus", color = if (lightTheme) Color(0xFF102A1F) else Color.White, fontSize = 14.sp)
                    }
                }
                if (state.paired && !phoneStatePermission) Button(onClick = onEnableCallDetection, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Enable call detection", fontSize = 20.sp) }
                if (state.paired && (cellularCallState == CellularCallState.OFFHOOK || callScanRunning || callScanStarting)) {
                    Button(onClick = onCallScan,
                        enabled = callScanRunning || (!callScanStarting && !recording && canStartCallScan(cellularCallState, state.paired, state.connection == "Connected") && !state.busy),
                        modifier = Modifier.fillMaxWidth().heightIn(min = 64.dp)) {
                        Text(when { callScanRunning -> "Stop call scan"; callScanStarting -> "Starting call scan…"; else -> "Scan active call" }, fontSize = 22.sp)
                    }
                }
                if (state.notice.isNotEmpty()) Text(state.notice, fontSize = 19.sp)
                if (!protectionDetails) {
                Row(Modifier.fillMaxWidth().heightIn(min = 64.dp), verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    TextButton(onClick = { if (dialedNumber.isEmpty()) dialedNumber = "+" }) { Text("+", fontSize = 24.sp) }
                    Text(dialedNumber, fontSize = 40.sp, modifier = Modifier.weight(1f), textAlign = TextAlign.Center, maxLines = 1)
                    TextButton(onClick = { dialedNumber = dialedNumber.dropLast(1) }) { Text("⌫", fontSize = 24.sp) }
                }
                listOf(listOf("1" to "", "2" to "ABC", "3" to "DEF"), listOf("4" to "GHI", "5" to "JKL", "6" to "MNO"), listOf("7" to "PQRS", "8" to "TUV", "9" to "WXYZ"), listOf("*" to "", "0" to "+", "#" to "")).forEach { row ->
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        row.forEach { (digit, letters) ->
                            TextButton(onClick = { if (dialedNumber.length < 20) dialedNumber += digit; dialMessage = "" }, modifier = Modifier.weight(1f).heightIn(min = 63.dp), contentPadding = PaddingValues(0.dp)) {
                                Column(horizontalAlignment = androidx.compose.ui.Alignment.CenterHorizontally) {
                                    Text(digit, fontSize = 34.sp, color = if (lightTheme) Color(0xFF17191B) else Color.White, lineHeight = 38.sp)
                                    Text(letters, fontSize = 12.sp, color = if (lightTheme) Color.DarkGray else Color.LightGray, lineHeight = 13.sp)
                                }
                            }
                        }
                    }
                }
                if (dialMessage.isNotEmpty()) Text(dialMessage, fontSize = 16.sp)
                }
                if (help) {
                    AlertDialog(onDismissRequest = { help = false }, title = { Text("Need someone you trust?") },
                        text = { Text("Pause the conversation. Do not share passwords or codes. ${if (helpMessage.isNotEmpty()) helpMessage else if (state.hasTrustedContact) "Open your trusted contact in the phone app if you choose." else "Ask someone you trust using a number you already know."}") },
                        confirmButton = { if (state.hasTrustedContact) TextButton(onClick = { helpMessage = if (onDialHelp()) "Review the number in your phone app and tap Call if you choose." else "No phone app is available. Use a number you already know." }) { Text("Open trusted contact") } },
                        dismissButton = { TextButton(onClick = { help = false }) { Text("Close") } })
                }
                if (protectionDetails) Text("Scam protection controls", fontSize = 22.sp, fontWeight = FontWeight.Bold)
                if (protectionDetails && !state.paired) {
                    Text("Ask your guardian to enter the bridge address and one-time pairing code.", fontSize = 20.sp)
                    Button(onClick = onScan, enabled = !state.busy, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Scan pairing QR", fontSize = 22.sp) }
                    if (scanStatus.isNotEmpty()) Text(scanStatus, fontSize = 20.sp)
                    if (scanned?.type == "guardian_pairing") Button(onClick = { onPair(scanned!!) }, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Confirm pairing QR", fontSize = 22.sp) }
                    OutlinedTextField(url, { url = it }, label = { Text("Bridge address") }, placeholder = { Text("https://bridge-address") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                    OutlinedTextField(code, { code = it }, label = { Text("Pairing code") }, singleLine = true, visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
                    Text("Use HTTPS, or HTTP only on your private demo Wi-Fi.", fontSize = 18.sp)
                    Button(onClick = { bridge.pair(url, code); code = "" }, enabled = !state.busy && url.isNotBlank() && code.isNotBlank(), modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Pair device", fontSize = 22.sp) }
                } else if (protectionDetails) {
                    Text(if (state.active) "Session connected" else "No confirmed active session", fontSize = 24.sp)
                    Text(microphoneStatus, fontSize = 20.sp)
                    Text("Guardian Shield cannot directly capture cellular call audio. A call scan uses the microphone to try to hear speakerphone sound in the room. It may miss caller speech. Audio goes only to the paired local processor and capture is limited to two minutes.", fontSize = 18.sp)
                    if (!phoneStatePermission) {
                        Text("Allow phone-state access so Guardian Shield can detect when a cellular call is active. No phone number or call content is requested by this permission.", fontSize = 18.sp)
                        Button(onClick = onEnableCallDetection, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Enable call detection", fontSize = 22.sp) }
                    } else {
                        Text("Cellular call: ${when (cellularCallState) {
                            CellularCallState.IDLE -> "not active"
                            CellularCallState.RINGING -> "ringing"
                            CellularCallState.OFFHOOK -> "active"
                            CellularCallState.UNAVAILABLE -> "detection unavailable on this device"
                        }}", fontSize = 20.sp)
                    }
                    if (callScanStatus.isNotEmpty()) Text(callScanStatus, fontSize = 20.sp)
                    if (samsungPhone) {
                        Text("Optional Samsung Call Captions", fontSize = 24.sp, fontWeight = FontWeight.Bold)
                        Text("With your permission, Guardian Shield reads visible call caption text in Samsung Phone and sends it to your paired local processor. Continue only when everyone on the call has consented. Accessibility grants broad screen access; this service reads only Samsung caption views. Turn on Call Captions in Samsung Phone during this call. You can stop the scan here or disable access in Android settings.", fontSize = 18.sp)
                        Text(samsungCaptionStatus, fontSize = 18.sp)
                        Button(onClick = onSamsungSetup, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Set up Samsung captions", fontSize = 20.sp) }
                        if (cellularCallState == CellularCallState.OFFHOOK || samsungCaptionRunning) {
                            Button(onClick = onSamsungScan,
                                enabled = samsungCaptionRunning || (!recording && !callScanRunning && !callScanStarting && state.connection == "Connected"),
                                modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) {
                                Text(if (samsungCaptionRunning) "Stop Samsung caption scan" else "Start Samsung caption scan", fontSize = 20.sp)
                            }
                        }
                    }
                    if (callScanRunning && callCaption != null) {
                        Card {
                            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("Live caption — speaker not verified", fontSize = 18.sp, fontWeight = FontWeight.Bold)
                                Text(callCaption.text, fontSize = 22.sp)
                            }
                        }
                    }
                    Button(onClick = onRecord, enabled = (recording || state.active) && !callScanRunning && !samsungCaptionRunning, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) {
                        Text(if (recording) "Stop microphone" else "Record microphone", fontSize = 22.sp)
                    }
                    TextButton(onClick = onPermissionSettings) { Text("Microphone permission settings", fontSize = 18.sp) }
                    Button(onClick = { if (recording) onRecord(); bridge.session(!state.sessionRequested) }, enabled = !state.busy && (state.sessionRequested || state.connection == "Connected"), modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) {
                        Text(if (state.sessionRequested) "End session" else "Start session", fontSize = 22.sp)
                    }
                    Button(onClick = { settingsPanel = !settingsPanel }, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text(if (settingsPanel) "Close guardian settings" else "Guardian settings (locked)", fontSize = 22.sp) }
                    if (settingsPanel) {
                        Text(if (state.settingsUnlocked) "Settings unlocked temporarily" else "Settings are locked. Scan a one-time code from your guardian." , fontSize = 20.sp)
                        if (scanned?.type == "guardian_settings_unlock") Button(onClick = { onUnlock(scanned!!) }, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Unlock settings for five minutes", fontSize = 22.sp) }
                        if (scanned?.type == "guardian_pairing") Button(onClick = { onPair(scanned!!) }, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Replace bridge pairing", fontSize = 22.sp) }
                        if (!state.settingsUnlocked) Button(onClick = onScan, modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Scan settings or recovery QR", fontSize = 22.sp) }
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
                if (showCallScanConsent) {
                    AlertDialog(
                        onDismissRequest = onCancelCallScan,
                        title = { Text("Before starting a call scan") },
                        text = { Text("Put the call on speakerphone. Guardian Shield uses the microphone to hear room sound; caller audio may be unavailable and the speaker is not identified. Continue only when everyone on the call has consented. The scan stops if you leave this app, the call ends, or two minutes pass.") },
                        confirmButton = { TextButton(onClick = onConfirmCallScan) { Text("Start call scan") } },
                        dismissButton = { TextButton(onClick = onCancelCallScan) { Text("Cancel") } }
                    )
                }
            }
            }
        }
    }
}
