package com.example.connectvlm.data.sms

import org.junit.Assert.*
import org.junit.Test
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.util.UUID

class SmsProtocolTest {

    private fun getIsoTime(offsetSeconds: Long = 0): String {
        val df = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US)
        df.timeZone = TimeZone.getTimeZone("UTC")
        return df.format(Date(System.currentTimeMillis() + offsetSeconds * 1000))
    }

    @Test
    fun testPhoneNumberMasking() {
        assertEquals("+8210****3999", SmsDispatcher.maskPhoneNumber("+821023773999"))
        assertEquals("+1415****1234", SmsDispatcher.maskPhoneNumber("+14155551234"))
        assertEquals("***", SmsDispatcher.maskPhoneNumber("123"))
    }

    @Test
    fun testMessageMasking() {
        assertEquals("짧은메시지", SmsDispatcher.maskMessage("짧은메시지"))
        val longMsg = "[현장눈] 1번 현장: 연기로 의심되는 현상이 관찰되었습니다."
        val masked = SmsDispatcher.maskMessage(longMsg)
        assertTrue(masked.startsWith("[현장눈] 1번 현"))
        assertTrue(masked.contains("..."))
    }

    @Test
    fun testCommandValidation_valid() {
        val now = getIsoTime(0)
        val future = getIsoTime(60)

        val cmd = SmsCommand(
            requestId = UUID.randomUUID().toString(),
            commandMessageId = UUID.randomUUID().toString(),
            deviceId = "phone001",
            to = "+821023773999",
            text = "[현장눈] 1번 현장 확인 필요",
            expiresAt = future,
            timestamp = now
        )

        val result = SmsDispatcher.validateCommand(cmd)
        assertTrue("Expected valid result but got $result", result is SmsDispatcher.ValidationResult.Valid)
    }

    @Test
    fun testCommandValidation_invalidPhoneNumber() {
        val now = getIsoTime(0)
        val future = getIsoTime(60)

        // Hyphens are not allowed in E.164
        val cmdWithHyphen = SmsCommand(
            requestId = UUID.randomUUID().toString(),
            commandMessageId = UUID.randomUUID().toString(),
            deviceId = "phone001",
            to = "010-2377-3999",
            text = "테스트 메시지",
            expiresAt = future,
            timestamp = now
        )
        val res1 = SmsDispatcher.validateCommand(cmdWithHyphen)
        assertTrue(res1 is SmsDispatcher.ValidationResult.Invalid)

        // Starting with +0 is not valid E.164
        val cmdZero = cmdWithHyphen.copy(to = "+01023773999")
        val res2 = SmsDispatcher.validateCommand(cmdZero)
        assertTrue(res2 is SmsDispatcher.ValidationResult.Invalid)
    }

    @Test
    fun testCommandValidation_invalidText() {
        val now = getIsoTime(0)
        val future = getIsoTime(60)

        // Empty / blank text
        val cmdBlank = SmsCommand(
            requestId = UUID.randomUUID().toString(),
            commandMessageId = UUID.randomUUID().toString(),
            deviceId = "phone001",
            to = "+821023773999",
            text = "   ",
            expiresAt = future,
            timestamp = now
        )
        val res1 = SmsDispatcher.validateCommand(cmdBlank)
        assertTrue(res1 is SmsDispatcher.ValidationResult.Invalid)

        // Text exceeding 500 characters
        val longText = "A".repeat(501)
        val cmdTooLong = cmdBlank.copy(text = longText)
        val res2 = SmsDispatcher.validateCommand(cmdTooLong)
        assertTrue(res2 is SmsDispatcher.ValidationResult.Invalid)
    }

    @Test
    fun testCommandValidation_expired() {
        val pastTimestamp = getIsoTime(-100)
        val pastExpiresAt = getIsoTime(-10)

        val cmdExpired = SmsCommand(
            requestId = UUID.randomUUID().toString(),
            commandMessageId = UUID.randomUUID().toString(),
            deviceId = "phone001",
            to = "+821023773999",
            text = "테스트",
            expiresAt = pastExpiresAt,
            timestamp = pastTimestamp
        )

        val result = SmsDispatcher.validateCommand(cmdExpired)
        assertTrue(result is SmsDispatcher.ValidationResult.Expired)
    }

    @Test
    fun testCommandValidation_expiresAtBeforeTimestamp() {
        val now = getIsoTime(0)
        val past = getIsoTime(-10)

        val cmdInvalid = SmsCommand(
            requestId = UUID.randomUUID().toString(),
            commandMessageId = UUID.randomUUID().toString(),
            deviceId = "phone001",
            to = "+821023773999",
            text = "테스트",
            expiresAt = past,
            timestamp = now
        )

        val result = SmsDispatcher.validateCommand(cmdInvalid)
        assertTrue(result is SmsDispatcher.ValidationResult.Invalid)
    }

    @Test
    fun testCommandValidation_diffGreaterThan120s() {
        val now = getIsoTime(0)
        val tooFarFuture = getIsoTime(150)

        val cmdInvalid = SmsCommand(
            requestId = UUID.randomUUID().toString(),
            commandMessageId = UUID.randomUUID().toString(),
            deviceId = "phone001",
            to = "+821023773999",
            text = "테스트",
            expiresAt = tooFarFuture,
            timestamp = now
        )

        val result = SmsDispatcher.validateCommand(cmdInvalid)
        assertTrue(result is SmsDispatcher.ValidationResult.Invalid)
    }

    @Test
    fun testSmsResultPayloadJson() {
        val resSuccess = SmsResultRecord(
            commandMessageId = "cmd-123",
            requestId = "req-456",
            status = SmsExecutionState.SENT,
            processedAt = "2026-10-31T01:00:04Z"
        )
        val successPayload = resSuccess.toPayloadJson()
        assertEquals("cmd-123", successPayload.getString("command_message_id"))
        assertEquals("sent", successPayload.getString("status"))
        assertEquals("2026-10-31T01:00:04Z", successPayload.getString("processed_at"))
        assertFalse(successPayload.has("error_code"))

        val resFailed = SmsResultRecord(
            commandMessageId = "cmd-123",
            requestId = "req-456",
            status = SmsExecutionState.FAILED,
            processedAt = "2026-10-31T01:00:02Z",
            errorCode = "SMS_PERMISSION_DENIED",
            errorMessage = "SMS 발송 권한이 없습니다."
        )
        val failedPayload = resFailed.toPayloadJson()
        assertEquals("cmd-123", failedPayload.getString("command_message_id"))
        assertEquals("failed", failedPayload.getString("status"))
        assertEquals("SMS_PERMISSION_DENIED", failedPayload.getString("error_code"))
        assertEquals("SMS 발송 권한이 없습니다.", failedPayload.getString("error_message"))
    }

    @Test
    fun testSmsCommandJsonRoundtrip() {
        val cmd = SmsCommand(
            requestId = "req-1",
            commandMessageId = "cmd-1",
            deviceId = "phone001",
            to = "+821012345678",
            text = "테스트",
            expiresAt = "2026-10-31T01:01:00Z",
            timestamp = "2026-10-31T01:00:00Z"
        )
        val json = cmd.toJson()
        val restored = SmsCommand.fromJson(json)
        assertEquals(cmd.requestId, restored.requestId)
        assertEquals(cmd.commandMessageId, restored.commandMessageId)
        assertEquals(cmd.deviceId, restored.deviceId)
        assertEquals(cmd.to, restored.to)
        assertEquals(cmd.text, restored.text)
        assertEquals(cmd.expiresAt, restored.expiresAt)
        assertEquals(cmd.timestamp, restored.timestamp)
    }
}
