package com.guardianshield.app

import android.Manifest
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.ContactsContract.CommonDataKinds.Phone
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

private data class PhoneEntry(val id: Long, val name: String, val number: String)

internal fun dialableContactNumber(raw: String): String? {
    if (raw.any { it !in "0123456789+*# -()." }) return null
    val number = raw.filter { it in "0123456789+*#" }
    return number.takeIf { it.length <= 20 && it.count { digit -> digit in '0'..'9' } >= 3 &&
        number.count { sign -> sign == '+' } <= 1 && (number.indexOf('+') <= 0) }
}

@Composable
internal fun ContactsSection(modifier: Modifier = Modifier, permissionEpoch: Int, onSelect: (String) -> Boolean) {
    val context = LocalContext.current
    var permitted by remember { mutableStateOf(context.checkSelfPermission(Manifest.permission.READ_CONTACTS) == PackageManager.PERMISSION_GRANTED) }
    var contacts by remember { mutableStateOf(emptyList<PhoneEntry>()) }
    var query by remember { mutableStateOf("") }
    var message by remember { mutableStateOf("") }
    var pickedUri by remember { mutableStateOf<Uri?>(null) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        if (result.resultCode == Activity.RESULT_OK) pickedUri = result.data?.data
    }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        permitted = granted
        if (!granted) message = "Contacts access was not granted. You can still use the keypad."
    }
    LaunchedEffect(permissionEpoch) {
        val granted = context.checkSelfPermission(Manifest.permission.READ_CONTACTS) == PackageManager.PERMISSION_GRANTED
        permitted = granted
        if (!granted) contacts = emptyList()
    }

    LaunchedEffect(permitted) {
        if (!permitted) { contacts = emptyList(); return@LaunchedEffect }
        try {
            contacts = withContext(Dispatchers.IO) {
                val rows = ArrayList<PhoneEntry>()
                context.contentResolver.query(Phone.CONTENT_URI,
                    arrayOf(Phone._ID, Phone.DISPLAY_NAME_PRIMARY, Phone.NUMBER), null, null,
                    "${Phone.DISPLAY_NAME_PRIMARY} COLLATE NOCASE ASC")?.use { cursor ->
                    val id = cursor.getColumnIndexOrThrow(Phone._ID)
                    val name = cursor.getColumnIndexOrThrow(Phone.DISPLAY_NAME_PRIMARY)
                    val number = cursor.getColumnIndexOrThrow(Phone.NUMBER)
                    while (cursor.moveToNext()) {
                        val value = cursor.getString(number)?.trim().orEmpty()
                        if (value.isNotEmpty()) rows.add(PhoneEntry(cursor.getLong(id), cursor.getString(name).orEmpty().ifBlank { "Unknown contact" }, value))
                    }
                }
                rows
            }
        } catch (_: SecurityException) {
            permitted = false
            contacts = emptyList()
            message = "Contacts permission changed. Open Contacts again to retry."
        } catch (_: Exception) {
            contacts = emptyList()
            message = "Contacts could not be read on this device. The keypad remains available."
        }
    }
    LaunchedEffect(pickedUri) {
        val uri = pickedUri ?: return@LaunchedEffect
        try {
            val number = withContext(Dispatchers.IO) {
                context.contentResolver.query(uri, arrayOf(Phone.NUMBER), null, null, null)?.use { cursor ->
                    if (cursor.moveToFirst()) cursor.getString(0) else null
                }
            }?.let(::dialableContactNumber)
            if (number == null || !onSelect(number))
                message = "This number needs review in your phone app."
        } catch (_: SecurityException) {
            message = "This contact could not be opened. Choose it again in the phone's contact picker."
        } catch (_: Exception) {
            message = "This contact could not be read. The keypad remains available."
        } finally { pickedUri = null }
    }

    Column(modifier, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("Contacts", style = MaterialTheme.typography.headlineMedium)
        Text("Names and numbers stay on this phone. Select a number to fill the keypad; calls still need your confirmation.", fontSize = 16.sp)
        OutlinedButton(onClick = {
            try { picker.launch(Intent(Intent.ACTION_PICK, Phone.CONTENT_URI)) }
            catch (_: ActivityNotFoundException) { message = "No contact picker is available on this device." }
        }) { Text("Choose one contact privately") }
        if (!permitted) {
            Text("For an in-app searchable list, Android grants access to all contacts and accounts that can save them. The private picker above needs no full contact permission.", fontSize = 15.sp)
            Button(onClick = { permission.launch(Manifest.permission.READ_CONTACTS) }) { Text("Allow contacts access") }
        } else {
            OutlinedTextField(query, { query = it }, label = { Text("Search contacts") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            val visible = remember(contacts, query) { contacts.filter { it.name.contains(query, true) || it.number.contains(query, true) } }
            Text("${visible.size} number(s)", fontSize = 15.sp)
            LazyColumn(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                items(visible, key = { it.id }) { contact ->
                    TextButton(onClick = {
                        val dialNumber = dialableContactNumber(contact.number)
                        if (dialNumber == null || !onSelect(dialNumber))
                            message = "This number needs review in your phone app."
                    }, modifier = Modifier.fillMaxWidth()) {
                        Column(Modifier.fillMaxWidth()) {
                            Text(contact.name, fontSize = 20.sp)
                            Text(contact.number, fontSize = 16.sp)
                        }
                    }
                }
            }
        }
        if (message.isNotEmpty()) Text(message, color = MaterialTheme.colorScheme.error)
    }
}
