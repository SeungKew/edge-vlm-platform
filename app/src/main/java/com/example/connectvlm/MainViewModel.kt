package com.example.connectvlm

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.ImageDecoder
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.MediaStore
import android.provider.Settings
import android.util.Base64
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.ContextCompat
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.example.connectvlm.data.CameraHelper
import com.example.connectvlm.data.ConnectionState
import com.example.connectvlm.data.EdgeWebSocketClient
import com.example.connectvlm.data.LlmApiClient
import com.example.connectvlm.data.PendingQueue
import com.example.connectvlm.data.SmsHelper
import com.example.connectvlm.data.photo.PhotoCaptureCommand
import com.example.connectvlm.data.photo.PhotoUploader
import com.example.connectvlm.data.sanitizeEventCode
import com.example.connectvlm.data.sms.SmsDispatcher
import com.example.connectvlm.data.sms.SmsLedger
import com.example.connectvlm.service.VlmForegroundService
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.util.UUID

data class EventRule(
    val id: String = UUID.randomUUID().toString(),
    val eventCode: String,
    val description: String = "",
    val severity: String,
    val conditionPrompt: String,
    val isEnabled: Boolean = true
)

class MainViewModel : ViewModel() {

    var queryText by mutableStateOf("현장의 상황을 설명해줘.")
        private set

    var selectedImageUri by mutableStateOf<Uri?>(null)
        private set

    var selectedImageBitmap by mutableStateOf<Bitmap?>(null)
        private set

    var answerText by mutableStateOf("")
        private set

    var isLoading by mutableStateOf(false)
        private set

    var isCapturingCamera by mutableStateOf(false)
        private set

    var isVlmProcessing by mutableStateOf(false)
        private set

    var vlmStatusMessage by mutableStateOf("")
        private set

    var endpointUrl by mutableStateOf("http://localhost:8000/v1")
        private set

    var modelName by mutableStateOf("Qwen2-VL-2B")
        private set

    // IoT Edge WebSocket Settings
    var deviceId by mutableStateOf("phone001")
        private set

    var serverWssUrl by mutableStateOf("wss://www.skjlab.xyz")
        private set

    var deviceToken by mutableStateOf("QiBEES_IkNJWq9_cOmowJLB8fzTrPaU6R5t4Av6Y7bw")
        private set

    var connectionState by mutableStateOf(ConnectionState.DISCONNECTED)
        private set

    var wsLogs by mutableStateOf<List<String>>(emptyList())
        private set

    // Auto Periodic Report States
    var isAutoReportEnabled by mutableStateOf(false)
        private set

    var autoReportIntervalMinutes by mutableStateOf(5) // 1, 5, 10, 30
        private set

    var reportPromptText by mutableStateOf("Describe")
        private set

    var lastReportStatus by mutableStateOf("아직 전송 안 됨")
        private set

    // Auto Event Detection States
    var isAutoEventEnabled by mutableStateOf(false)
        private set

    var autoEventIntervalMinutes by mutableStateOf(1) // 1, 5, 10, 30
        private set

    var lastEventStatus by mutableStateOf("아직 감지 안 됨")
        private set

    // SMS Notification States
    var isSmsEnabled by mutableStateOf(false)
        private set

    var smsPhoneNumber by mutableStateOf("")
        private set

    // Photo Sharing States (EDGE-VLM-PHOTO-001)
    var isPhotoSharingEnabled by mutableStateOf(false)
        private set

    // Multi-rule Event States
    var eventRules by mutableStateOf<List<EventRule>>(
        listOf(
            EventRule("1", "smoke_suspected", "연기 및 화재 징후 감지", "critical", "If you find smoke or fire, say [yes] or [no].", true),
            EventRule("2", "no_helmet", "안전모 미착용 감지", "warning", "If someone is not wearing a helmet, say [yes] or [no].", true)
        )
    )
        private set

    // Protocol Manual Test States
    var reportText by mutableStateOf("작업자 2명이 관찰되며 특이사항은 없습니다.")
        private set

    var eventText by mutableStateOf("우측 설비 부근에서 연기로 의심되는 현상이 관찰됩니다.")
        private set

    var eventCode by mutableStateOf("smoke_suspected")
        private set

    var eventSeverity by mutableStateOf("warning")
        private set

    private var webSocketClient: EdgeWebSocketClient? = null
    private var smsLedger: SmsLedger? = null
    private var smsDispatcher: SmsDispatcher? = null
    private var isInitialized = false
    private var autoReportJob: Job? = null
    private var autoEventJob: Job? = null

    fun addWsLog(message: String) {
        val timeStr = SimpleDateFormat("HH:mm:ss", Locale.getDefault()).format(Date())
        val formattedLog = "[$timeStr] $message"
        wsLogs = (wsLogs + formattedLog).takeLast(150)
    }

    fun clearWsLogs() {
        wsLogs = emptyList()
    }

    fun getSeverityKorean(severity: String): String {
        return when (severity.lowercase()) {
            "critical" -> "심각"
            "warning" -> "경고"
            "info" -> "정보"
            else -> "알림"
        }
    }

    fun loadSettings(context: Context) {
        if (isInitialized) return
        isInitialized = true

        val prefs: SharedPreferences = context.getSharedPreferences("connect_vlm_prefs", Context.MODE_PRIVATE)
        deviceId = prefs.getString("device_id", "phone001") ?: "phone001"
        serverWssUrl = prefs.getString("server_wss_url", "wss://www.skjlab.xyz") ?: "wss://www.skjlab.xyz"
        deviceToken = prefs.getString("device_token", "QiBEES_IkNJWq9_cOmowJLB8fzTrPaU6R5t4Av6Y7bw") ?: "QiBEES_IkNJWq9_cOmowJLB8fzTrPaU6R5t4Av6Y7bw"
        endpointUrl = prefs.getString("endpoint_url", "http://localhost:8000/v1") ?: "http://localhost:8000/v1"
        modelName = prefs.getString("model_name", "Qwen2-VL-2B") ?: "Qwen2-VL-2B"

        isAutoReportEnabled = prefs.getBoolean("is_auto_report_enabled", false)
        autoReportIntervalMinutes = prefs.getInt("auto_report_interval", 5)
        reportPromptText = prefs.getString("report_prompt_text", "Describe") ?: "Describe"

        isAutoEventEnabled = prefs.getBoolean("is_auto_event_enabled", false)
        autoEventIntervalMinutes = prefs.getInt("auto_event_interval", 1)

        isSmsEnabled = prefs.getBoolean("is_sms_enabled", false)
        smsPhoneNumber = prefs.getString("sms_phone_number", "") ?: ""

        isPhotoSharingEnabled = prefs.getBoolean("is_photo_sharing_enabled", false)

        val rulesJson = prefs.getString("event_rules_json", null)
        if (!rulesJson.isNullOrEmpty()) {
            try {
                val jsonArray = JSONArray(rulesJson)
                val loadedList = mutableListOf<EventRule>()
                for (i in 0 until jsonArray.length()) {
                    val item = jsonArray.getJSONObject(i)
                    loadedList.add(
                        EventRule(
                            id = item.optString("id", UUID.randomUUID().toString()),
                            eventCode = sanitizeEventCode(item.optString("eventCode", "custom_event")),
                            description = item.optString("description", ""),
                            severity = item.optString("severity", "warning"),
                            conditionPrompt = item.optString("conditionPrompt", ""),
                            isEnabled = item.optBoolean("isEnabled", true)
                        )
                    )
                }
                eventRules = loadedList
            } catch (e: Exception) {
                e.printStackTrace()
            }
        }

        initWebSocket(context)

        if (isAutoReportEnabled) {
            startAutoReportTimer(context)
        }
        if (isAutoEventEnabled) {
            startAutoEventTimer(context)
        }
    }

    private fun saveSettings(context: Context) {
        val prefs: SharedPreferences = context.getSharedPreferences("connect_vlm_prefs", Context.MODE_PRIVATE)

        val jsonArray = JSONArray()
        for (rule in eventRules) {
            jsonArray.put(JSONObject().apply {
                put("id", rule.id)
                put("eventCode", rule.eventCode)
                put("description", rule.description)
                put("severity", rule.severity)
                put("conditionPrompt", rule.conditionPrompt)
                put("isEnabled", rule.isEnabled)
            })
        }

        prefs.edit().apply {
            putString("device_id", deviceId)
            putString("server_wss_url", serverWssUrl)
            putString("device_token", deviceToken)
            putString("endpoint_url", endpointUrl)
            putString("model_name", modelName)
            putBoolean("is_auto_report_enabled", isAutoReportEnabled)
            putInt("auto_report_interval", autoReportIntervalMinutes)
            putString("report_prompt_text", reportPromptText)
            putBoolean("is_auto_event_enabled", isAutoEventEnabled)
            putInt("auto_event_interval", autoEventIntervalMinutes)
            putBoolean("is_sms_enabled", isSmsEnabled)
            putString("sms_phone_number", smsPhoneNumber)
            putBoolean("is_photo_sharing_enabled", isPhotoSharingEnabled)
            putString("event_rules_json", jsonArray.toString())
            apply()
        }
    }

    fun initWebSocket(context: Context) {
        if (webSocketClient != null) return

        val appContext = context.applicationContext
        val pendingQueue = PendingQueue(appContext)
        val ledger = SmsLedger(appContext)
        smsLedger = ledger
        val dispatcher = SmsDispatcher(appContext, ledger)
        smsDispatcher = dispatcher

        // Recover interrupted SMS commands from previous crash/restart
        val recovered = ledger.recoverOnStartup()
        if (recovered.isNotEmpty()) {
            addWsLog("복구: 재시작 전 미완료 SMS 명령 ${recovered.size}건 상태 정리 완료")
        }

        webSocketClient = EdgeWebSocketClient(
            context = appContext,
            pendingQueue = pendingQueue,
            smsLedger = ledger,
            smsDispatcher = dispatcher,
            onStateChanged = { state ->
                connectionState = state
                updateServiceState(context)
            },
            onLogMessage = { logMsg ->
                addWsLog(logMsg)
            },
            onQueryReceived = { requestId, _, prompt, expiresAt ->
                handleServerQuery(context, requestId, prompt, expiresAt)
            },
            onSmsProcessed = { cmd, result ->
                val maskedPhone = SmsDispatcher.maskPhoneNumber(cmd.to)
                if (result.status == com.example.connectvlm.data.sms.SmsExecutionState.SENT) {
                    addWsLog("SMS 발송 성공: to=$maskedPhone")
                } else {
                    val detail = listOfNotNull(result.errorCode, result.errorMessage).joinToString(": ")
                    addWsLog("SMS 발송 실패: to=$maskedPhone, 결과=${result.status.name} ($detail)")
                }
            },
            onPhotoCaptureReceived = { command ->
                handlePhotoCapture(context, command)
            }
        ).apply {
            this.deviceId = this@MainViewModel.deviceId
            this.serverWssUrl = this@MainViewModel.serverWssUrl
            this.deviceToken = this@MainViewModel.deviceToken
            this.vlmModelName = this@MainViewModel.modelName
        }
    }

    var isIgnoringBatteryOptimizations by mutableStateOf(false)
        private set

    fun checkBatteryOptimization(context: Context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            val pm = context.getSystemService(Context.POWER_SERVICE) as PowerManager
            isIgnoringBatteryOptimizations = pm.isIgnoringBatteryOptimizations(context.packageName)
        } else {
            isIgnoringBatteryOptimizations = true
        }
    }

    fun requestIgnoreBatteryOptimization(context: Context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            try {
                val intent = Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS).apply {
                    data = Uri.parse("package:${context.packageName}")
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                context.startActivity(intent)
            } catch (_: Exception) {
                val intent = Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                context.startActivity(intent)
            }
        }
    }

    fun updateServiceState(context: Context) {
        val shouldRunService = isAutoReportEnabled || isAutoEventEnabled || connectionState == ConnectionState.CONNECTED || connectionState == ConnectionState.CONNECTING
        if (shouldRunService) {
            VlmForegroundService.startService(context)
        } else {
            VlmForegroundService.stopService(context)
        }
    }

    fun toggleAutoReport(context: Context, enabled: Boolean) {
        isAutoReportEnabled = enabled
        saveSettings(context)
        if (enabled) {
            startAutoReportTimer(context)
        } else {
            stopAutoReportTimer()
        }
        updateServiceState(context)
    }

    fun updateAutoReportInterval(context: Context, minutes: Int) {
        autoReportIntervalMinutes = minutes
        saveSettings(context)
        if (isAutoReportEnabled) {
            startAutoReportTimer(context)
        }
    }

    fun updateReportPromptText(context: Context, prompt: String) {
        reportPromptText = prompt
        saveSettings(context)
    }

    fun toggleAutoEvent(context: Context, enabled: Boolean) {
        isAutoEventEnabled = enabled
        saveSettings(context)
        if (enabled) {
            startAutoEventTimer(context)
        } else {
            stopAutoEventTimer()
        }
        updateServiceState(context)
    }

    fun updateAutoEventInterval(context: Context, minutes: Int) {
        autoEventIntervalMinutes = minutes
        saveSettings(context)
        if (isAutoEventEnabled) {
            startAutoEventTimer(context)
        }
    }

    fun toggleSms(context: Context, enabled: Boolean) {
        isSmsEnabled = enabled
        saveSettings(context)
    }

    fun togglePhotoSharing(context: Context, enabled: Boolean) {
        isPhotoSharingEnabled = enabled
        saveSettings(context)
        if (!enabled) {
            cancelActivePhotoCapture()
        }
    }

    fun updateSmsPhoneNumber(context: Context, number: String) {
        smsPhoneNumber = number
        saveSettings(context)
    }

    fun addEventRule(context: Context, code: String, description: String, severity: String, prompt: String) {
        val newRule = EventRule(
            eventCode = sanitizeEventCode(code),
            description = description,
            severity = severity,
            conditionPrompt = prompt
        )
        eventRules = eventRules + newRule
        saveSettings(context)
    }

    fun updateEventRule(
        context: Context,
        ruleId: String,
        code: String,
        description: String,
        severity: String,
        prompt: String
    ) {
        eventRules = eventRules.map { rule ->
            if (rule.id == ruleId) {
                rule.copy(
                    eventCode = sanitizeEventCode(code),
                    description = description,
                    severity = severity,
                    conditionPrompt = prompt
                )
            } else {
                rule
            }
        }
        saveSettings(context)
    }

    fun toggleEventRule(context: Context, ruleId: String) {
        eventRules = eventRules.map { rule ->
            if (rule.id == ruleId) rule.copy(isEnabled = !rule.isEnabled) else rule
        }
        saveSettings(context)
    }

    fun deleteEventRule(context: Context, ruleId: String) {
        eventRules = eventRules.filter { it.id != ruleId }
        saveSettings(context)
    }

    private fun startAutoReportTimer(context: Context) {
        stopAutoReportTimer()
        autoReportJob = viewModelScope.launch {
            while (isAutoReportEnabled) {
                runAutoReportScan(context)
                delay(autoReportIntervalMinutes * 60 * 1000L)
            }
        }
    }

    private fun stopAutoReportTimer() {
        autoReportJob?.cancel()
        autoReportJob = null
    }

    private fun runAutoReportScan(context: Context) {
        if (reportPromptText.isBlank()) {
            lastReportStatus = "보고 프롬프트가 비어있어 스캔 건너뜀"
            return
        }

        if (isLoading || isVlmProcessing) return

        val permissionCheck = ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA)
        if (permissionCheck != PackageManager.PERMISSION_GRANTED) {
            lastReportStatus = "카메라 권한 없음으로 스캔 실패"
            return
        }

        isVlmProcessing = true
        vlmStatusMessage = "주기 보고서 분석 중"
        lastReportStatus = "⏳ VLM 촬영 및 분석 중..."

        val startTime = System.currentTimeMillis()
        val captureTimestamp = webSocketClient?.nowIso() ?: startTime.toString()

        CameraHelper.captureSilentRearPhoto(
            context = context,
            onPhotoCaptured = { bitmap ->
                selectedImageUri = null
                selectedImageBitmap = bitmap

                viewModelScope.launch {
                    val base64Image = bitmapToBase64(bitmap)
                    val result = LlmApiClient.sendChatCompletion(
                        endpointUrl = endpointUrl,
                        modelName = modelName,
                        prompt = reportPromptText,
                        imageBase64 = base64Image
                    )

                    val durationMs = System.currentTimeMillis() - startTime

                    result.fold(
                        onSuccess = { responseText ->
                            answerText = responseText
                            val timeStr = SimpleDateFormat("HH:mm:ss", Locale.getDefault()).format(Date())
                            lastReportStatus = "✓ $timeStr 전송 완료"

                            webSocketClient?.sendReport(
                                text = responseText,
                                captureTimestamp = captureTimestamp,
                                inferenceMs = durationMs
                            )
                        },
                        onFailure = { error ->
                            lastReportStatus = "오류: ${error.localizedMessage}"
                        }
                    )
                    isVlmProcessing = false
                }
            },
            onError = { err ->
                lastReportStatus = "카메라 촬영 실패: ${err.localizedMessage}"
                isVlmProcessing = false
            }
        )
    }

    private fun startAutoEventTimer(context: Context) {
        stopAutoEventTimer()
        autoEventJob = viewModelScope.launch {
            while (isAutoEventEnabled) {
                runAutoEventScan(context)
                delay(autoEventIntervalMinutes * 60 * 1000L)
            }
        }
    }

    private fun stopAutoEventTimer() {
        autoEventJob?.cancel()
        autoEventJob = null
    }

    private fun runAutoEventScan(context: Context) {
        val activeRules = eventRules.filter { it.isEnabled && it.conditionPrompt.isNotBlank() }
        if (activeRules.isEmpty()) {
            lastEventStatus = "활성화된 감지 규칙이 없음"
            return
        }

        if (isLoading || isVlmProcessing) return

        val permissionCheck = ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA)
        if (permissionCheck != PackageManager.PERMISSION_GRANTED) {
            lastEventStatus = "카메라 권한 없음으로 스캔 실패"
            return
        }

        isVlmProcessing = true
        vlmStatusMessage = "이상 감지 분석 중"
        lastEventStatus = "⏳ VLM 이벤트 분석 중..."

        val startTime = System.currentTimeMillis()
        val captureTimestamp = webSocketClient?.nowIso() ?: startTime.toString()

        CameraHelper.captureSilentRearPhoto(
            context = context,
            onPhotoCaptured = { bitmap ->
                selectedImageUri = null
                selectedImageBitmap = bitmap

                viewModelScope.launch {
                    val base64Image = bitmapToBase64(bitmap)
                    var triggeredCount = 0

                    for (rule in activeRules) {
                        val result = LlmApiClient.sendChatCompletion(
                            endpointUrl = endpointUrl,
                            modelName = modelName,
                            prompt = rule.conditionPrompt,
                            imageBase64 = base64Image
                        )

                        result.fold(
                            onSuccess = { responseText ->
                                if (responseText.contains("[yes]", ignoreCase = true)) {
                                    triggeredCount++
                                    val descText = if (rule.description.isNotBlank()) " (${rule.description})" else ""
                                    val eventTextToSend = rule.description.ifBlank { responseText }

                                    // 1. Send WebSocket Event with Event Code Description in payload.text
                                    webSocketClient?.sendEvent(
                                        eventCode = rule.eventCode,
                                        severity = rule.severity,
                                        text = eventTextToSend,
                                        captureTimestamp = captureTimestamp
                                    )
                                    addWsLog("🚨 Event 발생 [${rule.eventCode}$descText]: $eventTextToSend")

                                    // 2. Send SMS Notification (Works even if server is disconnected)
                                    if (isSmsEnabled && smsPhoneNumber.isNotBlank()) {
                                        val permissionCheckSms = ContextCompat.checkSelfPermission(context, Manifest.permission.SEND_SMS)
                                        if (permissionCheckSms == PackageManager.PERMISSION_GRANTED) {
                                            val sevKor = getSeverityKorean(rule.severity)
                                            val eventDesc = rule.description.ifBlank { rule.eventCode }
                                            val smsMessageText = "[$sevKor] $eventDesc"

                                            val smsSuccess = SmsHelper.sendSms(context, smsPhoneNumber, smsMessageText)
                                            val maskedPhone = SmsDispatcher.maskPhoneNumber(smsPhoneNumber)
                                            val maskedText = SmsDispatcher.maskMessage(smsMessageText)
                                            if (smsSuccess) {
                                                addWsLog("📱 [SMS 발송 성공] $maskedPhone -> $maskedText")
                                            } else {
                                                addWsLog("📱 [SMS 발송 실패] $maskedPhone")
                                            }
                                        } else {
                                            addWsLog("📱 [SMS 발송 불가] SEND_SMS 권한 없음")
                                        }
                                    }
                                } else {
                                    addWsLog("Event 스캔 [${rule.eventCode}]: no (미발생)")
                                }
                            },
                            onFailure = { error ->
                                addWsLog("Event 스캔 [${rule.eventCode}] 오류: ${error.localizedMessage}")
                            }
                        )
                    }

                    val timeStr = SimpleDateFormat("HH:mm:ss", Locale.getDefault()).format(Date())
                    lastEventStatus = "✓ $timeStr 스캔 완료 (발생: ${triggeredCount}건)"
                    isVlmProcessing = false
                }
            },
            onError = { err ->
                lastEventStatus = "카메라 촬영 실패: ${err.localizedMessage}"
                isVlmProcessing = false
            }
        )
    }

    fun updateDeviceId(context: Context, newId: String) {
        deviceId = newId
        webSocketClient?.deviceId = newId
        saveSettings(context)
    }

    fun updateServerWssUrl(context: Context, newUrl: String) {
        serverWssUrl = newUrl
        webSocketClient?.serverWssUrl = newUrl
        saveSettings(context)
    }

    fun updateDeviceToken(context: Context, newToken: String) {
        deviceToken = newToken
        webSocketClient?.deviceToken = newToken
        saveSettings(context)
    }

    fun updateEndpointUrl(context: Context, newUrl: String) {
        endpointUrl = newUrl
        saveSettings(context)
    }

    fun updateModelName(context: Context, newModel: String) {
        modelName = newModel
        webSocketClient?.vlmModelName = newModel
        saveSettings(context)
    }

    fun updateQueryText(newText: String) {
        queryText = newText
    }

    fun updateReportText(newText: String) {
        reportText = newText
    }

    fun updateEventText(newText: String) {
        eventText = newText
    }

    fun updateEventCode(newCode: String) {
        eventCode = newCode
    }

    fun updateEventSeverity(newSeverity: String) {
        eventSeverity = newSeverity
    }

    fun sendManualReport() {
        if (reportText.isBlank()) return
        val timestamp = webSocketClient?.nowIso() ?: System.currentTimeMillis().toString()
        webSocketClient?.sendReport(
            text = reportText,
            captureTimestamp = timestamp,
            inferenceMs = 1250L
        )
    }

    fun sendManualEvent() {
        if (eventText.isBlank()) return
        val timestamp = webSocketClient?.nowIso() ?: System.currentTimeMillis().toString()
        webSocketClient?.sendEvent(
            eventCode = eventCode,
            severity = eventSeverity,
            text = eventText,
            captureTimestamp = timestamp
        )
    }

    fun toggleServerConnection(context: Context) {
        initWebSocket(context)
        if (connectionState == ConnectionState.DISCONNECTED) {
            webSocketClient?.connect()
        } else {
            webSocketClient?.disconnect()
        }
        updateServiceState(context)
    }

    private fun handleServerQuery(
        context: Context,
        requestId: String,
        prompt: String,
        expiresAt: String?
    ) {
        // Check expiry
        if (!expiresAt.isNullOrEmpty()) {
            try {
                val cleanExp = expiresAt.replace("Z", "").take(19)
                val df = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US).apply {
                    timeZone = TimeZone.getTimeZone("UTC")
                }
                val expDate = df.parse(cleanExp)
                if (expDate != null && Date().after(expDate)) {
                    webSocketClient?.sendQueryResultError(requestId, "QUERY_EXPIRED", "질의 유효기간이 경과했습니다.")
                    return
                }
            } catch (e: Exception) {
                e.printStackTrace()
            }
        }

        if (isLoading || isVlmProcessing) {
            webSocketClient?.sendQueryResultError(requestId, "DEVICE_BUSY", "추론 작업이 진행 중입니다.")
            return
        }

        isLoading = true
        isVlmProcessing = true
        vlmStatusMessage = "서버 질의 추론 중"
        queryText = prompt
        answerText = "서버 질의 수신 - 카메라 프레임 취득 및 VLM 분석 중..."

        val startTime = System.currentTimeMillis()
        val captureTimestamp = webSocketClient?.nowIso() ?: startTime.toString()

        val permissionCheck = ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA)
        if (permissionCheck == PackageManager.PERMISSION_GRANTED) {
            CameraHelper.captureSilentRearPhoto(
                context = context,
                onPhotoCaptured = { bitmap ->
                    selectedImageUri = null
                    selectedImageBitmap = bitmap
                    executeLlmInferenceForQuery(requestId, prompt, bitmap, startTime, captureTimestamp)
                },
                onError = { error ->
                    val fallbackBitmap = selectedImageBitmap
                    if (fallbackBitmap != null) {
                        executeLlmInferenceForQuery(requestId, prompt, fallbackBitmap, startTime, captureTimestamp)
                    } else {
                        isLoading = false
                        isVlmProcessing = false
                        answerText = "오류 발생: CAMERA_UNAVAILABLE - ${error.localizedMessage}"
                        webSocketClient?.sendQueryResultError(requestId, "CAMERA_UNAVAILABLE", "카메라 프레임을 취득할 수 없습니다.")
                    }
                }
            )
        } else {
            val fallbackBitmap = selectedImageBitmap
            if (fallbackBitmap != null) {
                executeLlmInferenceForQuery(requestId, prompt, fallbackBitmap, startTime, captureTimestamp)
            } else {
                isLoading = false
                isVlmProcessing = false
                answerText = "오류 발생: CAMERA_UNAVAILABLE - 카메라 권한 없음"
                webSocketClient?.sendQueryResultError(requestId, "CAMERA_UNAVAILABLE", "카메라 권한이 없습니다.")
            }
        }
    }

    private fun executeLlmInferenceForQuery(
        requestId: String,
        prompt: String,
        bitmap: Bitmap?,
        startTime: Long,
        captureTimestamp: String
    ) {
        viewModelScope.launch {
            val base64Image = bitmap?.let { bitmapToBase64(it) }

            val result = LlmApiClient.sendChatCompletion(
                endpointUrl = endpointUrl,
                modelName = modelName,
                prompt = prompt,
                imageBase64 = base64Image
            )

            val durationMs = System.currentTimeMillis() - startTime

            result.fold(
                onSuccess = { responseContent ->
                    answerText = responseContent
                    webSocketClient?.sendQueryResultSuccess(
                        requestId = requestId,
                        answer = responseContent,
                        captureTimestamp = captureTimestamp,
                        inferenceMs = durationMs
                    )
                },
                onFailure = { error ->
                    answerText = "오류가 발생했습니다: ${error.localizedMessage ?: error.message}"
                    webSocketClient?.sendQueryResultError(
                        requestId = requestId,
                        errorCode = "VLM_FAILURE",
                        errorMessage = error.localizedMessage ?: "모델 추론에 실패했습니다."
                    )
                }
            )

            isLoading = false
            isVlmProcessing = false
        }
    }

    fun onImageSelected(context: Context, uri: Uri?) {
        selectedImageUri = uri
        selectedImageBitmap = if (uri != null) {
            loadBitmapFromUri(context, uri)
        } else {
            null
        }
    }

    fun removeImage() {
        selectedImageUri = null
        selectedImageBitmap = null
    }

    @SuppressLint("MissingPermission")
    fun captureRearCameraImage(context: Context, onError: (String) -> Unit = {}) {
        val permissionCheck = ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA)
        if (permissionCheck != PackageManager.PERMISSION_GRANTED) {
            onError("카메라 권한이 필요합니다.")
            return
        }

        if (isCapturingCamera) return
        isCapturingCamera = true

        CameraHelper.captureSilentRearPhoto(
            context = context,
            onPhotoCaptured = { bitmap ->
                selectedImageUri = null
                selectedImageBitmap = bitmap
                isCapturingCamera = false
            },
            onError = { exception ->
                isCapturingCamera = false
                onError(exception.localizedMessage ?: "카메라 촬영 중 오류가 발생했습니다.")
            }
        )
    }

    fun sendQuery() {
        if (isLoading || isVlmProcessing) return

        isLoading = true
        isVlmProcessing = true
        vlmStatusMessage = "수동 질의 분석 중"
        answerText = "답변 생성중..."

        val prompt = queryText
        val bitmap = selectedImageBitmap
        val endpoint = endpointUrl
        val model = modelName
        val startTime = System.currentTimeMillis()
        val captureTimestamp = webSocketClient?.nowIso() ?: System.currentTimeMillis().toString()

        viewModelScope.launch {
            val base64Image = bitmap?.let { bitmapToBase64(it) }

            val result = LlmApiClient.sendChatCompletion(
                endpointUrl = endpoint,
                modelName = model,
                prompt = prompt,
                imageBase64 = base64Image
            )

            val durationMs = System.currentTimeMillis() - startTime

            result.fold(
                onSuccess = { responseContent ->
                    answerText = responseContent
                    webSocketClient?.sendReport(
                        text = responseContent,
                        captureTimestamp = captureTimestamp,
                        inferenceMs = durationMs
                    )
                },
                onFailure = { error ->
                    answerText = "오류가 발생했습니다: ${error.localizedMessage ?: error.message}"
                }
            )

            isLoading = false
            isVlmProcessing = false
        }
    }

    fun resetQuery() {
        queryText = ""
        selectedImageUri = null
        selectedImageBitmap = null
        answerText = ""
        isLoading = false
        isVlmProcessing = false
    }

    private fun loadBitmapFromUri(context: Context, uri: Uri): Bitmap? {
        return try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                val source = ImageDecoder.createSource(context.contentResolver, uri)
                ImageDecoder.decodeBitmap(source) { decoder, _, _ ->
                    decoder.isMutableRequired = true
                }
            } else {
                @Suppress("DEPRECATION")
                MediaStore.Images.Media.getBitmap(context.contentResolver, uri)
            }
        } catch (e: Exception) {
            e.printStackTrace()
            null
        }
    }

    fun getVlmInputBitmap(bitmap: Bitmap): Bitmap {
        val maxDimension = 1024
        if (bitmap.width <= maxDimension && bitmap.height <= maxDimension) {
            return bitmap
        }
        val aspect = bitmap.width.toFloat() / bitmap.height.toFloat()
        val (newWidth, newHeight) = if (aspect > 1) {
            maxDimension to (maxDimension / aspect).toInt()
        } else {
            (maxDimension * aspect).toInt() to maxDimension
        }
        return Bitmap.createScaledBitmap(bitmap, newWidth, newHeight, true)
    }

    private fun bitmapToBase64(bitmap: Bitmap): String {
        val outputStream = ByteArrayOutputStream()
        val scaledBitmap = getVlmInputBitmap(bitmap)
        scaledBitmap.compress(Bitmap.CompressFormat.JPEG, 85, outputStream)
        return Base64.encodeToString(outputStream.toByteArray(), Base64.NO_WRAP)
    }

    // --- Photo Sharing Handling (EDGE-VLM-PHOTO-001) ---
    private var activePhotoJob: Job? = null
    private var activePhotoRequestId: String? = null
    private val processedPhotoRequestIds = LinkedHashSet<String>()

    fun cancelActivePhotoCapture() {
        val currentReqId = activePhotoRequestId
        activePhotoJob?.cancel()
        activePhotoJob = null
        activePhotoRequestId = null

        if (currentReqId != null) {
            addWsLog("현장 사진 공유 취소됨 (req_id=${currentReqId.take(8)}...)")
            webSocketClient?.sendPhotoResultError(
                requestId = currentReqId,
                errorCode = "PHOTO_SHARING_DISABLED",
                errorMessage = "현장 사진 공유가 비활성화되어 취소되었습니다."
            )
        }
    }

    private fun handlePhotoCapture(context: Context, command: PhotoCaptureCommand) {
        val requestId = command.requestId
        val messageId = command.commandMessageId

        // 1. Check duplicate request
        if (processedPhotoRequestIds.contains(requestId)) {
            addWsLog("경고: 이미 처리된 photo_capture 요청 무시 (req_id=${requestId.take(8)}...)")
            webSocketClient?.sendAck(queryMessageId = messageId, requestId = requestId, status = "duplicate")
            return
        }

        // 2. Check local sharing permission
        if (!isPhotoSharingEnabled) {
            addWsLog("경고: 현장 사진 공유 비활성화 상태 -> 거절 (PHOTO_SHARING_DISABLED)")
            processedPhotoRequestIds.add(requestId)
            webSocketClient?.sendPhotoResultError(
                requestId = requestId,
                errorCode = "PHOTO_SHARING_DISABLED",
                errorMessage = "현장 사진 공유가 허용되지 않았습니다."
            )
            return
        }

        // 3. Check expiration
        if (PhotoUploader.isExpired(command.expiresAt, command.receivedAtMs, command.timeoutSec)) {
            addWsLog("경고: photo_capture 만료됨 -> PHOTO_EXPIRED 거절")
            processedPhotoRequestIds.add(requestId)
            webSocketClient?.sendPhotoResultError(
                requestId = requestId,
                errorCode = "PHOTO_EXPIRED",
                errorMessage = "사진 요청이 만료되었습니다."
            )
            return
        }

        // 4. Check device busy (camera or VLM busy)
        if (CameraHelper.isBusy() || isLoading || isVlmProcessing || activePhotoJob?.isActive == true) {
            addWsLog("경고: 카메라/장치 사용 중 -> DEVICE_BUSY 거절")
            webSocketClient?.sendPhotoResultError(
                requestId = requestId,
                errorCode = "DEVICE_BUSY",
                errorMessage = "카메라 또는 장치가 다른 작업으로 사용 중입니다."
            )
            return
        }

        // 5. Send accepted ACK (< 5s)
        webSocketClient?.sendAck(queryMessageId = messageId, requestId = requestId, status = "accepted")
        processedPhotoRequestIds.add(requestId)
        if (processedPhotoRequestIds.size > 100) {
            val oldest = processedPhotoRequestIds.iterator().next()
            processedPhotoRequestIds.remove(oldest)
        }

        // 6. Check camera permission
        val permissionCheck = ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA)
        if (permissionCheck != PackageManager.PERMISSION_GRANTED) {
            addWsLog("경고: 카메라 권한 없음 -> CAMERA_UNAVAILABLE")
            webSocketClient?.sendPhotoResultError(
                requestId = requestId,
                errorCode = "CAMERA_UNAVAILABLE",
                errorMessage = "카메라 권한이 없습니다."
            )
            return
        }

        activePhotoRequestId = requestId
        activePhotoJob = viewModelScope.launch {
            addWsLog("▼ [현장사진] 촬영 시작 (req_id=${requestId.take(8)}...)")

            CameraHelper.captureSilentRearPhoto(
                context = context,
                onPhotoCaptured = { bitmap ->
                    viewModelScope.launch {
                        processAndUploadPhoto(command, bitmap)
                    }
                },
                onError = { ex ->
                    addWsLog("오류: 카메라 촬영 실패 - ${ex.message}")
                    webSocketClient?.sendPhotoResultError(
                        requestId = requestId,
                        errorCode = "CAMERA_UNAVAILABLE",
                        errorMessage = "카메라 프레임을 취득할 수 없습니다: ${ex.localizedMessage}"
                    )
                    activePhotoJob = null
                    activePhotoRequestId = null
                }
            )
        }
    }

    private suspend fun processAndUploadPhoto(command: PhotoCaptureCommand, bitmap: Bitmap) {
        val requestId = command.requestId
        val captureTimestamp = PhotoUploader.nowIso()

        try {
            // Re-check sharing enabled before upload
            if (!isPhotoSharingEnabled) {
                bitmap.recycle()
                cancelActivePhotoCapture()
                return
            }

            // Check expiration before processing
            if (PhotoUploader.isExpired(command.expiresAt, command.receivedAtMs, command.timeoutSec)) {
                bitmap.recycle()
                addWsLog("경고: 촬영 후 업로드 전 만료됨 (req_id=${requestId.take(8)}...)")
                webSocketClient?.sendPhotoResultError(
                    requestId = requestId,
                    errorCode = "PHOTO_EXPIRED",
                    errorMessage = "사진 요청이 만료되었습니다."
                )
                activePhotoJob = null
                activePhotoRequestId = null
                return
            }

            // Process image: resize to maxLongEdge (1280), compress to JPEG <= 2MiB
            val jpegBytes = PhotoUploader.processBitmapToJpeg(
                bitmap = bitmap,
                maxLongEdge = command.maxLongEdge,
                maxBytes = command.maxBytes
            )
            bitmap.recycle()

            if (jpegBytes == null) {
                addWsLog("오류: 사진 압축 실패 (크기 제한 2MiB 초과)")
                webSocketClient?.sendPhotoResultError(
                    requestId = requestId,
                    errorCode = "PHOTO_TOO_LARGE",
                    errorMessage = "사진 크기를 제한 내로 압축할 수 없습니다."
                )
                activePhotoJob = null
                activePhotoRequestId = null
                return
            }

            val sha256Hex = PhotoUploader.computeSha256(jpegBytes)
            val uploadUrl = PhotoUploader.buildUploadUrl(serverWssUrl, command.uploadPath)
            addWsLog("▲ [현장사진] 업로드 시작 (${jpegBytes.size} bytes, sha=${sha256Hex.take(8)}...)")

            val uploadResult = PhotoUploader.uploadJpegWithRetry(
                uploadUrl = uploadUrl,
                deviceToken = deviceToken,
                jpegBytes = jpegBytes,
                captureTimestamp = captureTimestamp,
                sha256Hex = sha256Hex,
                isCancelled = { !isPhotoSharingEnabled || activePhotoRequestId != requestId }
            )

            when (uploadResult) {
                is PhotoUploader.UploadHttpResult.Success -> {
                    addWsLog("▲ [현장사진] 업로드 성공 (HTTP ${uploadResult.statusCode}) -> photo_result(success) 전송")
                    webSocketClient?.sendPhotoResultSuccess(
                        requestId = requestId,
                        captureTimestamp = captureTimestamp,
                        byteLength = jpegBytes.size.toLong(),
                        sha256Hex = sha256Hex
                    )
                }
                is PhotoUploader.UploadHttpResult.Conflict -> {
                    addWsLog("경고: [현장사진] 업로드 충돌 (HTTP 409): ${uploadResult.message}")
                    webSocketClient?.sendPhotoResultError(
                        requestId = requestId,
                        errorCode = "PHOTO_UPLOAD_CONFLICT",
                        errorMessage = "동일 요청에 다른 사진이 이미 업로드되었거나 상태 충돌이 발생했습니다."
                    )
                }
                is PhotoUploader.UploadHttpResult.Expired -> {
                    addWsLog("경고: [현장사진] 업로드 만료 (HTTP 410): ${uploadResult.message}")
                    webSocketClient?.sendPhotoResultError(
                        requestId = requestId,
                        errorCode = "PHOTO_EXPIRED",
                        errorMessage = "사진 요청이 만료되었습니다."
                    )
                }
                is PhotoUploader.UploadHttpResult.Error -> {
                    addWsLog("오류: [현장사진] 업로드 실패 (HTTP ${uploadResult.statusCode}): ${uploadResult.message}")
                    webSocketClient?.sendPhotoResultError(
                        requestId = requestId,
                        errorCode = "PHOTO_UPLOAD_FAILED",
                        errorMessage = "사진 업로드에 실패했습니다 (HTTP ${uploadResult.statusCode})."
                    )
                }
                is PhotoUploader.UploadHttpResult.NetworkFailure -> {
                    addWsLog("오류: [현장사진] 업로드 네트워크 장애: ${uploadResult.exception.message}")
                    webSocketClient?.sendPhotoResultError(
                        requestId = requestId,
                        errorCode = "PHOTO_UPLOAD_FAILED",
                        errorMessage = "사진 업로드 중 네트워크 오류가 발생했습니다."
                    )
                }
            }
        } catch (e: Exception) {
            addWsLog("오류: 사진 처리 예외 - ${e.message}")
            webSocketClient?.sendPhotoResultError(
                requestId = requestId,
                errorCode = "PHOTO_UPLOAD_FAILED",
                errorMessage = "사진 처리 중 예외가 발생했습니다: ${e.localizedMessage}"
            )
        } finally {
            activePhotoJob = null
            activePhotoRequestId = null
        }
    }

    override fun onCleared() {
        super.onCleared()
        stopAutoReportTimer()
        stopAutoEventTimer()
        webSocketClient?.disconnect()
    }
}
