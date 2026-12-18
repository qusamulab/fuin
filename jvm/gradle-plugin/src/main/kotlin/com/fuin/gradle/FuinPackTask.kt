package com.fuin.gradle

import org.gradle.api.DefaultTask
import org.gradle.api.GradleException
import org.gradle.api.tasks.Internal
import org.gradle.api.tasks.TaskAction
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.RequestBody.Companion.asRequestBody
import java.io.File

/**
 * Gradle task that packs an APK using fuin.
 *
 * Supports two modes:
 * 1. CLI mode: shells out to `fuin-pack` binary
 * 2. Server mode: uploads APK to a fuin server via HTTP API
 */
abstract class FuinPackTask : DefaultTask() {

    @get:Internal
    lateinit var extension: FuinExtension

    @TaskAction
    fun pack() {
        val apkDir = project.layout.buildDirectory.dir("outputs/apk/release").get().asFile
        val apks = apkDir.listFiles { f -> f.extension == "apk" && !f.name.contains("packed") }
            ?: throw GradleException("No release APK found in ${apkDir.absolutePath}")

        if (apks.isEmpty()) {
            throw GradleException("No release APK found in ${apkDir.absolutePath}")
        }

        val inputApk = apks.first()
        val outputApk = File(inputApk.parent, inputApk.nameWithoutExtension + "_packed.apk")

        if (extension.serverUrl.isPresent) {
            packViaServer(inputApk, outputApk)
        } else {
            packViaCli(inputApk, outputApk)
        }

        logger.lifecycle("Fuin: packed APK -> ${outputApk.absolutePath}")
    }

    private fun packViaCli(input: File, output: File) {
        val cli = extension.cliPath.get()
        val cmd = mutableListOf(cli, "pack", input.absolutePath, output.absolutePath)

        if (extension.keystore.isPresent) {
            cmd += listOf("--keystore", extension.keystore.get())
        }
        if (extension.keystoreAlias.isPresent) {
            cmd += listOf("--key-alias", extension.keystoreAlias.get())
        }
        if (extension.rootDetection.getOrElse(false)) {
            cmd += "--root-detection"
        }
        if (extension.emulatorDetection.getOrElse(false)) {
            cmd += "--emulator-detection"
        }
        if (extension.encryptStrings.getOrElse(false)) {
            cmd += "--encrypt-strings"
        }
        if (!extension.encryptNativeLibs.getOrElse(true)) {
            cmd += "--no-native-encrypt"
        }
        if (!extension.encryptResources.getOrElse(true)) {
            cmd += "--no-resource-encrypt"
        }

        logger.lifecycle("Fuin: packing ${input.name} via CLI")

        val builder = ProcessBuilder(cmd).redirectErrorStream(true)
        val env = builder.environment()
        extension.keystorePassword.orNull?.let { env["FUIN_KEYSTORE_STORE_PASS"] = it }
        extension.keyPassword.orNull?.let { env["FUIN_KEYSTORE_KEY_PASS"] = it }
        val process = builder.start()

        val outputText = process.inputStream.bufferedReader().use { it.readText() }
        val exitCode = process.waitFor()

        if (exitCode != 0) {
            throw GradleException("fuin-pack failed (exit $exitCode):\n$outputText")
        }

        logger.info(outputText)
    }

    private fun packViaServer(input: File, output: File) {
        val serverUrl = extension.serverUrl.get().trimEnd('/')
        val apiKey = extension.apiKey.getOrElse("")

        if (apiKey.isEmpty()) {
            throw GradleException("fuin.apiKey must be set when using server mode")
        }

        logger.lifecycle("Fuin: uploading to $serverUrl/pack ...")

        val client = FuinServerClient(serverUrl, apiKey)
        val body = okhttp3.MultipartBody.Builder()
            .setType(okhttp3.MultipartBody.FORM)
            .addFormDataPart(
                "file",
                input.name,
                input.asRequestBody("application/vnd.android.package-archive".toMediaTypeOrNull())
            )
            .addFormDataPart("root_detection", extension.rootDetection.getOrElse(false).toString())
            .addFormDataPart("emulator_detection", extension.emulatorDetection.getOrElse(false).toString())
            .addFormDataPart("encrypt_strings", extension.encryptStrings.getOrElse(false).toString())
            .addFormDataPart("encrypt_native", extension.encryptNativeLibs.getOrElse(true).toString())
            .addFormDataPart("encrypt_assets", extension.encryptResources.getOrElse(true).toString())
            .build()

        val jobId = client.submit(body)
        logger.lifecycle("Fuin: job started: $jobId")

        repeat(120) {
            Thread.sleep(2000)
            val job = client.status(jobId)
            when (job.getString("status")) {
                "done" -> {
                    val result = job.getJSONObject("result")
                    client.download(result.getString("app_id"), output)
                    return
                }
                "error" -> throw GradleException("Fuin pack failed: ${job.optString("error", "unknown error")}")
            }
        }
        throw GradleException("Fuin pack timed out after 4 minutes")
    }
}
