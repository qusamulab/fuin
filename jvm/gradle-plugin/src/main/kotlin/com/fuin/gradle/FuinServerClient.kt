package com.fuin.gradle

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.ResponseBody
import org.gradle.api.GradleException
import org.json.JSONObject
import java.io.File
import java.nio.file.Files
import java.nio.file.StandardCopyOption.REPLACE_EXISTING
import java.time.Duration

/** Only publish a download after the HTTP response has been read successfully. */
internal class FuinServerClient(private val serverUrl: String, private val apiKey: String) {
    private val client = OkHttpClient.Builder()
        .callTimeout(Duration.ofMinutes(10))
        .build()

    private fun <T> request(path: String, body: RequestBody? = null, read: (ResponseBody) -> T): T {
        val builder = Request.Builder()
            .url("$serverUrl/$path")
            .header("X-API-Key", apiKey)
        if (body != null) builder.post(body)
        return client.newCall(builder.build()).execute().use { response ->
            if (response.code != 200) {
                throw GradleException("Fuin request to /$path failed (HTTP ${response.code})")
            }
            read(response.body)
        }
    }

    fun submit(body: RequestBody): String =
        request("pack", body) { JSONObject(it.string()).getString("job_id") }

    fun status(jobId: String): JSONObject =
        request("jobs/$jobId") { JSONObject(it.string()) }

    fun download(appId: String, output: File) {
        request("apps/$appId/download") { body ->
            val destination = output.toPath().toAbsolutePath()
            val pending = Files.createTempFile(destination.parent, ".fuin-", ".tmp")
            try {
                val size = body.byteStream().use { Files.copy(it, pending, REPLACE_EXISTING) }
                if (size == 0L) throw GradleException("Fuin returned an empty APK")
                Files.move(pending, destination, REPLACE_EXISTING)
            } finally {
                Files.deleteIfExists(pending)
            }
        }
    }
}
