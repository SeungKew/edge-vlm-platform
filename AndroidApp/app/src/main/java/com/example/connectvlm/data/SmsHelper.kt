package com.example.connectvlm.data

import android.content.Context
import android.os.Build
import android.telephony.SmsManager
import android.util.Log
import com.example.connectvlm.data.sms.SmsDispatcher

object SmsHelper {
    private const val TAG = "SmsHelper"

    fun sendSms(context: Context, phoneNumber: String, message: String): Boolean {
        val cleanNumber = phoneNumber.trim().replace("-", "").replace(" ", "")
        if (cleanNumber.isBlank()) return false

        val maskedPhone = SmsDispatcher.maskPhoneNumber(cleanNumber)
        val maskedMsg = SmsDispatcher.maskMessage(message)

        return try {
            val smsManager = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                context.getSystemService(SmsManager::class.java)
            } else {
                @Suppress("DEPRECATION")
                SmsManager.getDefault()
            }

            val parts = smsManager.divideMessage(message)
            if (parts.size > 1) {
                smsManager.sendMultipartTextMessage(cleanNumber, null, parts, null, null)
            } else {
                smsManager.sendTextMessage(cleanNumber, null, message, null, null)
            }
            Log.d(TAG, "SMS successfully dispatched to $maskedPhone: $maskedMsg")
            true
        } catch (e: Exception) {
            Log.e(TAG, "Failed to send SMS to $maskedPhone: ${e.message}")
            false
        }
    }
}
