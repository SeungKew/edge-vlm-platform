package com.example.connectvlm.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

object LlmApiClient {
    private val client = OkHttpClient.Builder()
        .connectTimeout(30, TimeUnit.SECONDS)
        .readTimeout(120, TimeUnit.SECONDS)
        .writeTimeout(30, TimeUnit.SECONDS)
        .build()

    suspend fun sendChatCompletion(
        endpointUrl: String,
        modelName: String,
        prompt: String,
        imageBase64: String?
    ): Result<String> = withContext(Dispatchers.IO) {
        val trimmedEndpoint = endpointUrl.trim().trimEnd('/')
        val fullUrl = when {
            trimmedEndpoint.endsWith("/chat/completions") -> trimmedEndpoint
            trimmedEndpoint.endsWith("/v1") -> "$trimmedEndpoint/chat/completions"
            else -> "$trimmedEndpoint/v1/chat/completions"
        }

        val urlsToTry = mutableListOf(fullUrl)
        if (fullUrl.contains("localhost")) {
            urlsToTry.add(fullUrl.replace("localhost", "10.0.2.2"))
        }

        var lastException: Exception? = null

        for (targetUrl in urlsToTry) {
            try {
                val jsonBody = JSONObject().apply {
                    put("model", modelName)
                    val messagesArray = JSONArray()
                    val userMessage = JSONObject().apply {
                        put("role", "user")

                        if (!imageBase64.isNullOrEmpty()) {
                            val contentArray = JSONArray()
                            val textContent = JSONObject().apply {
                                put("type", "text")
                                put("text", prompt)
                            }
                            val imageContent = JSONObject().apply {
                                put("type", "image_url")
                                put("image_url", JSONObject().apply {
                                    put("url", "data:image/jpeg;base64,$imageBase64")
                                })
                            }
                            contentArray.put(textContent)
                            contentArray.put(imageContent)
                            put("content", contentArray)
                        } else {
                            put("content", prompt)
                        }
                    }
                    messagesArray.put(userMessage)
                    put("messages", messagesArray)
                }

                val mediaType = "application/json; charset=utf-8".toMediaType()
                val requestBody = jsonBody.toString().toRequestBody(mediaType)

                val request = Request.Builder()
                    .url(targetUrl)
                    .post(requestBody)
                    .build()

                client.newCall(request).execute().use { response ->
                    val responseStr = response.body?.string() ?: ""
                    if (!response.isSuccessful) {
                        return@withContext Result.failure(
                            Exception("HTTP 오류 ${response.code}: ${response.message}\n$responseStr")
                        )
                    }

                    val responseJson = JSONObject(responseStr)
                    val choices = responseJson.optJSONArray("choices")
                    if (choices != null && choices.length() > 0) {
                        val firstChoice = choices.getJSONObject(0)
                        val message = firstChoice.optJSONObject("message")
                        val content = message?.optString("content")
                        if (!content.isNullOrEmpty()) {
                            return@withContext Result.success(content)
                        }
                    }
                    return@withContext Result.success(responseStr)
                }
            } catch (e: Exception) {
                lastException = e
            }
        }

        return@withContext Result.failure(
            lastException ?: Exception("네트워크 요청에 실패했습니다.")
        )
    }
}
