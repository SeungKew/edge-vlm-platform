package com.example.connectvlm.data.sms

import android.Manifest
import android.app.Activity
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.os.Build
import android.telephony.SmsManager
import android.telephony.TelephonyManager
import android.util.Log
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.withTimeout
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.util.concurrent.atomic.AtomicBoolean

class SmsDispatcher(
    private val context: Context,
    private val ledger: SmsLedger
) {
    companion object {
        private const val TAG = "SmsDispatcher"
        private val E164_REGEX = Regex("^\\+[1-9][0-9]{1,14}$")
        private const val MAX_COMMAND_AGE_SEC = 120L
        private const val SMS_EXECUTION_TIMEOUT_MS = 60_000L // 60s timeout for parts callbacks

        fun maskPhoneNumber(phone: String): String {
            val trimmed = phone.trim()
            if (trimmed.length < 7) return "***"
            val prefixLen = if (trimmed.startsWith("+")) 5 else 3
            val suffixLen = 4
            if (trimmed.length <= prefixLen + suffixLen) {
                return trimmed.take(2) + "****" + trimmed.takeLast(2)
            }
            val prefix = trimmed.substring(0, prefixLen)
            val suffix = trimmed.takeLast(suffixLen)
            return "$prefix****$suffix"
        }

        fun maskMessage(text: String): String {
            val trimmed = text.trim()
            return if (trimmed.length <= 10) {
                trimmed
            } else {
                trimmed.take(10) + "...(${trimmed.codePointCount(0, trimmed.length)}자)"
            }
        }

        fun validateCommand(command: SmsCommand): ValidationResult {
            // 1. E.164 regex
            if (!E164_REGEX.matches(command.to)) {
                return ValidationResult.Invalid("payload.to 형식이 E.164 규격과 일치하지 않습니다.")
            }

            // 2. Text: 1~500 Unicode code points, no whitespace-only
            if (command.text.isBlank()) {
                return ValidationResult.Invalid("payload.text 필드가 비어있거나 공백 문자만 포함되어 있습니다.")
            }
            val codePointCount = command.text.codePointCount(0, command.text.length)
            if (codePointCount !in 1..500) {
                return ValidationResult.Invalid("payload.text 길이는 1~500 코드포인트여야 합니다. (현재: $codePointCount)")
            }

            // 3. expires_at parsing & comparison
            val expiresAtMs = parseIsoToMs(command.expiresAt)
                ?: return ValidationResult.Invalid("payload.expires_at 날짜 형식이 올바르지 않습니다.")
            val cmdTimestampMs = parseIsoToMs(command.timestamp)
                ?: return ValidationResult.Invalid("timestamp 날짜 형식이 올바르지 않습니다.")

            if (expiresAtMs <= cmdTimestampMs) {
                return ValidationResult.Invalid("payload.expires_at은 timestamp보다 이후여야 합니다.")
            }

            val diffSec = (expiresAtMs - cmdTimestampMs) / 1000
            if (diffSec > MAX_COMMAND_AGE_SEC) {
                return ValidationResult.Invalid("expires_at과 timestamp의 차이는 최대 120초 이하여야 합니다.")
            }

            val now = System.currentTimeMillis()
            if (now >= expiresAtMs) {
                return ValidationResult.Expired("명령 수신 시점에 이미 expires_at이 경과했습니다.")
            }

            return ValidationResult.Valid
        }

        fun parseIsoToMs(isoStr: String): Long? {
            val patterns = arrayOf(
                "yyyy-MM-dd'T'HH:mm:ss.SSS'Z'",
                "yyyy-MM-dd'T'HH:mm:ss'Z'",
                "yyyy-MM-dd'T'HH:mm:ss.SSSXXX",
                "yyyy-MM-dd'T'HH:mm:ssXXX"
            )
            for (p in patterns) {
                try {
                    val df = SimpleDateFormat(p, Locale.US)
                    df.timeZone = TimeZone.getTimeZone("UTC")
                    val date = df.parse(isoStr)
                    if (date != null) return date.time
                } catch (_: Exception) {}
            }
            return null
        }

        fun nowIso(): String {
            val df = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US)
            df.timeZone = TimeZone.getTimeZone("UTC")
            return df.format(Date())
        }
    }

    sealed class ValidationResult {
        object Valid : ValidationResult()
        data class Invalid(val reason: String) : ValidationResult()
        data class Expired(val reason: String) : ValidationResult()
    }

    private val dispatchMutex = Mutex()
    private val scope = CoroutineScope(Dispatchers.IO)

    fun executeSmsCommand(
        command: SmsCommand,
        onResult: (SmsResultRecord) -> Unit
    ) {
        scope.launch {
            val result = executeInternal(command)
            ledger.recordResult(command.requestId, result)
            onResult(result)
        }
    }

    private suspend fun executeInternal(command: SmsCommand): SmsResultRecord {
        val nowIsoStr = nowIso()

        // 1. Check expiration again right before execution
        val expiresAtMs = parseIsoToMs(command.expiresAt) ?: 0L
        if (System.currentTimeMillis() >= expiresAtMs) {
            Log.w(TAG, "SMS 실행 직전 만료됨 (req_id=${command.requestId})")
            return SmsResultRecord(
                commandMessageId = command.commandMessageId,
                requestId = command.requestId,
                status = SmsExecutionState.EXPIRED,
                processedAt = nowIsoStr,
                errorCode = "SMS_EXPIRED",
                errorMessage = "발송 시작 기한 초과 (expires_at 경과)"
            )
        }

        // 2. Check permission
        val hasPermission = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.SEND_SMS
        ) == PackageManager.PERMISSION_GRANTED
        if (!hasPermission) {
            Log.w(TAG, "SMS 발송 권한 없음 (req_id=${command.requestId})")
            return SmsResultRecord(
                commandMessageId = command.commandMessageId,
                requestId = command.requestId,
                status = SmsExecutionState.FAILED,
                processedAt = nowIsoStr,
                errorCode = "SMS_PERMISSION_DENIED",
                errorMessage = "SMS 발송 권한이 없습니다."
            )
        }

        // 3. Check SIM / Telephony availability
        val telephonyManager = context.getSystemService(Context.TELEPHONY_SERVICE) as? TelephonyManager
        val simState = telephonyManager?.simState ?: TelephonyManager.SIM_STATE_UNKNOWN
        if (simState == TelephonyManager.SIM_STATE_ABSENT || simState == TelephonyManager.SIM_STATE_UNKNOWN) {
            Log.w(TAG, "SIM 카드 사용 불가 (simState=$simState, req_id=${command.requestId})")
            return SmsResultRecord(
                commandMessageId = command.commandMessageId,
                requestId = command.requestId,
                status = SmsExecutionState.FAILED,
                processedAt = nowIsoStr,
                errorCode = "SMS_SIM_UNAVAILABLE",
                errorMessage = "설정된 SIM을 사용할 수 없습니다."
            )
        }

        // 4. Try acquiring single concurrency mutex
        if (!dispatchMutex.tryLock()) {
            Log.w(TAG, "장치당 동시 SMS 1건 한도 초과 (SMS_BUSY, req_id=${command.requestId})")
            return SmsResultRecord(
                commandMessageId = command.commandMessageId,
                requestId = command.requestId,
                status = SmsExecutionState.FAILED,
                processedAt = nowIsoStr,
                errorCode = "SMS_BUSY",
                errorMessage = "장치당 동시 SMS 1건 한도를 초과했습니다."
            )
        }

        try {
            // Mark executing in ledger
            ledger.markExecuting(command.requestId)
            Log.d(TAG, "SMS 발송 시작: to=${maskPhoneNumber(command.to)}, text=${maskMessage(command.text)}")

            return sendMultipartSmsWithCallbacks(command)
        } finally {
            dispatchMutex.unlock()
        }
    }

    private suspend fun sendMultipartSmsWithCallbacks(command: SmsCommand): SmsResultRecord {
        val smsManager = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            context.getSystemService(SmsManager::class.java)
        } else {
            @Suppress("DEPRECATION")
            SmsManager.getDefault()
        }

        val parts = smsManager.divideMessage(command.text)
        val partCount = parts.size
        val actionPrefix = "com.example.connectvlm.SMS_PART_SENT_${command.requestId}"

        val partResults = IntArray(partCount) { -999 }
        val completion = CompletableDeferred<SmsResultRecord>()
        val unregistered = AtomicBoolean(false)

        val receiver = object : BroadcastReceiver() {
            override fun onReceive(recvContext: Context?, intent: Intent?) {
                if (intent == null) return
                val action = intent.action ?: return
                if (action.startsWith(actionPrefix)) {
                    val partIdx = intent.getIntExtra("part_index", -1)
                    val resultCode = resultCode
                    if (partIdx in 0 until partCount) {
                        partResults[partIdx] = resultCode
                        Log.d(TAG, "SMS 파트 전송 수신 [req=${command.requestId}, part=$partIdx/$partCount, result=$resultCode]")

                        val allReceived = partResults.all { it != -999 }
                        if (allReceived && !completion.isCompleted) {
                            val allOk = partResults.all { it == Activity.RESULT_OK }
                            val anyOk = partResults.any { it == Activity.RESULT_OK }
                            val processedAt = nowIso()

                            val res = if (allOk) {
                                SmsResultRecord(
                                    commandMessageId = command.commandMessageId,
                                    requestId = command.requestId,
                                    status = SmsExecutionState.SENT,
                                    processedAt = processedAt
                                )
                            } else if (!anyOk) {
                                SmsResultRecord(
                                    commandMessageId = command.commandMessageId,
                                    requestId = command.requestId,
                                    status = SmsExecutionState.FAILED,
                                    processedAt = processedAt,
                                    errorCode = "SMS_SEND_FAILED",
                                    errorMessage = "SMS 전송 실패 (resultCode=${partResults[0]})"
                                )
                            } else {
                                SmsResultRecord(
                                    commandMessageId = command.commandMessageId,
                                    requestId = command.requestId,
                                    status = SmsExecutionState.UNKNOWN,
                                    processedAt = processedAt,
                                    errorCode = "SMS_STATUS_UNKNOWN",
                                    errorMessage = "일부 파트만 전송 완료됨"
                                )
                            }
                            completion.complete(res)
                        }
                    }
                }
            }
        }

        val intentFilter = IntentFilter().apply {
            for (i in 0 until partCount) {
                addAction("${actionPrefix}_$i")
            }
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            context.registerReceiver(receiver, intentFilter, Context.RECEIVER_NOT_EXPORTED)
        } else {
            context.registerReceiver(receiver, intentFilter)
        }

        val sentIntents = ArrayList<PendingIntent>(partCount)
        for (i in 0 until partCount) {
            val intent = Intent("${actionPrefix}_$i").apply {
                setPackage(context.packageName)
                putExtra("part_index", i)
            }
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            val pendingIntent = PendingIntent.getBroadcast(context, i, intent, flags)
            sentIntents.add(pendingIntent)
        }

        try {
            smsManager.sendMultipartTextMessage(
                command.to,
                null,
                parts,
                sentIntents,
                null
            )
        } catch (e: Exception) {
            Log.e(TAG, "sendMultipartTextMessage 예외 발생: ${e.message}", e)
            if (unregistered.compareAndSet(false, true)) {
                try { context.unregisterReceiver(receiver) } catch (_: Exception) {}
            }
            return SmsResultRecord(
                commandMessageId = command.commandMessageId,
                requestId = command.requestId,
                status = SmsExecutionState.FAILED,
                processedAt = nowIso(),
                errorCode = "SMS_SEND_FAILED",
                errorMessage = "SMS 발송 중 예외 발생: ${e.message?.take(150)}"
            )
        }

        return try {
            withTimeout(SMS_EXECUTION_TIMEOUT_MS) {
                completion.await()
            }
        } catch (e: TimeoutCancellationException) {
            Log.w(TAG, "SMS 파트 콜백 대기 시간 초과(60s, req_id=${command.requestId})")
            val anyOk = partResults.any { it == Activity.RESULT_OK }
            SmsResultRecord(
                commandMessageId = command.commandMessageId,
                requestId = command.requestId,
                status = SmsExecutionState.UNKNOWN,
                processedAt = nowIso(),
                errorCode = "SMS_STATUS_UNKNOWN",
                errorMessage = if (anyOk) "일부 파트만 발송 확인 후 타임아웃" else "발송 콜백 대기 시간 초과"
            )
        } finally {
            if (unregistered.compareAndSet(false, true)) {
                try { context.unregisterReceiver(receiver) } catch (_: Exception) {}
            }
        }
    }
}
