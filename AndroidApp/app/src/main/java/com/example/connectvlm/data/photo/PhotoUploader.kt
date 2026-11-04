package com.example.connectvlm.data.photo

import android.graphics.Bitmap
import android.graphics.Matrix
import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.ByteArrayOutputStream
import java.net.URI
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.util.concurrent.TimeUnit
import kotlin.math.max

object PhotoUploader {
    private const val TAG = "PhotoUploader"

    private val httpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .writeTimeout(15, TimeUnit.SECONDS)
        .build()

    fun nowIso(): String {
        val df = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US).apply {
            timeZone = TimeZone.getTimeZone("UTC")
        }
        return df.format(Date())
    }

    /**
     * Checks if command is expired based on either expiresAt or elapsed timeoutSec
     */
    fun isExpired(expiresAt: String?, receivedAtMs: Long, timeoutSec: Int): Boolean {
        // 1. Elapsed local time check
        val elapsedSec = (System.currentTimeMillis() - receivedAtMs) / 1000
        if (elapsedSec >= timeoutSec) return true

        // 2. ISO expiresAt check
        if (!expiresAt.isNullOrEmpty()) {
            try {
                val cleanExp = expiresAt.replace("Z", "").take(19)
                val df = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US).apply {
                    timeZone = TimeZone.getTimeZone("UTC")
                }
                val expDate = df.parse(cleanExp)
                if (expDate != null && Date().after(expDate)) {
                    return true
                }
            } catch (e: Exception) {
                Log.w(TAG, "만료 시간 파싱 실패: $expiresAt", e)
            }
        }
        return false
    }

    /**
     * Resizes bitmap (maxLongEdge) preserving aspect ratio without upscaling,
     * strips metadata, compresses to JPEG <= maxBytes.
     */
    fun processBitmapToJpeg(
        bitmap: Bitmap,
        maxLongEdge: Int = 1280,
        maxBytes: Long = 2097152L
    ): ByteArray? {
        val w = bitmap.width
        val h = bitmap.height
        val longest = max(w, h)

        val scaledBitmap = if (longest > maxLongEdge) {
            val scale = maxLongEdge.toFloat() / longest.toFloat()
            val matrix = Matrix().apply { postScale(scale, scale) }
            Bitmap.createBitmap(bitmap, 0, 0, w, h, matrix, true)
        } else {
            bitmap
        }

        // Try qualities from 90 down to 40
        val qualities = intArrayOf(90, 85, 75, 60, 50, 40)
        for (q in qualities) {
            val stream = ByteArrayOutputStream()
            scaledBitmap.compress(Bitmap.CompressFormat.JPEG, q, stream)
            val rawBytes = stream.toByteArray()
            val cleanBytes = stripForbiddenMetadata(rawBytes)
            if (cleanBytes.size <= maxBytes) {
                if (scaledBitmap != bitmap) {
                    scaledBitmap.recycle()
                }
                return cleanBytes
            }
        }

        if (scaledBitmap != bitmap) {
            scaledBitmap.recycle()
        }
        return null
    }

    /**
     * Strips forbidden metadata markers (EXIF, XMP, ICC, IPTC, COM, etc.) according to EDGE-VLM-PHOTO-001.
     * Allowed: APP0 (0xE0) and standard JPEG structural markers (SOF, DHT, DQT, DRI, SOS, etc.).
     * Forbidden: APP1~APP15 (0xE1~0xEF), COM (0xFE).
     */
    fun stripForbiddenMetadata(jpegBytes: ByteArray): ByteArray {
        if (jpegBytes.size < 4 || jpegBytes[0] != 0xFF.toByte() || jpegBytes[1] != 0xD8.toByte()) {
            return jpegBytes
        }

        val out = ByteArrayOutputStream(jpegBytes.size)
        out.write(0xFF)
        out.write(0xD8)

        var i = 2
        val n = jpegBytes.size

        while (i < n - 1) {
            if (jpegBytes[i] == 0xFF.toByte()) {
                val marker = jpegBytes[i + 1].toInt() and 0xFF

                if (marker == 0xD9) { // EOI
                    out.write(jpegBytes, i, n - i)
                    break
                }
                if (marker == 0xDA) { // SOS (Start of Scan) - image entropy data follows
                    out.write(jpegBytes, i, n - i)
                    break
                }

                if (marker != 0x00 && marker != 0xFF) {
                    if (i + 4 > n) break
                    val len = ((jpegBytes[i + 2].toInt() and 0xFF) shl 8) or (jpegBytes[i + 3].toInt() and 0xFF)
                    val segmentEnd = i + 2 + len
                    if (segmentEnd > n) break

                    // Forbidden: APP1~APP15 (0xE1..0xEF) and COM (0xFE)
                    val isForbidden = (marker in 0xE1..0xEF) || (marker == 0xFE)
                    if (!isForbidden) {
                        out.write(jpegBytes, i, 2 + len)
                    }
                    i = segmentEnd
                    continue
                }
            }
            i++
        }

        return out.toByteArray()
    }

    /**
     * Computes SHA256 hex string (lowercase 64 chars)
     */
    fun computeSha256(bytes: ByteArray): String {
        val digest = MessageDigest.getInstance("SHA-256")
        val hash = digest.digest(bytes)
        return hash.joinToString("") { "%02x".format(it) }
    }

    /**
     * Resolves the full HTTPS upload URL from serverWssUrl and relative uploadPath
     */
    fun buildUploadUrl(serverWssUrl: String, uploadPath: String): String {
        val uri = URI(serverWssUrl)
        val scheme = when (uri.scheme?.lowercase(Locale.US)) {
            "ws" -> "http"
            "http" -> "http"
            else -> "https"
        }
        val host = uri.host
        val port = uri.port
        val portStr = if (port != -1 && port != 80 && port != 443) ":$port" else ""
        val normalizedPath = if (uploadPath.startsWith("/")) uploadPath else "/$uploadPath"
        return "$scheme://$host$portStr$normalizedPath"
    }

    sealed class UploadHttpResult {
        data class Success(val statusCode: Int, val body: String) : UploadHttpResult()
        data class Conflict(val message: String) : UploadHttpResult()
        data class Expired(val message: String) : UploadHttpResult()
        data class Error(val statusCode: Int, val message: String) : UploadHttpResult()
        data class NetworkFailure(val exception: Exception) : UploadHttpResult()
    }

    /**
     * Uploads JPEG via HTTPS PUT with retry policy (2s then 5s for timeout/5xx, max 2 retries)
     */
    suspend fun uploadJpegWithRetry(
        uploadUrl: String,
        deviceToken: String,
        jpegBytes: ByteArray,
        captureTimestamp: String,
        sha256Hex: String,
        isCancelled: () -> Boolean
    ): UploadHttpResult = withContext(Dispatchers.IO) {
        val delaysMs = longArrayOf(0L, 2000L, 5000L) // attempt 0 (immediate), attempt 1 (+2s), attempt 2 (+5s)

        var lastResult: UploadHttpResult = UploadHttpResult.Error(500, "초기화 전")

        for (attempt in delaysMs.indices) {
            if (isCancelled()) {
                return@withContext UploadHttpResult.Error(499, "업로드 취소됨")
            }

            val delay = delaysMs[attempt]
            if (delay > 0) {
                try {
                    kotlinx.coroutines.delay(delay)
                } catch (e: Exception) {
                    return@withContext UploadHttpResult.Error(499, "대기 중 취소")
                }
            }

            if (isCancelled()) {
                return@withContext UploadHttpResult.Error(499, "업로드 취소됨")
            }

            Log.d(TAG, "PUT 시도 ${attempt + 1}/3: $uploadUrl, 크기=${jpegBytes.size}")

            try {
                val mediaType = "image/jpeg".toMediaType()
                val requestBody = jpegBytes.toRequestBody(mediaType)
                val request = Request.Builder()
                    .url(uploadUrl)
                    .put(requestBody)
                    .addHeader("Authorization", "Bearer $deviceToken")
                    .addHeader("Content-Type", "image/jpeg")
                    .addHeader("Content-Length", jpegBytes.size.toString())
                    .addHeader("X-Photo-Capture-Timestamp", captureTimestamp)
                    .addHeader("X-Photo-SHA256", sha256Hex)
                    .build()

                httpClient.newCall(request).execute().use { response ->
                    val code = response.code
                    val body = response.body?.string().orEmpty()

                    when (code) {
                        200, 201 -> {
                            Log.d(TAG, "PUT 성공: HTTP $code")
                            return@withContext UploadHttpResult.Success(code, body)
                        }
                        409 -> {
                            Log.w(TAG, "PUT 409 Conflict: $body")
                            return@withContext UploadHttpResult.Conflict(body)
                        }
                        410 -> {
                            Log.w(TAG, "PUT 410 Expired: $body")
                            return@withContext UploadHttpResult.Expired(body)
                        }
                        in 400..499 -> {
                            // 4xx는 재시도하지 않음
                            Log.w(TAG, "PUT $code 클라이언트 오류 (재시도 중지): $body")
                            return@withContext UploadHttpResult.Error(code, body)
                        }
                        else -> {
                            // 5xx는 재시도 가능
                            Log.w(TAG, "PUT $code 서버 오류 (재시도 예정): $body")
                            lastResult = UploadHttpResult.Error(code, body)
                        }
                    }
                }
            } catch (e: Exception) {
                Log.w(TAG, "PUT 네트워크 에러 (재시도 예정): ${e.message}")
                lastResult = UploadHttpResult.NetworkFailure(e)
            }
        }

        lastResult
    }
}
