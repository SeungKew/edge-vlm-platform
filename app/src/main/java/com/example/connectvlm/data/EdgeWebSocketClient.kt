package com.example.connectvlm.data

import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import android.os.Handler
import android.os.Looper
import android.util.Log
import com.example.connectvlm.data.photo.PhotoCaptureCommand
import com.example.connectvlm.data.sms.SmsCommand
import com.example.connectvlm.data.sms.SmsDispatcher
import com.example.connectvlm.data.sms.SmsExecutionState
import com.example.connectvlm.data.sms.SmsLedger
import com.example.connectvlm.data.sms.SmsResultRecord
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.util.UUID
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit
import kotlin.math.pow
import kotlin.random.Random

enum class ConnectionState {
    DISCONNECTED,
    CONNECTING,
    CONNECTED,
    READY
}

class EdgeWebSocketClient(
    private val context: Context,
    private val pendingQueue: PendingQueue,
    var smsLedger: SmsLedger? = null,
    var smsDispatcher: SmsDispatcher? = null,
    private val onStateChanged: (ConnectionState) -> Unit,
    private val onLogMessage: (String) -> Unit = {},
    private val onQueryReceived: (requestId: String, queryMessageId: String, prompt: String, expiresAt: String?) -> Unit,
    private val onSmsProcessed: ((SmsCommand, SmsResultRecord) -> Unit)? = null,
    private val onPhotoCaptureReceived: ((PhotoCaptureCommand) -> Unit)? = null
) {
    companion object {
        private const val TAG = "EdgeWebSocketClient"
        private const val PROTOCOL_VERSION = "1.0"
    }

    private val okHttpClient = OkHttpClient.Builder()
        .pingInterval(15, TimeUnit.SECONDS)
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .writeTimeout(15, TimeUnit.SECONDS)
        .build()

    private val scheduler = Executors.newSingleThreadScheduledExecutor()
    private val mainHandler = Handler(Looper.getMainLooper())

    private var webSocket: WebSocket? = null

    var deviceId: String = "phone001"
    var serverWssUrl: String = "wss://www.skjlab.xyz"
    var deviceToken: String = "QiBEES_IkNJWq9_cOmowJLB8fzTrPaU6R5t4Av6Y7bw"
    var vlmModelName: String = "Qwen2-VL-2B"

    var connectionState: ConnectionState = ConnectionState.DISCONNECTED
        private set(value) {
            field = value
            mainHandler.post { onStateChanged(value) }
        }

    var isSmsExtensionEnabled: Boolean = false
        private set

    var isPhotoExtensionEnabled: Boolean = false
        private set

    private var isUserDisconnected = false
    private var reconnectAttempt = 0
    private var heartbeatTask: ScheduledFuture<*>? = null
    private var smsRetransmitTask: ScheduledFuture<*>? = null

    private fun log(message: String) {
        Log.d(TAG, message)
        mainHandler.post { onLogMessage(message) }
    }

    @Synchronized
    fun connect() {
        isUserDisconnected = false
        reconnectAttempt = 0
        doConnect()
    }

    @Synchronized
    fun disconnect() {
        isUserDisconnected = true
        stopHeartbeat()
        stopSmsRetransmitScheduler()
        isSmsExtensionEnabled = false
        isPhotoExtensionEnabled = false
        log("사용자에 의한 연결 해제")
        webSocket?.close(1000, "User disconnected")
        webSocket = null
        connectionState = ConnectionState.DISCONNECTED
    }

    private fun doConnect() {
        if (isUserDisconnected) return

        connectionState = ConnectionState.CONNECTING

        val baseUrl = serverWssUrl.trim().trimEnd('/')
        val wsUrl = if (baseUrl.endsWith("/ws/v1/devices/$deviceId")) {
            baseUrl
        } else if (baseUrl.endsWith("/ws/v1/devices")) {
            "$baseUrl/$deviceId"
        } else if (baseUrl.contains("/ws/v1")) {
            "$baseUrl/$deviceId"
        } else {
            "$baseUrl/ws/v1/devices/$deviceId"
        }

        log("서버 연결 시도: $wsUrl")

        val request = Request.Builder()
            .url(wsUrl)
            .addHeader("Authorization", "Bearer $deviceToken")
            .build()

        webSocket = okHttpClient.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                log("소켓 연결 성공 -> hello 핸드셰이크 전송")
                connectionState = ConnectionState.CONNECTED
                reconnectAttempt = 0
                sendHello()
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                handleIncomingMessage(text)
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                log("소켓 종료 중: code=$code, reason=$reason")
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                log("소켓 종료됨: code=$code")
                handleDisconnect()
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                log("소켓 연결 실패/오류: ${t.message}")
                handleDisconnect()
            }
        })
    }

    private fun handleDisconnect() {
        stopHeartbeat()
        stopSmsRetransmitScheduler()
        isSmsExtensionEnabled = false
        isPhotoExtensionEnabled = false
        connectionState = ConnectionState.DISCONNECTED
        webSocket = null

        if (!isUserDisconnected) {
            scheduleReconnect()
        }
    }

    private fun scheduleReconnect() {
        val base = minOf(30.0, 2.0.pow(reconnectAttempt.toDouble()))
        val delaySec = base / 2.0 + Random.nextDouble(0.0, base / 2.0)
        reconnectAttempt++

        log("재연결 대기: ${"%.1f".format(delaySec)}초 후 재시도 (시도횟수: $reconnectAttempt)")
        scheduler.schedule({
            if (!isUserDisconnected && connectionState == ConnectionState.DISCONNECTED) {
                doConnect()
            }
        }, (delaySec * 1000).toLong(), TimeUnit.MILLISECONDS)
    }

    private fun sendHello() {
        val payload = JSONObject().apply {
            put("app_version", "1.1.0")
            put("capabilities", JSONArray(listOf("report", "event", "query", "sms_v1", "photo_v1")))
            put("vlm_model", vlmModelName)
        }
        val envelope = createEnvelope("hello", payload)
        sendRaw(envelope)
    }

    private fun startHeartbeat(intervalSec: Long) {
        stopHeartbeat()
        heartbeatTask = scheduler.scheduleWithFixedDelay({
            if (connectionState == ConnectionState.READY) {
                sendBatteryStatus()
            }
        }, intervalSec, intervalSec, TimeUnit.SECONDS)
    }

    private fun stopHeartbeat() {
        heartbeatTask?.cancel(true)
        heartbeatTask = null
    }

    private fun startSmsRetransmitScheduler() {
        stopSmsRetransmitScheduler()
        smsRetransmitTask = scheduler.scheduleWithFixedDelay({
            if (connectionState == ConnectionState.READY && isSmsExtensionEnabled) {
                flushPendingSmsResults()
            }
        }, 5, 5, TimeUnit.SECONDS)
    }

    private fun stopSmsRetransmitScheduler() {
        smsRetransmitTask?.cancel(true)
        smsRetransmitTask = null
    }

    private fun sendBatteryStatus() {
        val (batteryPct, isCharging) = getBatteryInfo()
        val payload = JSONObject().apply {
            put("battery_percent", batteryPct ?: JSONObject.NULL)
            put("charging", isCharging ?: JSONObject.NULL)
            put("camera_state", "ready")
            put("vlm_state", "idle")
        }
        val envelope = createEnvelope("status", payload)
        sendRaw(envelope)
    }

    private fun getBatteryInfo(): Pair<Int?, Boolean?> {
        return try {
            val intentFilter = IntentFilter(Intent.ACTION_BATTERY_CHANGED)
            val batteryStatus = context.registerReceiver(null, intentFilter)
            val level = batteryStatus?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
            val scale = batteryStatus?.getIntExtra(BatteryManager.EXTRA_SCALE, -1) ?: -1
            val batteryPct = if (level >= 0 && scale > 0) (level * 100 / scale.toFloat()).toInt() else null
            val status = batteryStatus?.getIntExtra(BatteryManager.EXTRA_STATUS, -1) ?: -1
            val isCharging = status == BatteryManager.BATTERY_STATUS_CHARGING || status == BatteryManager.BATTERY_STATUS_FULL
            batteryPct to isCharging
        } catch (_: Exception) {
            null to null
        }
    }

    private fun flushPendingQueue() {
        val pendingList = pendingQueue.getAll()
        if (pendingList.isNotEmpty()) {
            log("미확인 큐 메시지 ${pendingList.size}건 재전송 시작...")
        }
        for (msg in pendingList) {
            sendRaw(msg)
        }
    }

    private fun flushPendingSmsResults() {
        val pendingResults = smsLedger?.getPendingResultsToRetransmit() ?: return
        for (res in pendingResults) {
            log("미확인 SMS 결과 재전송 시도 (req_id=${res.requestId.take(8)}..., 시도=${res.sendAttemptCount + 1})")
            sendSmsResult(res)
        }
    }

    private fun handleIncomingMessage(text: String) {
        try {
            val msg = JSONObject(text)
            val type = msg.optString("type")
            val requestId = if (msg.has("request_id") && !msg.isNull("request_id")) msg.optString("request_id") else null
            val messageId = msg.optString("message_id")

            when (type) {
                "hello_ack" -> {
                    connectionState = ConnectionState.READY
                    val intervalSec = msg.optJSONObject("payload")?.optLong("heartbeat_interval_sec", 30L) ?: 30L

                    // Check enabled_extensions for sms_v1 and photo_v1
                    val extensions = msg.optJSONObject("payload")?.optJSONArray("enabled_extensions")
                    isSmsExtensionEnabled = false
                    isPhotoExtensionEnabled = false
                    if (extensions != null) {
                        for (i in 0 until extensions.length()) {
                            when (extensions.optString(i)) {
                                "sms_v1" -> isSmsExtensionEnabled = true
                                "photo_v1" -> isPhotoExtensionEnabled = true
                            }
                        }
                    }

                    val smsStatusText = if (isSmsExtensionEnabled) "SMS확장(sms_v1): 승인" else "SMS확장: 미승인"
                    val photoStatusText = if (isPhotoExtensionEnabled) "사진확장(photo_v1): 승인" else "사진확장: 미승인"
                    log("▼ [수신] hello_ack (상태: READY, 하트비트: ${intervalSec}s, $smsStatusText, $photoStatusText)")

                    sendBatteryStatus()
                    startHeartbeat(intervalSec)
                    flushPendingQueue()

                    if (isSmsExtensionEnabled) {
                        startSmsRetransmitScheduler()
                        flushPendingSmsResults()
                    }
                }

                "query" -> {
                    val payload = msg.optJSONObject("payload")
                    val prompt = payload?.optString("prompt") ?: ""
                    val expiresAt = payload?.optString("expires_at")
                    val reqId = requestId ?: ""

                    log("▼ [수신] query (req_id=${reqId.take(8)}..., prompt=\"$prompt\")")

                    // 1. Send immediate ACK (< 5s)
                    sendAck(queryMessageId = messageId, requestId = reqId)

                    // 2. Pass to handler
                    mainHandler.post {
                        onQueryReceived(reqId, messageId, prompt, expiresAt)
                    }
                }

                "sms_send" -> {
                    handleSmsSend(msg, messageId, requestId)
                }

                "photo_capture" -> {
                    handlePhotoCapture(msg, messageId, requestId)
                }

                "ack" -> {
                    val ackMsgId = msg.optJSONObject("payload")?.optString("ack_message_id")
                    val status = msg.optJSONObject("payload")?.optString("status")
                    log("▼ [수신] ack (ack_msg_id=${ackMsgId?.take(8)}..., status=$status)")
                    if (!ackMsgId.isNullOrEmpty()) {
                        pendingQueue.drop(ackMsgId)
                        val acked = smsLedger?.markServerAckReceived(ackMsgId, requestId) ?: false
                        if (acked) {
                            log("▼ [수신] sms_result 접수 확인 완료 (ack_msg_id=${ackMsgId.take(8)}...)")
                        }
                    }
                }

                "error" -> {
                    val errCode = msg.optJSONObject("payload")?.optString("error_code")
                    val errMsg = msg.optJSONObject("payload")?.optString("error_message")
                    log("▼ [수신] error (code=$errCode, msg=$errMsg)")
                }

                else -> {
                    log("▼ [수신] type=$type")
                }
            }
        } catch (e: Exception) {
            log("오류: 메시지 파싱 실패: ${e.message}")
        }
    }

    private fun handleSmsSend(msg: JSONObject, messageId: String, requestId: String?) {
        if (!isSmsExtensionEnabled) {
            log("경고: sms_v1 미승인 상태에서 sms_send 수신 -> INVALID_PAYLOAD 에러 반환")
            sendError(
                errorCode = "INVALID_PAYLOAD",
                errorMessage = "sms_v1 확장이 협상되지 않았습니다.",
                relatedMessageId = messageId,
                requestId = requestId
            )
            return
        }

        if (requestId.isNullOrEmpty()) {
            sendError(
                errorCode = "INVALID_PAYLOAD",
                errorMessage = "request_id 필드가 누락되었습니다.",
                relatedMessageId = messageId,
                requestId = null
            )
            return
        }

        val payload = msg.optJSONObject("payload")
        if (payload == null) {
            sendError(
                errorCode = "INVALID_PAYLOAD",
                errorMessage = "payload 필드가 누락되었습니다.",
                relatedMessageId = messageId,
                requestId = requestId
            )
            return
        }

        val to = payload.optString("to")
        val text = payload.optString("text")
        val expiresAt = payload.optString("expires_at")
        val timestamp = msg.optString("timestamp")

        val command = SmsCommand(
            requestId = requestId,
            commandMessageId = messageId,
            deviceId = deviceId,
            to = to,
            text = text,
            expiresAt = expiresAt,
            timestamp = timestamp
        )

        // Validate command
        val validation = SmsDispatcher.validateCommand(command)
        when (validation) {
            is SmsDispatcher.ValidationResult.Invalid -> {
                log("경고: sms_send 유효성 오류: ${validation.reason}")
                sendError(
                    errorCode = "INVALID_PAYLOAD",
                    errorMessage = validation.reason,
                    relatedMessageId = messageId,
                    requestId = requestId
                )
            }
            is SmsDispatcher.ValidationResult.Expired -> {
                log("경고: sms_send 만료: ${validation.reason}")
                val expiredResult = SmsResultRecord(
                    commandMessageId = messageId,
                    requestId = requestId,
                    status = SmsExecutionState.EXPIRED,
                    processedAt = SmsDispatcher.nowIso(),
                    errorCode = "SMS_EXPIRED",
                    errorMessage = validation.reason
                )
                smsLedger?.registerCommand(command)
                smsLedger?.recordResult(requestId, expiredResult)
                sendSmsResult(expiredResult)
            }
            is SmsDispatcher.ValidationResult.Valid -> {
                val registerResult = smsLedger?.registerCommand(command) ?: SmsLedger.RegisterResult.Accepted
                when (registerResult) {
                    is SmsLedger.RegisterResult.Accepted -> {
                        // 1. Send accepted ACK within 5s (must be sent AFTER persistent recording)
                        sendAck(queryMessageId = messageId, requestId = requestId, status = "accepted")
                        val maskedPhone = SmsDispatcher.maskPhoneNumber(to)
                        log("▼ [수신] sms_send 수락 ACK 전송 (to=$maskedPhone, req_id=${requestId.take(8)}...)")

                        // 2. Dispatch SMS
                        smsDispatcher?.executeSmsCommand(command) { result ->
                            sendSmsResult(result)
                            mainHandler.post {
                                onSmsProcessed?.invoke(command, result)
                            }
                        }
                    }
                    is SmsLedger.RegisterResult.Duplicate -> {
                        // Duplicate request -> duplicate ACK without re-sending SMS
                        sendAck(queryMessageId = messageId, requestId = requestId, status = "duplicate")
                        log("▼ [수신] sms_send 중복 요청 (duplicate ACK 전송, req_id=${requestId.take(8)}...)")

                        // If result already recorded, retransmit result
                        val existingResult = registerResult.entry.result
                        if (existingResult != null) {
                            sendSmsResult(existingResult)
                        }
                    }
                    is SmsLedger.RegisterResult.Conflict -> {
                        log("경고: sms_send request_id 충돌: ${registerResult.reason}")
                        sendError(
                            errorCode = "INVALID_PAYLOAD",
                            errorMessage = registerResult.reason,
                            relatedMessageId = messageId,
                            requestId = requestId
                        )
                    }
                }
            }
        }
    }

    fun sendAck(queryMessageId: String, requestId: String, status: String = "accepted") {
        val payload = JSONObject().apply {
            put("ack_message_id", queryMessageId)
            put("status", status)
        }
        val envelope = createEnvelope("ack", payload, requestId = requestId)
        sendRaw(envelope)
    }

    fun sendSmsResult(result: SmsResultRecord) {
        val envelope = createEnvelope(
            type = "sms_result",
            payload = result.toPayloadJson(),
            requestId = result.requestId,
            messageId = result.resultMessageId
        )
        sendRaw(envelope)
        smsLedger?.recordSendAttempt(result.resultMessageId)
    }

    fun sendError(
        errorCode: String,
        errorMessage: String,
        relatedMessageId: String? = null,
        requestId: String? = null
    ) {
        val payload = JSONObject().apply {
            put("error_code", errorCode)
            put("error_message", errorMessage.take(200))
            if (!relatedMessageId.isNullOrEmpty()) {
                put("related_message_id", relatedMessageId)
            }
        }
        val envelope = createEnvelope("error", payload, requestId = requestId)
        sendRaw(envelope)
    }

    private fun handlePhotoCapture(msg: JSONObject, messageId: String, requestId: String?) {
        if (!isPhotoExtensionEnabled) {
            log("경고: photo_v1 미승인 상태에서 photo_capture 수신 -> INVALID_PAYLOAD 에러 반환")
            sendError(
                errorCode = "INVALID_PAYLOAD",
                errorMessage = "photo_v1 확장이 협상되지 않았습니다.",
                relatedMessageId = messageId,
                requestId = requestId
            )
            return
        }

        if (requestId.isNullOrEmpty()) {
            sendError(
                errorCode = "INVALID_PAYLOAD",
                errorMessage = "request_id 필드가 누락되었습니다.",
                relatedMessageId = messageId,
                requestId = null
            )
            return
        }

        val command = PhotoCaptureCommand.fromMessage(msg, messageId, requestId)
        if (command == null) {
            sendError(
                errorCode = "INVALID_PAYLOAD",
                errorMessage = "photo_capture 필수 필드가 누락되었거나 유효하지 않습니다.",
                relatedMessageId = messageId,
                requestId = requestId
            )
            return
        }

        log("▼ [수신] photo_capture (req_id=${requestId.take(8)}..., path=${command.uploadPath})")
        mainHandler.post {
            onPhotoCaptureReceived?.invoke(command)
        }
    }

    fun sendPhotoResultSuccess(
        requestId: String,
        captureTimestamp: String,
        byteLength: Long,
        sha256Hex: String
    ) {
        val payload = JSONObject().apply {
            put("status", "success")
            put("capture_timestamp", captureTimestamp)
            put("byte_length", byteLength)
            put("sha256", sha256Hex)
        }
        val envelope = createEnvelope("photo_result", payload, requestId = requestId)
        sendRaw(envelope)
    }

    fun sendPhotoResultError(
        requestId: String,
        errorCode: String,
        errorMessage: String
    ) {
        val payload = JSONObject().apply {
            put("status", "error")
            put("error_code", errorCode)
            put("error_message", errorMessage.take(500))
        }
        val envelope = createEnvelope("photo_result", payload, requestId = requestId)
        sendRaw(envelope)
    }

    fun sendQueryResultSuccess(
        requestId: String,
        answer: String,
        captureTimestamp: String,
        inferenceMs: Long
    ) {
        val payload = JSONObject().apply {
            put("status", "success")
            put("answer", answer)
            put("capture_timestamp", captureTimestamp)
            put("inference_ms", inferenceMs)
        }
        val envelope = createEnvelope("query_result", payload, requestId = requestId)
        sendRaw(envelope)
    }

    fun sendQueryResultError(
        requestId: String,
        errorCode: String,
        errorMessage: String
    ) {
        val payload = JSONObject().apply {
            put("status", "error")
            put("error_code", errorCode)
            put("error_message", errorMessage)
        }
        val envelope = createEnvelope("query_result", payload, requestId = requestId)
        sendRaw(envelope)
    }

    fun sendReport(text: String, captureTimestamp: String, inferenceMs: Long) {
        val payload = JSONObject().apply {
            put("text", text)
            put("analysis_kind", "periodic")
            put("capture_timestamp", captureTimestamp)
            put("inference_ms", inferenceMs)
        }
        val envelope = createEnvelope("report", payload)
        pendingQueue.add(envelope)
        if (connectionState == ConnectionState.READY) {
            sendRaw(envelope)
        }
    }

    fun sendEvent(eventCode: String, severity: String, text: String, captureTimestamp: String) {
        val validCode = sanitizeEventCode(eventCode)
        val payload = JSONObject().apply {
            put("event_code", validCode)
            put("severity", severity)
            put("text", text)
            put("capture_timestamp", captureTimestamp)
        }
        val envelope = createEnvelope("event", payload)
        pendingQueue.add(envelope)
        if (connectionState == ConnectionState.READY) {
            sendRaw(envelope)
        }
    }

    private fun sendRaw(json: JSONObject) {
        val text = json.toString()
        val type = json.optString("type")
        val msgId = json.optString("message_id")
        val success = webSocket?.send(text) ?: false
        if (success) {
            log("▲ [송신] type=$type (msg_id=${msgId.take(8)}...)")
        } else {
            log("▲ [송신 실패] type=$type (소켓 연결 해제 또는 대기열 초과)")
        }
    }

    fun createEnvelope(
        type: String,
        payload: JSONObject,
        requestId: String? = null,
        messageId: String? = null
    ): JSONObject {
        return JSONObject().apply {
            put("protocol_version", PROTOCOL_VERSION)
            put("type", type)
            put("message_id", messageId ?: UUID.randomUUID().toString())
            put("device_id", deviceId)
            put("timestamp", nowIso())
            if (!requestId.isNullOrEmpty()) {
                put("request_id", requestId)
            } else {
                put("request_id", JSONObject.NULL)
            }
            put("payload", payload)
        }
    }

    fun nowIso(): String {
        val df = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US)
        df.timeZone = TimeZone.getTimeZone("UTC")
        return df.format(Date())
    }
}

fun sanitizeEventCode(code: String): String {
    val trimmed = code.trim().lowercase()
    val regex = Regex("^[a-z][a-z0-9_]{0,63}$")
    if (regex.matches(trimmed)) {
        return trimmed
    }
    val cleaned = trimmed.replace(Regex("[^a-z0-9_]"), "_")
    if (cleaned.isNotEmpty() && cleaned[0] in 'a'..'z') {
        return cleaned.take(64)
    }
    val fallback = if (cleaned.isNotEmpty()) {
        "e_$cleaned"
    } else {
        "custom_event"
    }
    return if (fallback.matches(regex)) fallback.take(64) else "custom_event"
}
