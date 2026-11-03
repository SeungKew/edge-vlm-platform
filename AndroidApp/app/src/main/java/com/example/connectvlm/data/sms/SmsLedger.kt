package com.example.connectvlm.data.sms

import android.content.Context
import android.util.Log
import org.json.JSONArray
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

class SmsLedger(private val context: Context) {

    companion object {
        private const val TAG = "SmsLedger"
        private const val FILE_NAME = "sms_ledger.json"
        private const val RETENTION_MS = 30L * 24 * 60 * 60 * 1000 // 30 days
    }

    private val file: File
        get() = File(context.filesDir, FILE_NAME)

    private val entries = LinkedHashMap<String, SmsLedgerEntry>()

    init {
        loadFromFile()
    }

    sealed class RegisterResult {
        object Accepted : RegisterResult()
        data class Duplicate(val entry: SmsLedgerEntry) : RegisterResult()
        data class Conflict(val reason: String) : RegisterResult()
    }

    @Synchronized
    fun registerCommand(command: SmsCommand): RegisterResult {
        val existing = entries[command.requestId]
        if (existing != null) {
            val cmd = existing.command
            val isMatch = cmd.commandMessageId == command.commandMessageId &&
                    cmd.to == command.to &&
                    cmd.text == command.text &&
                    cmd.expiresAt == command.expiresAt

            return if (isMatch) {
                RegisterResult.Duplicate(existing)
            } else {
                RegisterResult.Conflict("동일한 request_id(${command.requestId})에 다른 명령 내용이 수신되었습니다.")
            }
        }

        val entry = SmsLedgerEntry(command = command, state = SmsExecutionState.ACCEPTED)
        entries[command.requestId] = entry
        saveToFile()
        return RegisterResult.Accepted
    }

    @Synchronized
    fun markExecuting(requestId: String): Boolean {
        val entry = entries[requestId] ?: return false
        entry.state = SmsExecutionState.EXECUTING
        saveToFile()
        return true
    }

    @Synchronized
    fun recordResult(requestId: String, result: SmsResultRecord): SmsLedgerEntry? {
        val entry = entries[requestId] ?: return null
        entry.state = result.status
        entry.result = result
        saveToFile()
        return entry
    }

    @Synchronized
    fun markServerAckReceived(ackMessageId: String, requestId: String?): Boolean {
        var found = false
        for ((reqId, entry) in entries) {
            if (requestId != null && reqId != requestId) continue
            val res = entry.result
            if (res != null && res.resultMessageId == ackMessageId) {
                res.serverAckReceived = true
                found = true
                break
            }
        }
        if (found) {
            saveToFile()
        }
        return found
    }

    @Synchronized
    fun getPendingResultsToRetransmit(): List<SmsResultRecord> {
        val now = System.currentTimeMillis()
        val pending = mutableListOf<SmsResultRecord>()
        for ((_, entry) in entries) {
            val res = entry.result ?: continue
            if (!res.serverAckReceived) {
                // Backoff: 5s, 10s, 20s, max 30s
                val backoffSec = when (res.sendAttemptCount) {
                    0 -> 0L
                    1 -> 5L
                    2 -> 10L
                    3 -> 20L
                    else -> 30L
                }
                if (now - res.lastSendAttemptMs >= backoffSec * 1000L) {
                    pending.add(res)
                }
            }
        }
        return pending
    }

    @Synchronized
    fun recordSendAttempt(resultMessageId: String) {
        for ((_, entry) in entries) {
            val res = entry.result
            if (res != null && res.resultMessageId == resultMessageId) {
                res.sendAttemptCount++
                res.lastSendAttemptMs = System.currentTimeMillis()
                saveToFile()
                break
            }
        }
    }

    @Synchronized
    fun getEntry(requestId: String): SmsLedgerEntry? {
        return entries[requestId]
    }

    @Synchronized
    fun recoverOnStartup(): List<SmsResultRecord> {
        var modified = false
        val recoveredResults = mutableListOf<SmsResultRecord>()
        val nowIsoStr = nowIso()

        for ((_, entry) in entries) {
            when (entry.state) {
                SmsExecutionState.EXECUTING -> {
                    // Executing during crash -> Must NOT re-send. Transition to UNKNOWN.
                    val result = SmsResultRecord(
                        commandMessageId = entry.command.commandMessageId,
                        requestId = entry.command.requestId,
                        status = SmsExecutionState.UNKNOWN,
                        processedAt = nowIsoStr,
                        errorCode = "SMS_STATUS_UNKNOWN",
                        errorMessage = "앱 비정상 종료로 인한 발송 결과 미확인"
                    )
                    entry.state = SmsExecutionState.UNKNOWN
                    entry.result = result
                    recoveredResults.add(result)
                    modified = true
                    Log.w(TAG, "복구: 실행 중단된 SMS 명령(req_id=${entry.command.requestId})을 UNKNOWN으로 확정")
                }
                SmsExecutionState.ACCEPTED -> {
                    // Accepted before crash -> Expired / Failed. Do NOT execute.
                    val result = SmsResultRecord(
                        commandMessageId = entry.command.commandMessageId,
                        requestId = entry.command.requestId,
                        status = SmsExecutionState.EXPIRED,
                        processedAt = nowIsoStr,
                        errorCode = "SMS_EXPIRED",
                        errorMessage = "앱 재시작으로 인한 미실행 명령 만료"
                    )
                    entry.state = SmsExecutionState.EXPIRED
                    entry.result = result
                    recoveredResults.add(result)
                    modified = true
                    Log.w(TAG, "복구: 수락 후 미실행된 SMS 명령(req_id=${entry.command.requestId})을 EXPIRED로 처리")
                }
                else -> {
                    // SENT, FAILED, EXPIRED, UNKNOWN are final states.
                }
            }
        }

        pruneOldEntries()

        if (modified) {
            saveToFile()
        }
        return recoveredResults
    }

    private fun pruneOldEntries() {
        val now = System.currentTimeMillis()
        val iterator = entries.entries.iterator()
        while (iterator.hasNext()) {
            val item = iterator.next().value
            // Only prune if older than 30 days AND server ACK has been received
            if (now - item.updatedAtMs > RETENTION_MS) {
                if (item.result?.serverAckReceived == true) {
                    iterator.remove()
                }
            }
        }
    }

    private fun loadFromFile() {
        try {
            if (!file.exists()) return
            val content = file.readText()
            if (content.isBlank()) return
            val jsonArray = JSONArray(content)
            entries.clear()
            for (i in 0 until jsonArray.length()) {
                val obj = jsonArray.getJSONObject(i)
                val entry = SmsLedgerEntry.fromJson(obj)
                entries[entry.command.requestId] = entry
            }
            Log.d(TAG, "SMS 원장 로드 완료: ${entries.size}건")
        } catch (e: Exception) {
            Log.e(TAG, "SMS 원장 로드 실패: ${e.message}", e)
        }
    }

    private fun saveToFile() {
        try {
            val jsonArray = JSONArray()
            for ((_, entry) in entries) {
                jsonArray.put(entry.toJson())
            }
            file.writeText(jsonArray.toString(2))
        } catch (e: Exception) {
            Log.e(TAG, "SMS 원장 저장 실패: ${e.message}", e)
        }
    }

    private fun nowIso(): String {
        val df = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US)
        df.timeZone = TimeZone.getTimeZone("UTC")
        return df.format(Date())
    }
}
