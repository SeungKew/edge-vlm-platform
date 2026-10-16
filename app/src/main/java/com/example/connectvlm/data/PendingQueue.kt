package com.example.connectvlm.data

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

class PendingQueue(context: Context, filename: String = "pending_messages.json") {

    private val file = File(context.filesDir, filename)
    private val items = mutableListOf<JSONObject>()

    init {
        load()
    }

    @Synchronized
    private fun load() {
        items.clear()
        if (file.exists()) {
            try {
                val jsonStr = file.readText(Charsets.UTF_8)
                val jsonArray = JSONArray(jsonStr)
                for (i in 0 until jsonArray.length()) {
                    items.add(jsonArray.getJSONObject(i))
                }
            } catch (e: Exception) {
                e.printStackTrace()
            }
        }
    }

    @Synchronized
    private fun save() {
        try {
            val jsonArray = JSONArray()
            for (item in items) {
                jsonArray.put(item)
            }
            file.writeText(jsonArray.toString(), Charsets.UTF_8)
        } catch (e: Exception) {
            e.printStackTrace()
        }
    }

    @Synchronized
    fun add(msg: JSONObject) {
        items.add(msg)
        save()
    }

    @Synchronized
    fun drop(messageId: String) {
        val initialSize = items.size
        items.removeAll { item ->
            item.optString("message_id") == messageId
        }
        if (items.size != initialSize) {
            save()
        }
    }

    @Synchronized
    fun getAll(): List<JSONObject> {
        return ArrayList(items)
    }

    @Synchronized
    fun clear() {
        items.clear()
        save()
    }
}
