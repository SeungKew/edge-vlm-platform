package com.example.connectvlm.data

import android.Manifest
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageFormat
import android.graphics.Matrix
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.hardware.camera2.TotalCaptureResult
import android.hardware.camera2.params.OutputConfiguration
import android.hardware.camera2.params.SessionConfiguration
import android.media.ImageReader
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.util.Size
import androidx.annotation.RequiresPermission

object CameraHelper {
    private val cameraLock = Any()
    @Volatile
    private var isCameraCapturing = false

    fun isBusy(): Boolean = isCameraCapturing

    @RequiresPermission(Manifest.permission.CAMERA)
    fun captureSilentRearPhoto(
        context: Context,
        onPhotoCaptured: (Bitmap) -> Unit,
        onError: (Exception) -> Unit
    ) {
        val mainHandler = Handler(Looper.getMainLooper())

        synchronized(cameraLock) {
            if (isCameraCapturing) {
                mainHandler.post { onError(Exception("카메라가 이미 사용 중입니다. (DEVICE_BUSY)")) }
                return
            }
            isCameraCapturing = true
        }

        fun releaseLock() {
            synchronized(cameraLock) {
                isCameraCapturing = false
            }
        }

        val cameraManager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager

        val cameraId = cameraManager.cameraIdList.firstOrNull { id ->
            val characteristics = cameraManager.getCameraCharacteristics(id)
            val facing = characteristics.get(CameraCharacteristics.LENS_FACING)
            facing == CameraCharacteristics.LENS_FACING_BACK
        } ?: run {
            releaseLock()
            mainHandler.post { onError(Exception("후면 카메라를 찾을 수 없습니다.")) }
            return
        }

        val characteristics = cameraManager.getCameraCharacteristics(cameraId)
        val map = characteristics.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)
        val jpegSizes = map?.getOutputSizes(ImageFormat.JPEG)

        val chosenSize = jpegSizes?.firstOrNull { it.width <= 1920 && it.height <= 1080 }
            ?: jpegSizes?.firstOrNull()
            ?: Size(1280, 720)

        val imageReader = ImageReader.newInstance(chosenSize.width, chosenSize.height, ImageFormat.JPEG, 1)

        val thread = HandlerThread("CameraCaptureThread").apply { start() }
        val cameraHandler = Handler(thread.looper)

        imageReader.setOnImageAvailableListener({ reader ->
            val image = reader.acquireNextImage()
            if (image != null) {
                val buffer = image.planes[0].buffer
                val bytes = ByteArray(buffer.remaining())
                buffer.get(bytes)
                image.close()

                var bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)

                val sensorOrientation = characteristics.get(CameraCharacteristics.SENSOR_ORIENTATION) ?: 0
                if (sensorOrientation != 0 && bitmap != null) {
                    val matrix = Matrix().apply { postRotate(sensorOrientation.toFloat()) }
                    bitmap = Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, matrix, true)
                }

                thread.quitSafely()
                releaseLock()

                mainHandler.post {
                    if (bitmap != null) {
                        onPhotoCaptured(bitmap)
                    } else {
                        onError(Exception("이미지 변환에 실패했습니다."))
                    }
                }
            }
        }, cameraHandler)

        try {
            cameraManager.openCamera(cameraId, object : CameraDevice.StateCallback() {
                override fun onOpened(camera: CameraDevice) {
                    try {
                        val captureBuilder = camera.createCaptureRequest(CameraDevice.TEMPLATE_STILL_CAPTURE)
                        captureBuilder.addTarget(imageReader.surface)
                        captureBuilder.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE)
                        captureBuilder.set(CaptureRequest.CONTROL_AE_MODE, CaptureRequest.CONTROL_AE_MODE_ON)

                        val surfaces = listOf(imageReader.surface)

                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                            val sessionConfiguration = SessionConfiguration(
                                SessionConfiguration.SESSION_REGULAR,
                                surfaces.map { OutputConfiguration(it) },
                                context.mainExecutor,
                                object : CameraCaptureSession.StateCallback() {
                                    override fun onConfigured(session: CameraCaptureSession) {
                                        try {
                                            session.capture(
                                                captureBuilder.build(),
                                                object : CameraCaptureSession.CaptureCallback() {
                                                    override fun onCaptureCompleted(
                                                        session: CameraCaptureSession,
                                                        request: CaptureRequest,
                                                        result: TotalCaptureResult
                                                    ) {
                                                        super.onCaptureCompleted(session, request, result)
                                                        camera.close()
                                                    }
                                                },
                                                cameraHandler
                                            )
                                        } catch (e: Exception) {
                                            camera.close()
                                            thread.quitSafely()
                                            releaseLock()
                                            mainHandler.post { onError(e) }
                                        }
                                    }

                                    override fun onConfigureFailed(session: CameraCaptureSession) {
                                        camera.close()
                                        thread.quitSafely()
                                        releaseLock()
                                        mainHandler.post { onError(Exception("카메라 세션 설정에 실패했습니다.")) }
                                    }
                                }
                            )
                            camera.createCaptureSession(sessionConfiguration)
                        } else {
                            @Suppress("DEPRECATION")
                            camera.createCaptureSession(surfaces, object : CameraCaptureSession.StateCallback() {
                                override fun onConfigured(session: CameraCaptureSession) {
                                    try {
                                        session.capture(
                                            captureBuilder.build(),
                                            object : CameraCaptureSession.CaptureCallback() {
                                                override fun onCaptureCompleted(
                                                    session: CameraCaptureSession,
                                                    request: CaptureRequest,
                                                    result: TotalCaptureResult
                                                ) {
                                                    super.onCaptureCompleted(session, request, result)
                                                    camera.close()
                                                }
                                            },
                                            cameraHandler
                                        )
                                    } catch (e: Exception) {
                                        camera.close()
                                        thread.quitSafely()
                                        releaseLock()
                                        mainHandler.post { onError(e) }
                                    }
                                }

                                override fun onConfigureFailed(session: CameraCaptureSession) {
                                    camera.close()
                                    thread.quitSafely()
                                    releaseLock()
                                    mainHandler.post { onError(Exception("카메라 세션 설정에 실패했습니다.")) }
                                }
                            }, cameraHandler)
                        }
                    } catch (e: Exception) {
                        camera.close()
                        thread.quitSafely()
                        releaseLock()
                        mainHandler.post { onError(e) }
                    }
                }

                override fun onDisconnected(camera: CameraDevice) {
                    camera.close()
                    thread.quitSafely()
                    releaseLock()
                }

                override fun onError(camera: CameraDevice, error: Int) {
                    camera.close()
                    thread.quitSafely()
                    releaseLock()
                    mainHandler.post { onError(Exception("카메라 오픈 에러: $error")) }
                }
            }, cameraHandler)
        } catch (e: Exception) {
            thread.quitSafely()
            releaseLock()
            mainHandler.post { onError(e) }
        }
    }
}
