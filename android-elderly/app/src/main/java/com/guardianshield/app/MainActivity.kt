package com.guardianshield.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { GuardianHome() }
    }
}

@Composable
private fun GuardianHome() {
    var protected by remember { mutableStateOf(false) }
    var showWarning by remember { mutableStateOf(false) }
    MaterialTheme {
        Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            Column(
                modifier = Modifier.fillMaxSize().padding(24.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center
            ) {
                Text("Guardian Shield", fontSize = 32.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(20.dp))
                Text(if (protected) "Protection is on" else "Protection is off", fontSize = 24.sp)
                Spacer(Modifier.height(20.dp))
                Button(onClick = { protected = !protected }, modifier = Modifier.fillMaxWidth()) {
                    Text(if (protected) "Stop protection" else "Start protection", fontSize = 20.sp)
                }
                Spacer(Modifier.height(12.dp))
                Button(onClick = { showWarning = true }, modifier = Modifier.fillMaxWidth()) {
                    Text("Get help", fontSize = 20.sp)
                }
                if (showWarning) {
                    Spacer(Modifier.height(20.dp))
                    Text("Ask someone you trust before sharing codes or sending money.", fontSize = 20.sp)
                    Button(onClick = { showWarning = false }) { Text("I understand", fontSize = 18.sp) }
                }
            }
        }
    }
}
