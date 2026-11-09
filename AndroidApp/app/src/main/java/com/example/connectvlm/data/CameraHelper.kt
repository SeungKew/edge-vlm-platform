package com.example.connectvlm.data

import android.Manifest
import android.app.KeyguardManager
import android.content.Context
import android.content.Intent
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
import android.os.PowerManager
import android.util.Size
import androidx.annotation.RequiresPermission
import com.example.connectvlm.MainActivity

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

        val keyguardManager = context.getSystemService(Context.KEYGUARD_SERVICE) as? KeyguardManager
        val powerManager = context.getSystemService(Context.POWER_SERVICE) as? PowerManager

        // Keyguard 상태인 경우 MainActivity를 잠금 화면 위로 활성화하여 CameraService의 Keyguard 차단을 방지
        if (keyguardManager?.isKeyguardLocked == true) {
            try {
                val intent = Intent(context, MainActivity::class.java).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_REORDER_TO_FRONT or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                }
                context.startActivity(intent)
            } catch (_: Exception) {
            }
        }

        // 화면이 꺼져 있는 경우 WakeLock을 취득하여 디스플레이 및 카메라 HAL을 즉시 깨움
        @Suppress("DEPRECATION")
        val wakeLock = powerManager?.let { pm ->
            try {
                pm.newWakeLock(
                    PowerManager.SCREEN_BRIGHT_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP or PowerManager.ON_AFTER_RELEASE,
                    "ConnectVLM::CameraCaptureWakeLock"
                ).apply {
                    acquire(10000L)
                }
            } catch (_: Exception) {
                null
            }
        }

        fun releaseLock() {
            synchronized(cameraLock) {
                isCameraCapturing = false
            }
            wakeLock?.let {
                if (it.isHeld) {
                    try {
                        it.release()
                    } catch (_: Exception) {
                    }
                }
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

        val isScreenInteractive = powerManager?.isInteractive ?: true
        val initialDelay = if (!isScreenInteractive) 350L else 0L

        fun openCameraWithRetry(retryCount: Int) {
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
                        if (retryCount < 2) {
                            cameraHandler.postDelayed({ openCameraWithRetry(retryCount + 1) }, 400L)
                        } else {
                            thread.quitSafely()
                            releaseLock()
                            val errorDesc = when (error) {
                                ERROR_CAMERA_IN_USE -> "카메라 사용 중 ($error)"
                                ERROR_MAX_CAMERAS_IN_USE -> "최대 카메라 수 초과 ($error)"
                                ERROR_CAMERA_DISABLED -> "카메라 비활성화됨/잠금 상태 ($error)"
                                ERROR_CAMERA_DEVICE -> "카메라 장치 오류 ($error)"
                                ERROR_CAMERA_SERVICE -> "카메라 서비스 오류 ($error)"
                                else -> "코드 $error"
                            }
                            mainHandler.post { onError(Exception("카메라 오픈 에러: $errorDesc")) }
                        }
                    }
                }, cameraHandler)
            } catch (e: Exception) {
                if (retryCount < 2) {
                    cameraHandler.postDelayed({ openCameraWithRetry(retryCount + 1) }, 400L)
                } else {
                    thread.quitSafely()
                    releaseLock()
                    mainHandler.post { onError(e) }
                }
            }
        }

        if (initialDelay > 0) {
            cameraHandler.postDelayed({ openCameraWithRetry(0) }, initialDelay)
        } else {
            openCameraWithRetry(0)
        }
    }
}
