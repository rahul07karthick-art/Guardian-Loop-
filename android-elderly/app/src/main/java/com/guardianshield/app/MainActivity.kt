package com.guardianshield.app

import android.os.Bundle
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
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        bridge = BridgeClient(this) { state = it }
        setContent { GuardianHome(state, bridge) }
    }
    override fun onStart() { super.onStart(); bridge.foreground() }
    override fun onStop() { bridge.background(); super.onStop() }
    override fun onDestroy() { bridge.close(); super.onDestroy() }
}

@Composable
private fun GuardianHome(state: BridgeState, bridge: BridgeClient) {
    var url by remember { mutableStateOf("") }
    var code by remember { mutableStateOf("") }
    var help by remember { mutableStateOf(false) }
    MaterialTheme {
        Surface(Modifier.fillMaxSize()) {
            Column(Modifier.fillMaxSize().safeDrawingPadding().verticalScroll(rememberScrollState()).padding(24.dp),
                verticalArrangement = Arrangement.spacedBy(20.dp)) {
                Text("Guardian Shield", fontSize = 32.sp, fontWeight = FontWeight.Bold)
                Text(state.connection, fontSize = 22.sp)
                if (!state.paired) {
                    Text("Ask your guardian to enter the bridge address and one-time pairing code.", fontSize = 20.sp)
                    OutlinedTextField(url, { url = it }, label = { Text("Bridge address") }, placeholder = { Text("https://bridge-address") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                    OutlinedTextField(code, { code = it }, label = { Text("Pairing code") }, singleLine = true, visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
                    Text("Use HTTPS, or HTTP only on your private demo Wi-Fi.", fontSize = 18.sp)
                    Button(onClick = { bridge.pair(url, code); code = "" }, enabled = !state.busy && url.isNotBlank() && code.isNotBlank(), modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Pair device", fontSize = 22.sp) }
                } else {
                    Text(if (state.active) "Session connected" else "No confirmed active session", fontSize = 24.sp)
                    Text("Microphone is off. Audio analysis is not connected yet.", fontSize = 20.sp)
                    Button(onClick = { bridge.session(!state.sessionRequested) }, enabled = !state.busy && (state.sessionRequested || state.connection == "Connected"), modifier = Modifier.fillMaxWidth().heightIn(min = 56.dp)) {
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
