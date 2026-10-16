package com.example.connectvlm.ui

import android.Manifest
import android.content.pm.PackageManager
import android.net.Uri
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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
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
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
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

    LaunchedEffect(Unit) {
        viewModel.loadSettings(context)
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
            // Header Bar (Green background, dark text centered)
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(Color(0xFF008000))
                    .padding(vertical = 12.dp, horizontal = 16.dp)
            ) {
                Text(
                    text = "로컬 LLM에 질의",
                    color = Color.Black,
                    fontSize = 20.sp,
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.align(Alignment.Center)
                )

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
                    .verticalScroll(rememberScrollState())
            ) {
                // IoT Edge Server Connection Card (Expandable)
                Card(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 16.dp),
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

                        if (!isServerSettingsExpanded) {
                            Spacer(modifier = Modifier.height(4.dp))
                            Text(
                                text = "ID: ${viewModel.deviceId} | 누르면 상세 설정이 열립니다.",
                                fontSize = 11.sp,
                                color = Color.Gray,
                                modifier = Modifier.clickable { isServerSettingsExpanded = true }
                            )
                        } else {
                            Spacer(modifier = Modifier.height(8.dp))

                            // Device ID Field
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier.fillMaxWidth()
                            ) {
                                Text(
                                    text = "장치 ID: ",
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = Color.DarkGray,
                                    modifier = Modifier.width(80.dp)
                                )
                                OutlinedTextField(
                                    value = viewModel.deviceId,
                                    onValueChange = { viewModel.updateDeviceId(context, it) },
                                    singleLine = true,
                                    modifier = Modifier
                                        .weight(1f)
                                        .heightIn(min = 54.dp),
                                    textStyle = LocalTextStyle.current.copy(fontSize = 13.sp)
                                )
                            }

                            Spacer(modifier = Modifier.height(6.dp))

                            // Server WSS URL Field
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier.fillMaxWidth()
                            ) {
                                Text(
                                    text = "서버 WSS: ",
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = Color.DarkGray,
                                    modifier = Modifier.width(80.dp)
                                )
                                OutlinedTextField(
                                    value = viewModel.serverWssUrl,
                                    onValueChange = { viewModel.updateServerWssUrl(context, it) },
                                    singleLine = true,
                                    modifier = Modifier
                                        .weight(1f)
                                        .heightIn(min = 54.dp),
                                    textStyle = LocalTextStyle.current.copy(fontSize = 13.sp)
                                )
                            }

                            Spacer(modifier = Modifier.height(6.dp))

                            // Device Token Field
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier.fillMaxWidth()
                            ) {
                                Text(
                                    text = "장치 토큰: ",
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = Color.DarkGray,
                                    modifier = Modifier.width(80.dp)
                                )
                                OutlinedTextField(
                                    value = viewModel.deviceToken,
                                    onValueChange = { viewModel.updateDeviceToken(context, it) },
                                    singleLine = true,
                                    modifier = Modifier
                                        .weight(1f)
                                        .heightIn(min = 54.dp),
                                    textStyle = LocalTextStyle.current.copy(fontSize = 13.sp)
                                )
                            }
                        }
                    }
                }

                // Protocol Test (Report & Event) Card
                var isProtocolTestExpanded by remember { mutableStateOf(false) }

                Card(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 16.dp),
                    colors = CardDefaults.cardColors(containerColor = Color(0xFFF0F4F8)),
                    border = BorderStroke(1.dp, Color(0xFFB0BEC5))
                ) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { isProtocolTestExpanded = !isProtocolTestExpanded },
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween
                        ) {
                            Text(
                                text = "프로토콜 테스트 (Report / Event)",
                                fontSize = 14.sp,
                                fontWeight = FontWeight.Bold,
                                color = Color(0xFF1565C0)
                            )
                            Text(
                                text = if (isProtocolTestExpanded) "▲ 접기" else "▼ 펼치기",
                                fontSize = 12.sp,
                                color = Color.Gray
                            )
                        }

                        if (isProtocolTestExpanded) {
                            Spacer(modifier = Modifier.height(10.dp))

                            // 1. Report Testing
                            Text(
                                text = "주기적 보고 (Report) 테스트:",
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Bold,
                                color = Color.DarkGray
                            )
                            Spacer(modifier = Modifier.height(4.dp))
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                OutlinedTextField(
                                    value = viewModel.reportText,
                                    onValueChange = { viewModel.updateReportText(it) },
                                    singleLine = true,
                                    modifier = Modifier
                                        .weight(1f)
                                        .heightIn(min = 50.dp),
                                    textStyle = LocalTextStyle.current.copy(fontSize = 12.sp)
                                )
                                Spacer(modifier = Modifier.width(8.dp))
                                Button(
                                    onClick = { viewModel.sendManualReport() },
                                    colors = ButtonDefaults.buttonColors(
                                        containerColor = Color(0xFF1565C0),
                                        contentColor = Color.White
                                    ),
                                    contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                                    modifier = Modifier.height(42.dp)
                                ) {
                                    Text("Report 전송", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                                }
                            }

                            Spacer(modifier = Modifier.height(12.dp))

                            // 2. Event Testing
                            Text(
                                text = "이벤트 알림 (Event) 테스트:",
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Bold,
                                color = Color.DarkGray
                            )
                            Spacer(modifier = Modifier.height(4.dp))

                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(8.dp)
                            ) {
                                OutlinedTextField(
                                    value = viewModel.eventCode,
                                    onValueChange = { viewModel.updateEventCode(it) },
                                    singleLine = true,
                                    label = { Text("Event Code", fontSize = 10.sp) },
                                    modifier = Modifier
                                        .weight(1f)
                                        .heightIn(min = 50.dp),
                                    textStyle = LocalTextStyle.current.copy(fontSize = 12.sp)
                                )

                                OutlinedTextField(
                                    value = viewModel.eventSeverity,
                                    onValueChange = { viewModel.updateEventSeverity(it) },
                                    singleLine = true,
                                    label = { Text("Severity", fontSize = 10.sp) },
                                    modifier = Modifier
                                        .width(110.dp)
                                        .heightIn(min = 50.dp),
                                    textStyle = LocalTextStyle.current.copy(fontSize = 12.sp)
                                )
                            }

                            Spacer(modifier = Modifier.height(6.dp))

                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                OutlinedTextField(
                                    value = viewModel.eventText,
                                    onValueChange = { viewModel.updateEventText(it) },
                                    singleLine = true,
                                    modifier = Modifier
                                        .weight(1f)
                                        .heightIn(min = 50.dp),
                                    textStyle = LocalTextStyle.current.copy(fontSize = 12.sp)
                                )
                                Spacer(modifier = Modifier.width(8.dp))
                                Button(
                                    onClick = { viewModel.sendManualEvent() },
                                    colors = ButtonDefaults.buttonColors(
                                        containerColor = Color(0xFFC62828),
                                        contentColor = Color.White
                                    ),
                                    contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                                    modifier = Modifier.height(42.dp)
                                ) {
                                    Text("Event 전송", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                                }
                            }
                        }
                    }
                }

                // "답변:" Section
                Text(
                    text = "답변:",
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold,
                    color = Color.Black,
                    modifier = Modifier.padding(bottom = 8.dp)
                )

                // Answer Output Box (Reduced height to 140.dp)
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(140.dp)
                        .border(1.5.dp, Color.Gray)
                        .background(Color.White)
                        .padding(12.dp)
                ) {
                    val answerScroll = rememberScrollState()
                    SelectionContainer {
                        Box(
                            modifier = Modifier
                                .fillMaxSize()
                                .verticalScroll(answerScroll)
                        ) {
                            if (viewModel.answerText.isEmpty()) {
                                Text(
                                    text = "LLM 응답 또는 서버 질의 응답이 여기에 표시됩니다.",
                                    color = Color.LightGray,
                                    fontSize = 15.sp
                                )
                            } else {
                                Text(
                                    text = viewModel.answerText,
                                    color = if (viewModel.answerText.startsWith("오류")) Color.Red else Color.Black,
                                    fontSize = 16.sp,
                                    fontWeight = if (viewModel.isLoading) FontWeight.Bold else FontWeight.Normal
                                )
                            }
                        }
                    }
                }

                Spacer(modifier = Modifier.height(16.dp))

                // "서버 통신 로그:" Section Header
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = "서버 통신 로그:",
                        fontSize = 18.sp,
                        fontWeight = FontWeight.Bold,
                        color = Color.Black
                    )
                    TextButton(
                        onClick = { viewModel.clearWsLogs() },
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 2.dp)
                    ) {
                        Text("로그 지우기", fontSize = 12.sp, color = Color.Gray)
                    }
                }

                Spacer(modifier = Modifier.height(4.dp))

                // Real-time Server Communication Log Box (Dark terminal style)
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

                Spacer(modifier = Modifier.height(20.dp))

                // "질의:" Section
                Text(
                    text = "질의:",
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold,
                    color = Color.Black,
                    modifier = Modifier.padding(bottom = 8.dp)
                )

                // Query Row: Left (Image Picker Box + Rear Camera Button) + Right (Query Input Text Box)
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.Top
                ) {
                    // Left Column: 2x Enlarged Image Picker (140dp) + Rear Camera Button
                    Column(
                        horizontalAlignment = Alignment.CenterHorizontally,
                        modifier = Modifier.width(140.dp)
                    ) {
                        // Image attachment (+) button or thumbnail preview (2x size: 140dp x 140dp)
                        Box(
                            modifier = Modifier
                                .size(140.dp)
                                .clip(RoundedCornerShape(8.dp))
                                .background(Color(0xFFC8C8C8))
                                .border(1.dp, Color.Gray, RoundedCornerShape(8.dp))
                                .clickable {
                                    imagePickerLauncher.launch("image/*")
                                },
                            contentAlignment = Alignment.Center
                        ) {
                            val bitmap = viewModel.selectedImageBitmap
                            if (bitmap != null) {
                                Image(
                                    bitmap = bitmap.asImageBitmap(),
                                    contentDescription = "첨부된 이미지",
                                    contentScale = ContentScale.Crop,
                                    modifier = Modifier.fillMaxSize()
                                )
                                // Small Close Badge to remove image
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

                        Spacer(modifier = Modifier.height(8.dp))

                        // "후면카메라" Button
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
                            shape = RoundedCornerShape(6.dp),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = Color(0xFFC0C0C0),
                                contentColor = Color.Black,
                                disabledContainerColor = Color.LightGray,
                                disabledContentColor = Color.DarkGray
                            ),
                            contentPadding = PaddingValues(horizontal = 4.dp, vertical = 2.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .height(38.dp)
                        ) {
                            Text(
                                text = if (viewModel.isCapturingCamera) "촬영중..." else "후면카메라",
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Bold,
                                maxLines = 1
                            )
                        }
                    }

                    Spacer(modifier = Modifier.width(12.dp))

                    // Query Text Box
                    OutlinedTextField(
                        value = viewModel.queryText,
                        onValueChange = { viewModel.updateQueryText(it) },
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(186.dp),
                        colors = OutlinedTextFieldDefaults.colors(
                            unfocusedBorderColor = Color.Gray,
                            focusedBorderColor = Color.DarkGray,
                            unfocusedContainerColor = Color.White,
                            focusedContainerColor = Color.White,
                            focusedTextColor = Color.Black,
                            unfocusedTextColor = Color.Black
                        ),
                        shape = RoundedCornerShape(0.dp),
                        placeholder = {
                            Text("질의할 내용을 입력하세요.", color = Color.Gray)
                        }
                    )
                }

                Spacer(modifier = Modifier.height(16.dp))

                // Action Buttons Row: Send ("전송") and Reset ("질의 리셋")
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(start = 152.dp), // Align with query text field
                    horizontalArrangement = Arrangement.spacedBy(12.dp)
                ) {
                    Button(
                        onClick = { viewModel.sendQuery() },
                        enabled = !viewModel.isLoading,
                        shape = RoundedCornerShape(12.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = Color(0xFFC0C0C0),
                            contentColor = Color.Black,
                            disabledContainerColor = Color.LightGray,
                            disabledContentColor = Color.DarkGray
                        ),
                        modifier = Modifier.height(42.dp)
                    ) {
                        Text(
                            text = if (viewModel.isLoading) "전송 중..." else "전송",
                            fontSize = 16.sp,
                            fontWeight = FontWeight.Bold
                        )
                    }

                    Button(
                        onClick = { viewModel.resetQuery() },
                        shape = RoundedCornerShape(12.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = Color(0xFFE0E0E0),
                            contentColor = Color.Black
                        ),
                        modifier = Modifier.height(42.dp)
                    ) {
                        Text(
                            text = "질의 리셋",
                            fontSize = 16.sp,
                            fontWeight = FontWeight.Normal
                        )
                    }
                }
            }
        }
    }

    // Endpoint & Model Settings Dialog
    if (showEndpointDialog) {
        var tempEndpoint by remember { mutableStateOf(viewModel.endpointUrl) }
        var tempModelName by remember { mutableStateOf(viewModel.modelName) }

        AlertDialog(
            onDismissRequest = { showEndpointDialog = false },
            title = { Text("LLM API 및 모델 설정", fontWeight = FontWeight.Bold) },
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
                }
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        viewModel.updateEndpointUrl(context, tempEndpoint)
                        viewModel.updateModelName(context, tempModelName)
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
}
