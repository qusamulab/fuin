package com.fuin.gradle

import com.sun.net.httpserver.HttpServer
import okhttp3.RequestBody.Companion.toRequestBody
import org.gradle.api.GradleException
import java.net.InetSocketAddress
import java.nio.file.Files
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue

class FuinServerClientTest {
    private val server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
    private val client = FuinServerClient("http://127.0.0.1:${server.address.port}", "test-key")
    private val directory = Files.createTempDirectory("fuin-test").toFile()
    private val output = directory.resolve("packed.apk")

    private fun respond(path: String, status: Int, text: String) {
        server.createContext(path) { exchange ->
            exchange.use {
                val code = if (it.requestHeaders.getFirst("X-API-Key") == "test-key") status else 401
                val body = text.toByteArray()
                it.sendResponseHeaders(code, body.size.toLong())
                it.responseBody.write(body)
            }
        }
    }

    @AfterTest
    fun close() {
        server.stop(0)
        directory.deleteRecursively()
    }

    @Test
    fun submitsPollsAndDownloads() {
        respond("/pack", 200, """{"job_id":"job"}""")
        respond("/jobs/job", 200, """{"result":{"app_id":"build"}}""")
        respond("/apps/build/download", 200, "sample bytes")
        server.start()
        val job = client.submit("input".toRequestBody())
        val result = client.status(job).getJSONObject("result")
        client.download(result.getString("app_id"), output)
        assertEquals("sample bytes", output.readText())
    }

    @Test
    fun reportsPollingErrorsBeforeParsingJson() {
        respond("/jobs/job", 503, "unavailable")
        server.start()
        val failure = assertFailsWith<GradleException> { client.status("job") }
        assertTrue(failure.message.orEmpty().contains("HTTP 503"))
    }

    @Test
    fun failedDownloadsPreservePreviousBuild() {
        respond("/apps/missing/download", 404, "not found")
        respond("/apps/empty/download", 200, "")
        server.start()
        output.writeText("original")
        for (id in listOf("missing", "empty")) {
            assertFailsWith<GradleException> { client.download(id, output) }
            assertEquals("original", output.readText())
            assertEquals(listOf(output), directory.listFiles()!!.toList())
        }
    }
}
