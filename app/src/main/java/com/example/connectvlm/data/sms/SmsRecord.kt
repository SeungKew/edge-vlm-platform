package com.example.connectvlm.data.sms

import org.json.JSONObject
import java.util.UUID

enum class SmsExecutionState {
    ACCEPTED,
    EXECUTING,
    SENT,
    FAILED,
    EXPIRED,
    UNKNOWN;

    fun toResultStatus(): String {
        return when (this) {
            SENT -> "sent"
            FAILED -> "failed"
            EXPIRED -> "expired"
            UNKNOWN -> "unknown"
            ACCEPTED, EXECUTING -> "unknown"
        }
    }
}

data class SmsCommand(
    val requestId: String,
    val commandMessageId: String,
    val deviceId: String,
    val to: String,
    val text: String,
    val expiresAt: String,
    val timestamp: String,
    val receivedAtMs: Long = System.currentTimeMillis()
) {
    fun toJson(): JSONObject = JSONObject().apply {
        put("request_id", requestId)
        put("command_message_id", commandMessageId)
        put("device_id", deviceId)
        put("to", to)
        put("text", text)
        put("expires_at", expiresAt)
        put("timestamp", timestamp)
        put("received_at_ms", receivedAtMs)
    }

    companion object {
        fun fromJson(json: JSONObject): SmsCommand = SmsCommand(
            requestId = json.getString("request_id"),
            commandMessageId = json.getString("command_message_id"),
            deviceId = json.optString("device_id"),
            to = json.getString("to"),
            text = json.getString("text"),
            expiresAt = json.getString("expires_at"),
            timestamp = json.getString("timestamp"),
            receivedAtMs = json.optLong("received_at_ms", System.currentTimeMillis())
        )
    }
}

data class SmsResultRecord(
    val resultMessageId: String = UUID.randomUUID().toString(),
    val commandMessageId: String,
    val requestId: String,
    val status: SmsExecutionState,
    val processedAt: String,
    val errorCode: String? = null,
    val errorMessage: String? = null,
    var serverAckReceived: Boolean = false,
    var lastSendAttemptMs: Long = 0L,
    var sendAttemptCount: Int = 0
) {
    fun toJson(): JSONObject = JSONObject().apply {
        put("result_message_id", resultMessageId)
        put("command_message_id", commandMessageId)
        put("request_id", requestId)
        put("status", status.name)
        put("processed_at", processedAt)
        if (errorCode != null) put("error_code", errorCode)
        if (errorMessage != null) put("error_message", errorMessage)
        put("server_ack_received", serverAckReceived)
        put("last_send_attempt_ms", lastSendAttemptMs)
        put("send_attempt_count", sendAttemptCount)
    }

    fun toPayloadJson(): JSONObject = JSONObject().apply {
        put("command_message_id", commandMessageId)
        put("status", status.toResultStatus())
        put("processed_at", processedAt)
        if (status != SmsExecutionState.SENT) {
            put("error_code", errorCode ?: "SMS_STATUS_UNKNOWN")
            put("error_message", errorMessage?.take(200) ?: "알 수 없는 오류")
        }
    }

    companion object {
        fun fromJson(json: JSONObject): SmsResultRecord = SmsResultRecord(
            resultMessageId = json.optString("result_message_id", UUID.randomUUID().toString()),
            commandMessageId = json.getString("command_message_id"),
            requestId = json.getString("request_id"),
            status = try {
                SmsExecutionState.valueOf(json.getString("status"))
            } catch (_: Exception) {
                SmsExecutionState.UNKNOWN
            },
            processedAt = json.getString("processed_at"),
            errorCode = if (json.has("error_code")) json.getString("error_code") else null,
            errorMessage = if (json.has("error_message")) json.getString("error_message") else null,
            serverAckReceived = json.optBoolean("server_ack_received", false),
            lastSendAttemptMs = json.optLong("last_send_attempt_ms", 0L),
            sendAttemptCount = json.optInt("send_attempt_count", 0)
        )
    }
}

data class SmsLedgerEntry(
    val command: SmsCommand,
    var state: SmsExecutionState = SmsExecutionState.ACCEPTED,
    var result: SmsResultRecord? = null,
    val updatedAtMs: Long = System.currentTimeMillis()
) {
    fun toJson(): JSONObject = JSONObject().apply {
        put("command", command.toJson())
        put("state", state.name)
        if (result != null) put("result", result!!.toJson())
        put("updated_at_ms", updatedAtMs)
    }

    companion object {
        fun fromJson(json: JSONObject): SmsLedgerEntry = SmsLedgerEntry(
            command = SmsCommand.fromJson(json.getJSONObject("command")),
            state = try {
                SmsExecutionState.valueOf(json.getString("state"))
            } catch (_: Exception) {
                SmsExecutionState.UNKNOWN
            },
            result = if (json.has("result") && !json.isNull("result")) {
                SmsResultRecord.fromJson(json.getJSONObject("result"))
            } else {
                null
            },
            updatedAtMs = json.optLong("updated_at_ms", System.currentTimeMillis())
        )
    }
}
