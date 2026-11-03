package com.example.connectvlm.data.photo

import org.json.JSONObject

/**
 * Data structures for photo_v1 protocol extension (EDGE-VLM-PHOTO-001)
 */
data class PhotoCaptureCommand(
    val requestId: String,
    val commandMessageId: String,
    val deviceId: String,
    val captureMode: String,
    val timeoutSec: Int,
    val expiresAt: String,
    val contentType: String,
    val maxBytes: Long,
    val maxLongEdge: Int,
    val uploadPath: String,
    val timestamp: String,
    val receivedAtMs: Long = System.currentTimeMillis()
) {
    companion object {
        fun fromMessage(msg: JSONObject, messageId: String, requestId: String): PhotoCaptureCommand? {
            val payload = msg.optJSONObject("payload") ?: return null
            val captureMode = payload.optString("capture_mode")
            val timeoutSec = payload.optInt("timeout_sec", 60)
            val expiresAt = payload.optString("expires_at")
            val contentType = payload.optString("content_type", "image/jpeg")
            val maxBytes = payload.optLong("max_bytes", 2097152L)
            val maxLongEdge = payload.optInt("max_long_edge", 1280)
            val uploadPath = payload.optString("upload_path")
            val timestamp = msg.optString("timestamp")
            val deviceId = msg.optString("device_id")

            if (uploadPath.isEmpty()) return null

            return PhotoCaptureCommand(
                requestId = requestId,
                commandMessageId = messageId,
                deviceId = deviceId,
                captureMode = captureMode,
                timeoutSec = timeoutSec,
                expiresAt = expiresAt,
                contentType = contentType,
                maxBytes = maxBytes,
                maxLongEdge = maxLongEdge,
                uploadPath = uploadPath,
                timestamp = timestamp
            )
        }
    }
}

sealed class PhotoResult {
    data class Success(
        val requestId: String,
        val captureTimestamp: String,
        val byteLength: Long,
        val sha256: String
    ) : PhotoResult()

    data class Error(
        val requestId: String,
        val errorCode: String,
        val errorMessage: String
    ) : PhotoResult()
}
