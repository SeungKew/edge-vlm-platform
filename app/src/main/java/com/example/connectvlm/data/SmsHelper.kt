package com.example.connectvlm.data

import android.content.Context
import android.os.Build
import android.telephony.SmsManager
import android.util.Log

object SmsHelper {
    private const val TAG = "SmsHelper"

    fun sendSms(context: Context, phoneNumber: String, message: String): Boolean {
        val cleanNumber = phoneNumber.trim().replace("-", "").replace(" ", "")
        if (cleanNumber.isBlank()) return false

        return try {
            val smsManager = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                context.getSystemService(SmsManager::class.java)
            } else {
                @Suppress("DEPRECATION")
                SmsManager.getDefault()
            }
            smsManager.sendTextMessage(cleanNumber, null, message, null, null)
            Log.d(TAG, "SMS successfully sent to $cleanNumber: $message")
            true
        } catch (e: Exception) {
            Log.e(TAG, "Failed to send SMS to $cleanNumber", e)
            false
        }
    }
}
