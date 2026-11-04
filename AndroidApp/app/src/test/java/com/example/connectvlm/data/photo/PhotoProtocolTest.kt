package com.example.connectvlm.data.photo

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.util.UUID

class PhotoProtocolTest {

    private fun getIsoTime(offsetSeconds: Long = 0): String {
        val df = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US).apply {
            timeZone = TimeZone.getTimeZone("UTC")
        }
        return df.format(Date(System.currentTimeMillis() + offsetSeconds * 1000))
    }

    @Test
    fun testPhotoCaptureCommand_parseValid() {
        val messageId = UUID.randomUUID().toString()
        val requestId = UUID.randomUUID().toString()
        val expiresAt = getIsoTime(60)

        val json = JSONObject().apply {
            put("protocol_version", "1.0")
            put("type", "photo_capture")
            put("message_id", messageId)
            put("device_id", "phone001")
            put("timestamp", getIsoTime(0))
            put("request_id", requestId)
            put("payload", JSONObject().apply {
                put("capture_mode", "fresh_frame")
                put("timeout_sec", 60)
                put("expires_at", expiresAt)
                put("content_type", "image/jpeg")
                put("max_bytes", 2097152L)
                put("max_long_edge", 1280)
                put("upload_path", "/api/v1/devices/phone001/photos/$requestId/content")
            })
        }

        val cmd = PhotoCaptureCommand.fromMessage(json, messageId, requestId)
        assertNotNull(cmd)
        assertEquals(requestId, cmd?.requestId)
        assertEquals("phone001", cmd?.deviceId)
        assertEquals(60, cmd?.timeoutSec)
        assertEquals(1280, cmd?.maxLongEdge)
        assertEquals(2097152L, cmd?.maxBytes)
        assertEquals("/api/v1/devices/phone001/photos/$requestId/content", cmd?.uploadPath)
    }

    @Test
    fun testPhotoCaptureCommand_missingUploadPath() {
        val messageId = UUID.randomUUID().toString()
        val requestId = UUID.randomUUID().toString()

        val json = JSONObject().apply {
            put("protocol_version", "1.0")
            put("type", "photo_capture")
            put("message_id", messageId)
            put("device_id", "phone001")
            put("timestamp", getIsoTime(0))
            put("request_id", requestId)
            put("payload", JSONObject().apply {
                put("capture_mode", "fresh_frame")
            })
        }

        val cmd = PhotoCaptureCommand.fromMessage(json, messageId, requestId)
        assertNull(cmd)
    }

    @Test
    fun testIsExpired_checksCorrectly() {
        val past = getIsoTime(-10)
        val future = getIsoTime(60)

        // Expired by ISO timestamp
        assertTrue(PhotoUploader.isExpired(past, System.currentTimeMillis(), 60))

        // Not expired
        assertFalse(PhotoUploader.isExpired(future, System.currentTimeMillis(), 60))

        // Expired by elapsed local time (e.g. received 65s ago)
        val receivedLongAgo = System.currentTimeMillis() - 65_000L
        assertTrue(PhotoUploader.isExpired(future, receivedLongAgo, 60))
    }

    @Test
    fun testComputeSha256() {
        val sampleBytes = "Hello ConnectVLM".toByteArray(Charsets.UTF_8)
        val sha = PhotoUploader.computeSha256(sampleBytes)
        assertEquals(64, sha.length)
        assertTrue(sha.all { it in '0'..'9' || it in 'a'..'f' })
    }

    @Test
    fun testBuildUploadUrl() {
        val wss = "wss://www.skjlab.xyz"
        val path = "/api/v1/devices/phone001/photos/req-123/content"
        val url = PhotoUploader.buildUploadUrl(wss, path)
        assertEquals("https://www.skjlab.xyz/api/v1/devices/phone001/photos/req-123/content", url)

        val wsDev = "ws://127.0.0.1:8000"
        val devUrl = PhotoUploader.buildUploadUrl(wsDev, path)
        assertEquals("http://127.0.0.1:8000/api/v1/devices/phone001/photos/req-123/content", devUrl)
    }

    @Test
    fun testStripForbiddenMetadata() {
        // Construct dummy JPEG with APP0, APP2 (ICC profile), COM, and SOS
        val app0 = byteArrayOf(0xFF.toByte(), 0xE0.toByte(), 0x00, 0x05, 0x01, 0x02, 0x03)
        val app2 = byteArrayOf(0xFF.toByte(), 0xE2.toByte(), 0x00, 0x06, 0x49, 0x43, 0x43, 0x00) // ICC
        val com = byteArrayOf(0xFF.toByte(), 0xFE.toByte(), 0x00, 0x05, 0x61, 0x62, 0x63) // Comment
        val sos = byteArrayOf(0xFF.toByte(), 0xDA.toByte(), 0x00, 0x02, 0x11, 0x22, 0xFF.toByte(), 0xD9.toByte())

        val raw = byteArrayOf(0xFF.toByte(), 0xD8.toByte()) + app0 + app2 + com + sos
        val cleaned = PhotoUploader.stripForbiddenMetadata(raw)

        // Verify APP2 and COM are stripped, but APP0 and SOS remain
        val expected = byteArrayOf(0xFF.toByte(), 0xD8.toByte()) + app0 + sos
        assertArrayEquals(expected, cleaned)
    }
}

