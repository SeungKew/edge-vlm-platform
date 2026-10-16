package com.example.connectvlm

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.ImageDecoder
import android.net.Uri
import android.os.Build
import android.provider.MediaStore
import android.util.Base64
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.ContextCompat
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.example.connectvlm.data.CameraHelper
import com.example.connectvlm.data.LlmApiClient
import kotlinx.coroutines.launch
import java.io.ByteArrayOutputStream

class MainViewModel : ViewModel() {

    var queryText by mutableStateOf("첨부한 이미지에서 사람들이 무엇을 하고 있는지 설명해줘.")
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

    var endpointUrl by mutableStateOf("http://localhost:8000/v1")
        private set

    var modelName by mutableStateOf("Gemma-4-E4B-it")
        private set

    fun updateQueryText(newText: String) {
        queryText = newText
    }

    fun updateEndpointUrl(newUrl: String) {
        endpointUrl = newUrl
    }

    fun updateModelName(newModel: String) {
        modelName = newModel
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
        if (isLoading) return

        isLoading = true
        answerText = "답변 생성중..."

        val prompt = queryText
        val bitmap = selectedImageBitmap
        val endpoint = endpointUrl
        val model = modelName

        viewModelScope.launch {
            val base64Image = bitmap?.let { bitmapToBase64(it) }

            val result = LlmApiClient.sendChatCompletion(
                endpointUrl = endpoint,
                modelName = model,
                prompt = prompt,
                imageBase64 = base64Image
            )

            result.fold(
                onSuccess = { responseContent ->
                    answerText = responseContent
                },
                onFailure = { error ->
                    answerText = "오류가 발생했습니다: ${error.localizedMessage ?: error.message}"
                }
            )

            isLoading = false
        }
    }

    fun resetQuery() {
        queryText = ""
        selectedImageUri = null
        selectedImageBitmap = null
        answerText = ""
        isLoading = false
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

    private fun bitmapToBase64(bitmap: Bitmap): String {
        val outputStream = ByteArrayOutputStream()
        val maxDimension = 1024
        val scaledBitmap = if (bitmap.width > maxDimension || bitmap.height > maxDimension) {
            val aspect = bitmap.width.toFloat() / bitmap.height.toFloat()
            val (newWidth, newHeight) = if (aspect > 1) {
                maxDimension to (maxDimension / aspect).toInt()
            } else {
                (maxDimension * aspect).toInt() to maxDimension
            }
            Bitmap.createScaledBitmap(bitmap, newWidth, newHeight, true)
        } else {
            bitmap
        }
        scaledBitmap.compress(Bitmap.CompressFormat.JPEG, 85, outputStream)
        return Base64.encodeToString(outputStream.toByteArray(), Base64.NO_WRAP)
    }
}
