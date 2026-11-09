package com.example.connectvlm.ui

import android.Manifest
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.IconButton
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.core.content.ContextCompat
import com.example.connectvlm.MainViewModel
import com.example.connectvlm.data.ConnectionState

@Composable
fun MainScreen(
    viewModel: MainViewModel,
    modifier: Modifier = Modifier
) {
    val context = LocalContext.current
    var showEndpointDialog by remember { mutableStateOf(false) }
    var isServerSettingsExpanded by remember { mutableStateOf(false) }
    var isReportCardExpanded by remember { mutableStateOf(false) }
    var isEventCardExpanded by remember { mutableStateOf(false) }
    var showAddEventRuleDialog by remember { mutableStateOf(false) }
    var editingEventRuleId by remember { mutableStateOf<String?>(null) }
    var showFullImageDialog by remember { mutableStateOf(false) }
    var showFullAnswerDialog by remember { mutableStateOf(false) }

    val multiplePermissionsLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestMultiplePermissions()
    ) { results ->
        val cameraGranted = results[Manifest.permission.CAMERA] ?: (ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED)
        val smsGranted = results[Manifest.permission.SEND_SMS] ?: (ContextCompat.checkSelfPermission(context, Manifest.permission.SEND_SMS) == PackageManager.PERMISSION_GRANTED)
        val notifGranted = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            results[Manifest.permission.POST_NOTIFICATIONS] ?: (ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED)
        } else true

        if (!cameraGranted) {
            Toast.makeText(context, "카메라 권한이 거부되었습니다.", Toast.LENGTH_SHORT).show()
        }
        if (!smsGranted) {
            Toast.makeText(context, "SMS 전송 권한이 거부되었습니다.", Toast.LENGTH_SHORT).show()
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU && !notifGranted) {
            Toast.makeText(context, "백그라운드 동작 알림 권한이 거부되었습니다.", Toast.LENGTH_SHORT).show()
        }
    }

    val smsPermissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission()
    ) { isGranted: Boolean ->
        if (isGranted) {
            Toast.makeText(context, "SMS 전송 권한이 승인되었습니다.", Toast.LENGTH_SHORT).show()
        } else {
            Toast.makeText(context, "SMS 전송 권한이 거부되었습니다.", Toast.LENGTH_SHORT).show()
        }
    }

    LaunchedEffect(Unit) {
        viewModel.loadSettings(context)
        viewModel.checkBatteryOptimization(context)
        
        val permissionsToRequest = mutableListOf<String>()
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            permissionsToRequest.add(Manifest.permission.CAMERA)
        }
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.SEND_SMS) != PackageManager.PERMISSION_GRANTED) {
            permissionsToRequest.add(Manifest.permission.SEND_SMS)
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                permissionsToRequest.add(Manifest.permission.POST_NOTIFICATIONS)
            }
        }
        if (permissionsToRequest.isNotEmpty()) {
            multiplePermissionsLauncher.launch(permissionsToRequest.toTypedArray())
        }
    }

    val imagePickerLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.GetContent()
    ) { uri: Uri? ->
        if (uri != null) {
            viewModel.onImageSelected(context, uri)
        }
    }

    val cameraPermissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission()
    ) { isGranted: Boolean ->
        if (isGranted) {
            viewModel.captureRearCameraImage(context) { errorMsg ->
                Toast.makeText(context, errorMsg, Toast.LENGTH_SHORT).show()
            }
        } else {
            Toast.makeText(context, "카메라 권한이 필요합니다.", Toast.LENGTH_SHORT).show()
        }
    }

    Surface(
        modifier = modifier.fillMaxSize(),
        color = Color.White
    ) {
        Column(
            modifier = Modifier.fillMaxSize()
        ) {
            // Header Bar
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(Color(0xFF008000))
                    .padding(vertical = 12.dp, horizontal = 16.dp)
            ) {
                if (viewModel.isVlmProcessing) {
                    Box(
                        modifier = Modifier
                            .align(Alignment.CenterStart)
                            .background(Color(0xFFFFEB3B), RoundedCornerShape(4.dp))
                            .padding(horizontal = 6.dp, vertical = 2.dp)
                    ) {
                        Text(
                            text = "⏳ VLM 처리 중",
                            fontSize = 11.sp,
                            fontWeight = FontWeight.Bold,
                            color = Color.Black
                        )
                    }
                }

                Row(
                    modifier = Modifier.align(Alignment.Center),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = "👁️‍🗨️",
                        fontSize = 40.sp
                    )
                    Spacer(modifier = Modifier.width(8.dp))
                    Text(
                        text = "AI 현장눈",
                        color = Color.Black,
                        fontSize = 20.sp,
                        fontWeight = FontWeight.Bold
                    )
                }

                IconButton(
                    onClick = { showEndpointDialog = true },
                    modifier = Modifier.align(Alignment.CenterEnd)
                ) {
                    Icon(
                        imageVector = Icons.Default.Settings,
                        contentDescription = "설정",
                        tint = Color.Black
                    )
                }
            }

            // Body Content
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(horizontal = 20.dp, vertical = 12.dp)
                    .imePadding()
                    .verticalScroll(rememberScrollState())
            ) {
                // Card 0: IoT Edge Server Connection Card (Expandable)
                Card(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 12.dp),
                    colors = CardDefaults.cardColors(containerColor = Color(0xFFF8F9FA)),
                    border = BorderStroke(1.dp, Color(0xFFE0E0E0))
                ) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween
                        ) {
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier.clickable { isServerSettingsExpanded = !isServerSettingsExpanded }
                            ) {
                                val (statusColor, statusText) = when (viewModel.connectionState) {
                                    ConnectionState.READY -> Color(0xFF2E7D32) to "온라인 (READY)"
                                    ConnectionState.CONNECTED -> Color(0xFF1976D2) to "연결됨"
                                    ConnectionState.CONNECTING -> Color(0xFFF57C00) to "연결 중..."
                                    ConnectionState.DISCONNECTED -> Color(0xFFD32F2F) to "오프라인"
                                }

                                Box(
                                    modifier = Modifier
                                        .size(10.dp)
                                        .background(statusColor, CircleShape)
                                )
                                Spacer(modifier = Modifier.width(6.dp))
                                Text(
                                    text = "서버: $statusText",
                                    fontSize = 13.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = Color.Black
                                )
                                Spacer(modifier = Modifier.width(6.dp))
                                Text(
                                    text = if (isServerSettingsExpanded) "▲ 접기" else "▼ 설정",
                                    fontSize = 11.sp,
                                    color = Color.Gray
                                )
                            }

                            Button(
                                onClick = { viewModel.toggleServerConnection(context) },
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = if (viewModel.connectionState == ConnectionState.DISCONNECTED) Color(0xFF2E7D32) else Color(0xFFD32F2F),
                                    contentColor = Color.White
                                ),
                                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
                                modifier = Modifier.height(34.dp)
                            ) {
                                Text(
                                    text = if (viewModel.connectionState == ConnectionState.DISCONNECTED) "서버 연결" else "연결 해제",
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.Bold
                                )
                            }
                        }

                        // Battery Optimization Status Chip
                        Spacer(modifier = Modifier.height(6.dp))
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable {
                                    if (!viewModel.isIgnoringBatteryOptimizations) {
                                        viewModel.requestIgnoreBatteryOptimization(context)
                                    }
                                }
                        ) {
                            val (bgChipColor, bgChipText, bgTextColor) = if (viewModel.isIgnoringBatteryOptimizations) {
                                Triple(Color(0xFFE8F5E9), "🟢 백그라운드 모니터링 준비됨", Color(0xFF2E7D32))
                            } else {
                                Triple(Color(0xFFFFF3E0), "⚠️ 백그라운드 배터리 최적화 제외 필요 (터치하여 설정)", Color(0xFFE65100))
                            }
                            Box(
                                modifier = Modifier
                                    .background(bgChipColor, RoundedCornerShape(6.dp))
                                    .padding(horizontal = 8.dp, vertical = 4.dp)
                            ) {
                                Text(
                                    text = bgChipText,
                                    fontSize = 11.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = bgTextColor
                                )
                            }
                        }

                        if (!isServerSettingsExpanded) {
                            Spacer(modifier = Modifier.height(4.dp))
                            Text(
                                text = "ID: ${viewModel.deviceId} | 토큰: ${viewModel.deviceToken.take(8)}... (클릭하여 설정 보기)",
                                fontSize = 11.sp,
                                color = Color.Gray,
                                modifier = Modifier.clickable { isServerSettingsExpanded = true }
                            )
                        } else {
                            Spacer(modifier = Modifier.height(8.dp))

                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier.fillMaxWidth()
                            ) {
                                Text("장치 ID: ", fontSize = 12.sp, fontWeight = FontWeight.Bold, color = Color.DarkGray, modifier = Modifier.width(80.dp))
                                OutlinedTextField(
                                    value = viewModel.deviceId,
                                    onValueChange = { viewModel.updateDeviceId(context, it) },
                                    singleLine = true,
                                    modifier = Modifier.weight(1f).heightIn(min = 54.dp),
                                    textStyle = LocalTextStyle.current.copy(fontSize = 13.sp)
                                )
                            }

                            Spacer(modifier = Modifier.height(6.dp))

                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier.fillMaxWidth()
                            ) {
                                Text("서버 WSS: ", fontSize = 12.sp, fontWeight = FontWeight.Bold, color = Color.DarkGray, modifier = Modifier.width(80.dp))
                                OutlinedTextField(
                                    value = viewModel.serverWssUrl,
                                    onValueChange = { viewModel.updateServerWssUrl(context, it) },
                                    singleLine = true,
                                    modifier = Modifier.weight(1f).heightIn(min = 54.dp),
                                    textStyle = LocalTextStyle.current.copy(fontSize = 13.sp)
                                )
                            }

                            Spacer(modifier = Modifier.height(6.dp))

                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier.fillMaxWidth()
                            ) {
                                Text("장치 토큰: ", fontSize = 12.sp, fontWeight = FontWeight.Bold, color = Color.DarkGray, modifier = Modifier.width(80.dp))
                                OutlinedTextField(
                                    value = viewModel.deviceToken,
                                    onValueChange = { viewModel.updateDeviceToken(context, it) },
                                    singleLine = true,
                                    modifier = Modifier.weight(1f).heightIn(min = 54.dp),
                                    textStyle = LocalTextStyle.current.copy(fontSize = 13.sp)
                                )
                            }
                        }
                    }
                }

                // [1] 리포트: Auto Periodic Report (report) Card (Collapsible)
                Card(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 12.dp),
                    colors = CardDefaults.cardColors(containerColor = Color(0xFFEFF7EE)),
                    border = BorderStroke(1.dp, Color(0xFFA5D6A7))
                ) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween
                        ) {
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier
                                    .weight(1f)
                                    .clickable { isReportCardExpanded = !isReportCardExpanded }
                            ) {
                                Text(
                                    text = "자동 모니터링 & 주기 보고 (report)",
                                    fontSize = 14.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = Color(0xFF2E7D32)
                                )
                                Spacer(modifier = Modifier.width(6.dp))
                                Text(
                                    text = "(${viewModel.autoReportIntervalMinutes}분 | ${if (isReportCardExpanded) "▲ 접기" else "▼ 펼치기"})",
                                    fontSize = 11.sp,
                                    color = Color(0xFF388E3C)
                                )
                            }

                            Switch(
                                checked = viewModel.isAutoReportEnabled,
                                onCheckedChange = { viewModel.toggleAutoReport(context, it) },
                                colors = SwitchDefaults.colors(
                                    checkedThumbColor = Color.White,
                                    checkedTrackColor = Color(0xFF2E7D32)
                                )
                            )
                        }

                        if (!isReportCardExpanded) {
                            Text(
                                text = "최근 전송: ${viewModel.lastReportStatus}",
                                fontSize = 11.sp,
                                color = Color(0xFF1B5E20),
                                modifier = Modifier.clickable { isReportCardExpanded = true }
                            )
                        } else {
                            Spacer(modifier = Modifier.height(8.dp))

                            Text(
                                text = "스캔 주기 선택:",
                                fontSize = 11.sp,
                                fontWeight = FontWeight.Bold,
                                color = Color.DarkGray
                            )
                            Row(
                                horizontalArrangement = Arrangement.spacedBy(6.dp),
                                modifier = Modifier.fillMaxWidth()
                            ) {
                                listOf(1, 5, 10, 30).forEach { minutes ->
                                    val selected = viewModel.autoReportIntervalMinutes == minutes
                                    FilterChip(
                                        selected = selected,
                                        onClick = { viewModel.updateAutoReportInterval(context, minutes) },
                                        label = { Text("${minutes}분", fontSize = 11.sp) },
                                        colors = FilterChipDefaults.filterChipColors(
                                            selectedContainerColor = Color(0xFF2E7D32),
                                            selectedLabelColor = Color.White
                                        )
                                    )
                                }
                            }

                            Spacer(modifier = Modifier.height(6.dp))

                            Text(
                                text = "보고 프롬프트:",
                                fontSize = 11.sp,
                                fontWeight = FontWeight.Bold,
                                color = Color.DarkGray
                            )
                            OutlinedTextField(
                                value = viewModel.reportPromptText,
                                onValueChange = { viewModel.updateReportPromptText(context, it) },
                                singleLine = true,
                                modifier = Modifier.fillMaxWidth().heightIn(min = 50.dp),
                                textStyle = LocalTextStyle.current.copy(fontSize = 12.sp),
                                placeholder = { Text("Describe", color = Color.Gray) }
                            )

                            Text(
                                text = "※ 보고 프롬프트가 비어 있으면 스캔을 진행하지 않습니다.",
                                fontSize = 10.sp,
                                color = Color.Gray,
                                modifier = Modifier.padding(top = 2.dp)
                            )

                            Spacer(modifier = Modifier.height(4.dp))

                            Text(
                                text = "최근 전송: ${viewModel.lastReportStatus}",
                                fontSize = 11.sp,
                                color = Color(0xFF1B5E20),
                                fontWeight = FontWeight.Bold
                            )
                        }
                    }
                }

                // [2] 이벤트: Multi-Rule Event Detection (event) Card (Collapsible)
                Card(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 12.dp),
                    colors = CardDefaults.cardColors(containerColor = Color(0xFFFFF3E0)),
                    border = BorderStroke(1.dp, Color(0xFFFFCC80))
                ) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween
                        ) {
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier
                                    .weight(1f)
                                    .clickable { isEventCardExpanded = !isEventCardExpanded }
                            ) {
                                Text(
                                    text = "이상 감시 스캔 (event)",
                                    fontSize = 14.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = Color(0xFFE65100)
                                )
                                Spacer(modifier = Modifier.width(6.dp))
                                Text(
                                    text = "(규칙: ${viewModel.eventRules.count { it.isEnabled }}개 | ${if (isEventCardExpanded) "▲ 접기" else "▼ 펼치기"})",
                                    fontSize = 11.sp,
                                    color = Color(0xFFF57C00)
                                )
                            }

                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Switch(
                                    checked = viewModel.isAutoEventEnabled,
                                    onCheckedChange = { viewModel.toggleAutoEvent(context, it) },
                                    colors = SwitchDefaults.colors(
                                        checkedThumbColor = Color.White,
                                        checkedTrackColor = Color(0xFFE65100)
                                    ),
                                    modifier = Modifier.padding(end = 6.dp)
                                )
                                Button(
                                    onClick = {
                                        editingEventRuleId = null
                                        showAddEventRuleDialog = true
                                    },
                                    colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFE65100)),
                                    contentPadding = PaddingValues(horizontal = 8.dp, vertical = 2.dp),
                                    modifier = Modifier.height(32.dp)
                                ) {
                                    Text("+ 규칙", fontSize = 11.sp, color = Color.White)
                                }
                            }
                        }

                        if (!isEventCardExpanded) {
                            Text(
                                text = "최근 스캔: ${viewModel.lastEventStatus}",
                                fontSize = 11.sp,
                                color = Color(0xFFE65100),
                                modifier = Modifier.clickable { isEventCardExpanded = true }
                            )
                        } else {
                            Spacer(modifier = Modifier.height(8.dp))

                            Text(
                                text = "스캔 주기 선택:",
                                fontSize = 11.sp,
                                fontWeight = FontWeight.Bold,
                                color = Color.DarkGray
                            )
                            Row(
                                horizontalArrangement = Arrangement.spacedBy(6.dp),
                                modifier = Modifier.fillMaxWidth()
                            ) {
                                listOf(1, 5, 10, 30).forEach { minutes ->
                                    val selected = viewModel.autoEventIntervalMinutes == minutes
                                    FilterChip(
                                        selected = selected,
                                        onClick = { viewModel.updateAutoEventInterval(context, minutes) },
                                        label = { Text("${minutes}분", fontSize = 11.sp) },
                                        colors = FilterChipDefaults.filterChipColors(
                                            selectedContainerColor = Color(0xFFE65100),
                                            selectedLabelColor = Color.White
                                        )
                                    )
                                }
                            }

                            Spacer(modifier = Modifier.height(6.dp))

                            Text(
                                text = "※ VLM 답변에 '[yes]'가 포함된 경우에만 서버로 event를 전송합니다.",
                                fontSize = 10.sp,
                                color = Color(0xFFD84315),
                                fontWeight = FontWeight.Bold
                            )

                            Spacer(modifier = Modifier.height(6.dp))

                            if (viewModel.eventRules.isEmpty()) {
                                Text("등록된 이벤트 감지 규칙이 없습니다.", fontSize = 12.sp, color = Color.Gray)
                            } else {
                                viewModel.eventRules.forEach { rule ->
                                    Row(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .padding(vertical = 4.dp)
                                            .background(Color.White, RoundedCornerShape(6.dp))
                                            .padding(horizontal = 8.dp, vertical = 6.dp),
                                        verticalAlignment = Alignment.CenterVertically
                                    ) {
                                        val badgeColor = when (rule.severity) {
                                            "critical" -> Color.Red
                                            "warning" -> Color(0xFFF57C00)
                                            else -> Color(0xFF1976D2)
                                        }

                                        Box(
                                            modifier = Modifier
                                                .size(8.dp)
                                                .background(badgeColor, CircleShape)
                                        )
                                        Spacer(modifier = Modifier.width(6.dp))

                                        Column(modifier = Modifier.weight(1f)) {
                                            val descText = if (rule.description.isNotBlank()) " (${rule.description})" else ""
                                            Text(
                                                text = "[${rule.severity}] ${rule.eventCode}$descText",
                                                fontSize = 12.sp,
                                                fontWeight = FontWeight.Bold,
                                                color = Color.Black
                                            )
                                            Text(
                                                text = rule.conditionPrompt,
                                                fontSize = 11.sp,
                                                color = Color.DarkGray,
                                                maxLines = 1
                                            )
                                        }

                                        Switch(
                                            checked = rule.isEnabled,
                                            onCheckedChange = { viewModel.toggleEventRule(context, rule.id) },
                                            modifier = Modifier.size(36.dp)
                                        )

                                        Spacer(modifier = Modifier.width(8.dp))

                                        IconButton(
                                            onClick = {
                                                editingEventRuleId = rule.id
                                                showAddEventRuleDialog = true
                                            },
                                            modifier = Modifier.size(24.dp)
                                        ) {
                                            Icon(
                                                imageVector = Icons.Default.Edit,
                                                contentDescription = "수정",
                                                tint = Color.Gray,
                                                modifier = Modifier.size(16.dp)
                                            )
                                        }

                                        Spacer(modifier = Modifier.width(4.dp))

                                        IconButton(
                                            onClick = { viewModel.deleteEventRule(context, rule.id) },
                                            modifier = Modifier.size(24.dp)
                                        ) {
                                            Icon(
                                                imageVector = Icons.Default.Delete,
                                                contentDescription = "삭제",
                                                tint = Color.Gray,
                                                modifier = Modifier.size(16.dp)
                                            )
                                        }
                                    }
                                }
                            }

                            Spacer(modifier = Modifier.height(6.dp))

                            Text(
                                text = "최근 스캔: ${viewModel.lastEventStatus}",
                                fontSize = 11.sp,
                                color = Color(0xFFE65100),
                                fontWeight = FontWeight.Bold
                            )

                            Spacer(modifier = Modifier.height(10.dp))

                            // SMS Notification Section
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .background(Color.White, RoundedCornerShape(6.dp))
                                    .border(1.dp, Color(0xFFFFB74D), RoundedCornerShape(6.dp))
                                    .padding(10.dp)
                            ) {
                                Column {
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.SpaceBetween
                                    ) {
                                        Text(
                                            text = "📱 비상 SMS 알림 발송",
                                            fontSize = 12.sp,
                                            fontWeight = FontWeight.Bold,
                                            color = Color(0xFFE65100)
                                        )
                                        Switch(
                                            checked = viewModel.isSmsEnabled,
                                            onCheckedChange = { enabled ->
                                                if (enabled) {
                                                    val hasSmsPermission = ContextCompat.checkSelfPermission(
                                                        context,
                                                        Manifest.permission.SEND_SMS
                                                    ) == PackageManager.PERMISSION_GRANTED

                                                    if (hasSmsPermission) {
                                                        viewModel.toggleSms(context, true)
                                                    } else {
                                                        smsPermissionLauncher.launch(Manifest.permission.SEND_SMS)
                                                    }
                                                } else {
                                                    viewModel.toggleSms(context, false)
                                                }
                                            },
                                            modifier = Modifier.size(36.dp)
                                        )
                                    }

                                    if (viewModel.isSmsEnabled) {
                                        Spacer(modifier = Modifier.height(6.dp))
                                        Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            modifier = Modifier.fillMaxWidth()
                                        ) {
                                            Text(
                                                text = "수신 번호: ",
                                                fontSize = 11.sp,
                                                fontWeight = FontWeight.Bold,
                                                color = Color.DarkGray
                                            )
                                            OutlinedTextField(
                                                value = viewModel.smsPhoneNumber,
                                                onValueChange = { viewModel.updateSmsPhoneNumber(context, it) },
                                                singleLine = true,
                                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                                                modifier = Modifier
                                                    .fillMaxWidth()
                                                    .heightIn(min = 46.dp),
                                                textStyle = LocalTextStyle.current.copy(fontSize = 12.sp),
                                                placeholder = { Text("01012345678 (선택)", fontSize = 11.sp, color = Color.Gray) }
                                            )
                                        }
                                        Spacer(modifier = Modifier.height(2.dp))
                                        Text(
                                            text = "※ 번호 입력은 선택사항입니다. 설정 시 비상 문자가 자동 발송됩니다.",
                                            fontSize = 10.sp,
                                            color = Color.Gray
                                        )
                                    }
                                }
                            }
                        }
                    }
                }

                // [3] 질의 및 응답 Section (Query & Answer Integrated)
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 8.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            text = "💬",
                            fontSize = 16.sp
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text(
                            text = "질의 및 응답",
                            fontSize = 17.sp,
                            fontWeight = FontWeight.Bold,
                            color = Color(0xFF1B5E20)
                        )
                    }

                    if (viewModel.isVlmProcessing) {
                        Box(
                            modifier = Modifier
                                .background(Color(0xFFFFCC80), RoundedCornerShape(10.dp))
                                .padding(horizontal = 8.dp, vertical = 2.dp)
                        ) {
                            Text(
                                text = "⏳ VLM 처리 중...",
                                fontSize = 11.sp,
                                fontWeight = FontWeight.Bold,
                                color = Color(0xFFE65100)
                            )
                        }
                    } else {
                        Box(
                            modifier = Modifier
                                .background(Color(0xFFE8F5E9), RoundedCornerShape(10.dp))
                                .padding(horizontal = 8.dp, vertical = 2.dp)
                        ) {
                            Text(
                                text = "✨ AI 비전 분석 대기",
                                fontSize = 11.sp,
                                fontWeight = FontWeight.Bold,
                                color = Color(0xFF2E7D32)
                            )
                        }
                    }
                }

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.Top,
                    horizontalArrangement = Arrangement.spacedBy(12.dp)
                ) {
                    // Left Image Preview Box (50% width)
                    Box(
                        modifier = Modifier
                            .weight(1f)
                            .height(140.dp)
                            .clip(RoundedCornerShape(8.dp))
                            .background(Color(0xFFE0E0E0))
                            .border(1.dp, Color.Gray, RoundedCornerShape(8.dp))
                            .clickable {
                                if (viewModel.selectedImageBitmap != null) {
                                    showFullImageDialog = true
                                } else {
                                    imagePickerLauncher.launch("image/*")
                                }
                            },
                        contentAlignment = Alignment.Center
                    ) {
                        val bitmap = viewModel.selectedImageBitmap
                        if (bitmap != null) {
                            Image(
                                bitmap = bitmap.asImageBitmap(),
                                contentDescription = "첨부된 이미지",
                                contentScale = ContentScale.FillWidth,
                                modifier = Modifier.fillMaxSize()
                            )
                            Box(
                                modifier = Modifier
                                    .size(24.dp)
                                    .align(Alignment.TopEnd)
                                    .background(Color.Red, CircleShape)
                                    .clickable {
                                        viewModel.removeImage()
                                    },
                                contentAlignment = Alignment.Center
                            ) {
                                Icon(
                                    imageVector = Icons.Default.Close,
                                    contentDescription = "이미지 삭제",
                                    tint = Color.White,
                                    modifier = Modifier.size(16.dp)
                                )
                            }
                        } else {
                            Icon(
                                imageVector = Icons.Default.Add,
                                contentDescription = "이미지 첨부",
                                tint = Color.Black,
                                modifier = Modifier.size(56.dp)
                            )
                        }
                    }

                    // Right Query Prompt Text Field (50% width)
                    OutlinedTextField(
                        value = viewModel.queryText,
                        onValueChange = { viewModel.updateQueryText(it) },
                        modifier = Modifier
                            .weight(1f)
                            .height(140.dp),
                        colors = OutlinedTextFieldDefaults.colors(
                            unfocusedBorderColor = Color.Gray,
                            focusedBorderColor = Color.DarkGray,
                            unfocusedContainerColor = Color.White,
                            focusedContainerColor = Color.White,
                            focusedTextColor = Color.Black,
                            unfocusedTextColor = Color.Black
                        ),
                        shape = RoundedCornerShape(8.dp),
                        placeholder = {
                            Text("질의할 내용을 입력하세요.", color = Color.Gray)
                        }
                    )
                }

                Spacer(modifier = Modifier.height(8.dp))

                // Horizontally Aligned Buttons Row (Rear Camera on Left, Send & Reset on Right)
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp)
                ) {
                    // Left Column (50%): Rear Camera Button (Directly under the Image Preview Box)
                    Button(
                        onClick = {
                            val hasPermission = ContextCompat.checkSelfPermission(
                                context,
                                Manifest.permission.CAMERA
                            ) == PackageManager.PERMISSION_GRANTED

                            if (hasPermission) {
                                viewModel.captureRearCameraImage(context) { errorMsg ->
                                    Toast.makeText(context, errorMsg, Toast.LENGTH_SHORT).show()
                                }
                            } else {
                                cameraPermissionLauncher.launch(Manifest.permission.CAMERA)
                            }
                        },
                        enabled = !viewModel.isCapturingCamera,
                        shape = RoundedCornerShape(8.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = Color(0xFF455A64),
                            contentColor = Color.White,
                            disabledContainerColor = Color.LightGray,
                            disabledContentColor = Color.DarkGray
                        ),
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 2.dp),
                        modifier = Modifier
                            .weight(1f)
                            .height(42.dp)
                    ) {
                        Text(
                            text = if (viewModel.isCapturingCamera) "촬영중..." else "📷 후면카메라",
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Bold,
                            maxLines = 1
                        )
                    }

                    // Right Column (50%): Send and Reset Buttons (Directly under the Query Text Field)
                    Row(
                        modifier = Modifier.weight(1f),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        // Send Button
                        Button(
                            onClick = { viewModel.sendQuery() },
                            enabled = !viewModel.isLoading,
                            shape = RoundedCornerShape(8.dp),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = Color(0xFF2E7D32),
                                contentColor = Color.White,
                                disabledContainerColor = Color.LightGray,
                                disabledContentColor = Color.DarkGray
                            ),
                            contentPadding = PaddingValues(horizontal = 6.dp, vertical = 2.dp),
                            modifier = Modifier
                                .weight(1f)
                                .height(42.dp)
                        ) {
                            Text(
                                text = if (viewModel.isLoading) "질의 중..." else "🚀 VLM질의",
                                fontSize = 13.sp,
                                fontWeight = FontWeight.Bold,
                                maxLines = 1,
                                softWrap = false
                            )
                        }

                        // Reset Button
                        Button(
                            onClick = { viewModel.resetQuery() },
                            shape = RoundedCornerShape(8.dp),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = Color(0xFFCFD8DC),
                                contentColor = Color(0xFF263238)
                            ),
                            contentPadding = PaddingValues(horizontal = 6.dp, vertical = 2.dp),
                            modifier = Modifier
                                .weight(1f)
                                .height(42.dp)
                        ) {
                            Text(
                                text = "🔄 리셋",
                                fontSize = 13.sp,
                                fontWeight = FontWeight.Bold,
                                maxLines = 1,
                                softWrap = false
                            )
                        }
                    }
                }

                Spacer(modifier = Modifier.height(12.dp))

                // Integrated Response Box inside "질의 및 응답" (Click to expand wide)
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .background(if (viewModel.answerText.isNotEmpty()) Color(0xFFF1F8E9) else Color(0xFFF5F5F5))
                        .border(
                            1.dp,
                            if (viewModel.isVlmProcessing) Color(0xFFE65100) else if (viewModel.answerText.isNotEmpty()) Color(0xFFA5D6A7) else Color(0xFFE0E0E0),
                            RoundedCornerShape(8.dp)
                        )
                        .clickable {
                            if (viewModel.answerText.isNotEmpty()) {
                                showFullAnswerDialog = true
                            }
                        }
                        .padding(12.dp)
                ) {
                    Column {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(
                                text = "🤖 VLM 응답",
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Bold,
                                color = if (viewModel.answerText.isNotEmpty()) Color(0xFF2E7D32) else Color.Gray
                            )
                            if (viewModel.answerText.isNotEmpty()) {
                                Text(
                                    text = "🔍 터치하여 넓게 보기",
                                    fontSize = 11.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = Color(0xFF1976D2)
                                )
                            }
                        }

                        Spacer(modifier = Modifier.height(4.dp))

                        if (viewModel.isVlmProcessing) {
                            LinearProgressIndicator(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(vertical = 4.dp),
                                color = Color(0xFFE65100)
                            )
                            Text(
                                text = "VLM 처리 중입니다 (${viewModel.vlmStatusMessage})...",
                                fontSize = 12.sp,
                                color = Color(0xFFD84315)
                            )
                        } else if (viewModel.answerText.isEmpty()) {
                            Text(
                                text = "질의를 전송하면 응답이 여기에 표시됩니다. (터치 시 넓게 보기)",
                                fontSize = 12.sp,
                                color = Color.Gray
                            )
                        } else {
                            Text(
                                text = viewModel.answerText,
                                fontSize = 13.sp,
                                color = if (viewModel.answerText.startsWith("오류")) Color.Red else Color.Black,
                                maxLines = 3,
                                overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis
                            )
                        }
                    }
                }

                Spacer(modifier = Modifier.height(16.dp))

                // [5] 로그: Real-time Terminal Log Section
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 4.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            text = "📟",
                            fontSize = 16.sp
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text(
                            text = "실시간 서버 통신 로그",
                            fontSize = 17.sp,
                            fontWeight = FontWeight.Bold,
                            color = Color.Black
                        )
                        Spacer(modifier = Modifier.width(8.dp))
                        Box(
                            modifier = Modifier
                                .background(Color(0xFF333333), RoundedCornerShape(8.dp))
                                .padding(horizontal = 6.dp, vertical = 2.dp)
                        ) {
                            Text(
                                text = "${viewModel.wsLogs.size}건",
                                fontSize = 10.sp,
                                fontWeight = FontWeight.Bold,
                                color = Color(0xFF4CAF50)
                            )
                        }
                    }

                    TextButton(
                        onClick = { viewModel.clearWsLogs() },
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 2.dp)
                    ) {
                        Text("로그 지우기", fontSize = 12.sp, color = Color.Gray)
                    }
                }

                Spacer(modifier = Modifier.height(4.dp))

                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(140.dp)
                        .border(1.5.dp, Color.DarkGray, RoundedCornerShape(4.dp))
                        .background(Color(0xFF1E1E1E))
                        .padding(10.dp)
                ) {
                    val logScrollState = rememberScrollState()

                    LaunchedEffect(viewModel.wsLogs.size) {
                        if (viewModel.wsLogs.isNotEmpty()) {
                            logScrollState.animateScrollTo(logScrollState.maxValue)
                        }
                    }

                    SelectionContainer {
                        Box(
                            modifier = Modifier
                                .fillMaxSize()
                                .verticalScroll(logScrollState)
                        ) {
                            if (viewModel.wsLogs.isEmpty()) {
                                Text(
                                    text = "실시간 서버 메시지가 여기에 표시됩니다.",
                                    color = Color.Gray,
                                    fontSize = 12.sp,
                                    fontFamily = FontFamily.Monospace
                                )
                            } else {
                                Text(
                                    text = viewModel.wsLogs.joinToString("\n"),
                                    color = Color(0xFF4CAF50),
                                    fontSize = 12.sp,
                                    fontFamily = FontFamily.Monospace,
                                    lineHeight = 16.sp
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    // Add / Edit Event Rule Dialog
    if (showAddEventRuleDialog) {
        val editingRule = editingEventRuleId?.let { id ->
            viewModel.eventRules.firstOrNull { it.id == id }
        }
        var tempCode by remember(editingEventRuleId) { mutableStateOf(editingRule?.eventCode ?: "") }
        var tempDescription by remember(editingEventRuleId) { mutableStateOf(editingRule?.description ?: "") }
        var tempSeverity by remember(editingEventRuleId) { mutableStateOf(editingRule?.severity ?: "warning") }
        var tempPrompt by remember(editingEventRuleId) { mutableStateOf(editingRule?.conditionPrompt ?: "") }

        AlertDialog(
            onDismissRequest = {
                showAddEventRuleDialog = false
                editingEventRuleId = null
            },
            title = {
                Text(
                    text = if (editingRule != null) "이벤트 감지 규칙 수정" else "신규 이벤트 감지 규칙 추가",
                    fontWeight = FontWeight.Bold
                )
            },
            text = {
                Column {
                    Text("Event Code (예: smoke_suspected)", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                    OutlinedTextField(
                        value = tempCode,
                        onValueChange = { tempCode = it },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth()
                    )

                    Spacer(modifier = Modifier.height(8.dp))

                    Text("Event Code 설명 (예: 연기 및 화재 징후 감지)", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                    OutlinedTextField(
                        value = tempDescription,
                        onValueChange = { tempDescription = it },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                        placeholder = { Text("규칙 설명을 입력하세요.", color = Color.Gray) }
                    )

                    Spacer(modifier = Modifier.height(8.dp))

                    Text("Severity (critical / warning / info)", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        listOf("critical", "warning", "info").forEach { sev ->
                            FilterChip(
                                selected = tempSeverity == sev,
                                onClick = { tempSeverity = sev },
                                label = { Text(sev, fontSize = 11.sp) }
                            )
                        }
                    }

                    Spacer(modifier = Modifier.height(8.dp))

                    Text("VLM 감지 프롬프트 문구", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                    OutlinedTextField(
                        value = tempPrompt,
                        onValueChange = { tempPrompt = it },
                        modifier = Modifier.fillMaxWidth().height(80.dp),
                        placeholder = { Text("If you find smoke or fire, say [yes] or [no].", color = Color.Gray) }
                    )
                }
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        if (tempCode.isNotBlank() && tempPrompt.isNotBlank()) {
                            if (editingRule != null) {
                                viewModel.updateEventRule(
                                    context = context,
                                    ruleId = editingRule.id,
                                    code = tempCode,
                                    description = tempDescription,
                                    severity = tempSeverity,
                                    prompt = tempPrompt
                                )
                            } else {
                                viewModel.addEventRule(context, tempCode, tempDescription, tempSeverity, tempPrompt)
                            }
                            showAddEventRuleDialog = false
                            editingEventRuleId = null
                        }
                    }
                ) {
                    Text(if (editingRule != null) "수정" else "추가")
                }
            },
            dismissButton = {
                TextButton(
                    onClick = {
                        showAddEventRuleDialog = false
                        editingEventRuleId = null
                    }
                ) {
                    Text("취소")
                }
            }
        )
    }

    // Endpoint & Model Settings Dialog
    if (showEndpointDialog) {
        var tempEndpoint by remember { mutableStateOf(viewModel.endpointUrl) }
        var tempModelName by remember { mutableStateOf(viewModel.modelName) }
        var tempPhotoSharing by remember { mutableStateOf(viewModel.isPhotoSharingEnabled) }

        AlertDialog(
            onDismissRequest = { showEndpointDialog = false },
            title = { Text("앱 및 모델 설정", fontWeight = FontWeight.Bold) },
            text = {
                Column {
                    Text(
                        text = "로컬 LLM API Endpoint URL",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Bold,
                        color = Color.DarkGray
                    )
                    Text(
                        text = "(에뮬레이터: http://10.0.2.2:8000/v1)",
                        fontSize = 11.sp,
                        color = Color.Gray
                    )
                    Spacer(modifier = Modifier.height(4.dp))
                    OutlinedTextField(
                        value = tempEndpoint,
                        onValueChange = { tempEndpoint = it },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth()
                    )

                    Spacer(modifier = Modifier.height(16.dp))

                    Text(
                        text = "LLM 모델명",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Bold,
                        color = Color.DarkGray
                    )
                    Spacer(modifier = Modifier.height(4.dp))
                    OutlinedTextField(
                        value = tempModelName,
                        onValueChange = { tempModelName = it },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                        placeholder = { Text("Qwen2-VL-2B") }
                    )

                    Spacer(modifier = Modifier.height(16.dp))
                    HorizontalDivider(color = Color(0xFFE0E0E0))
                    Spacer(modifier = Modifier.height(12.dp))

                    // 현장 사진 공유 (EDGE-VLM-PHOTO-001)
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { tempPhotoSharing = !tempPhotoSharing },
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Checkbox(
                            checked = tempPhotoSharing,
                            onCheckedChange = { tempPhotoSharing = it },
                            colors = CheckboxDefaults.colors(checkedColor = MaterialTheme.colorScheme.primary)
                        )
                        Spacer(modifier = Modifier.width(8.dp))
                        Column {
                            Text(
                                text = "현장 사진 공유",
                                fontSize = 14.sp,
                                fontWeight = FontWeight.Bold,
                                color = Color.Black
                            )
                            Text(
                                text = "서버/웹의 실시간 현장 사진 단일 캡처 요청 허용",
                                fontSize = 11.sp,
                                color = Color.Gray
                            )
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        viewModel.updateEndpointUrl(context, tempEndpoint)
                        viewModel.updateModelName(context, tempModelName)
                        viewModel.togglePhotoSharing(context, tempPhotoSharing)
                        showEndpointDialog = false
                    }
                ) {
                    Text("저장")
                }
            },
            dismissButton = {
                TextButton(onClick = { showEndpointDialog = false }) {
                    Text("취소")
                }
            }
        )
    }

    // Full Screen Image Dialog (Displays exact VLM input image)
    if (showFullImageDialog && viewModel.selectedImageBitmap != null) {
        val rawBitmap = viewModel.selectedImageBitmap!!
        val vlmBitmap = viewModel.getVlmInputBitmap(rawBitmap)

        Dialog(
            onDismissRequest = { showFullImageDialog = false },
            properties = DialogProperties(usePlatformDefaultWidth = false)
        ) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(Color.Black.copy(alpha = 0.92f))
                    .clickable { showFullImageDialog = false },
                contentAlignment = Alignment.Center
            ) {
                Image(
                    bitmap = vlmBitmap.asImageBitmap(),
                    contentDescription = "VLM 입력 이미지",
                    contentScale = ContentScale.Fit,
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(top = 60.dp, bottom = 24.dp, start = 16.dp, end = 16.dp)
                )

                // Top Resolution Info Badge
                Column(
                    modifier = Modifier
                        .align(Alignment.TopCenter)
                        .padding(top = 20.dp),
                    horizontalAlignment = Alignment.CenterHorizontally
                ) {
                    Text(
                        text = "VLM 실제 입력 이미지",
                        fontSize = 16.sp,
                        fontWeight = FontWeight.Bold,
                        color = Color.White
                    )
                    Text(
                        text = "해상도: ${vlmBitmap.width} × ${vlmBitmap.height}px (원본: ${rawBitmap.width} × ${rawBitmap.height}px)",
                        fontSize = 12.sp,
                        color = Color(0xFFFFEB3B),
                        fontWeight = FontWeight.Bold
                    )
                }

                IconButton(
                    onClick = { showFullImageDialog = false },
                    modifier = Modifier
                        .align(Alignment.TopEnd)
                        .padding(16.dp)
                        .background(Color.Gray.copy(alpha = 0.6f), CircleShape)
                ) {
                    Icon(
                        imageVector = Icons.Default.Close,
                        contentDescription = "닫기",
                        tint = Color.White
                    )
                }
            }
        }
    }

    // Full Answer Expanded Dialog (Tap to view full VLM response)
    if (showFullAnswerDialog) {
        AlertDialog(
            onDismissRequest = { showFullAnswerDialog = false },
            title = {
                Text(
                    text = "🤖 VLM 응답 결과 (전체)",
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold,
                    color = Color(0xFF2E7D32)
                )
            },
            text = {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(max = 420.dp)
                        .background(Color(0xFFF9F9F9), RoundedCornerShape(8.dp))
                        .padding(12.dp)
                ) {
                    val answerDialogScroll = rememberScrollState()
                    SelectionContainer {
                        Text(
                            text = viewModel.answerText,
                            fontSize = 15.sp,
                            color = if (viewModel.answerText.startsWith("오류")) Color.Red else Color.Black,
                            lineHeight = 22.sp,
                            modifier = Modifier.verticalScroll(answerDialogScroll)
                        )
                    }
                }
            },
            confirmButton = {
                Button(
                    onClick = { showFullAnswerDialog = false },
                    colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF2E7D32))
                ) {
                    Text("닫기", color = Color.White)
                }
            }
        )
    }
}
