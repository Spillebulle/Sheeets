package io.github.spillebulle.sheeets.update

import android.app.Activity
import android.content.Intent
import android.view.View
import android.webkit.WebView
import androidx.core.content.FileProvider
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import app.tauri.annotation.Command
import app.tauri.annotation.InvokeArg
import app.tauri.annotation.TauriPlugin
import app.tauri.plugin.Channel
import app.tauri.plugin.Invoke
import app.tauri.plugin.Plugin
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import kotlin.concurrent.thread

class UpdateFiles : FileProvider()

@InvokeArg
class FetchArgs {
    lateinit var url: String
    lateinit var file: String
    lateinit var progress: Channel
}

@InvokeArg
class InstallArgs {
    lateinit var file: String
}

@TauriPlugin
class UpdatePlugin(private val activity: Activity) : Plugin(activity) {
    /**
     * Keep the page out from under the status bar, the navigation bar, a
     * camera hole and the keyboard.  Tauri's activity draws to the edges of
     * the screen, and the WebView does not tell the page how much of that is
     * covered: the clock stood on the interface's own top bar, and on its
     * buttons (2026-12-02, in the pictures of the update test).  Not about
     * updating; it is here because this is the one piece of Kotlin there is.
     */
    override fun load(webView: WebView) {
        val around = activity.findViewById<View>(android.R.id.content) ?: return
        ViewCompat.setOnApplyWindowInsetsListener(around) { view, insets ->
            val covered = insets.getInsets(
                WindowInsetsCompat.Type.systemBars() or
                    WindowInsetsCompat.Type.displayCutout() or
                    WindowInsetsCompat.Type.ime()
            )
            view.setPadding(covered.left, covered.top, covered.right, covered.bottom)
            WindowInsetsCompat.CONSUMED
        }
        ViewCompat.requestApplyInsets(around)
    }

    private val folder get() = File(activity.cacheDir, "updates")

    /** Only ever a plain name inside the folder, whatever is asked for. */
    private fun place(name: String) = File(folder, File(name).name)

    @Command
    fun fetch(invoke: Invoke) {
        val args = invoke.parseArgs(FetchArgs::class.java)
        thread(name = "sheeets-update") {
            try {
                folder.deleteRecursively()          // an older update, or half of one
                if (!folder.mkdirs()) throw IOException("There is no room on this device for the update.")
                val part = place(args.file + ".part")
                download(args.url, part, args.progress)
                if (!part.renameTo(place(args.file))) throw IOException("The update could not be saved.")
                invoke.resolve()
            } catch (e: Exception) {
                folder.deleteRecursively()
                invoke.reject(e.message ?: "The download failed.")
            }
        }
    }

    private fun download(url: String, to: File, progress: Channel) {
        val connection = URL(url).openConnection() as HttpURLConnection
        connection.connectTimeout = 15_000
        connection.readTimeout = 30_000
        try {
            if (connection.responseCode != 200) throw IOException("GitHub answered ${connection.responseCode}.")
            val total = connection.contentLengthLong
            var done = 0L
            var told = 0L
            connection.inputStream.use { from ->
                to.outputStream().use { into ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val read = from.read(buffer)
                        if (read < 0) break
                        into.write(buffer, 0, read)
                        done += read
                        if (done - told >= 256 * 1024 || done == total) {
                            told = done
                            progress.sendObject(mapOf("done" to done, "total" to maxOf(total, 0L)))
                        }
                    }
                }
            }
            // That it is this app, signed with the same key, is Android's to
            // check, and it does. This is only that it all arrived.
            if (total >= 0 && done != total) throw IOException("The download stopped before the end.")
        } finally {
            connection.disconnect()
        }
    }

    @Command
    fun install(invoke: Invoke) {
        try {
            val apk = place(invoke.parseArgs(InstallArgs::class.java).file)
            if (!apk.isFile) throw IOException("The download is no longer on this device. Start the update again.")
            val uri = FileProvider.getUriForFile(activity, "${activity.packageName}.updatefiles", apk)
            // The first time, Android asks here whether Sheeets may install
            // apps, and goes on to the installer once it may.
            activity.startActivity(Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, "application/vnd.android.package-archive")
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            })
            invoke.resolve()
        } catch (e: Exception) {
            invoke.reject(e.message ?: "Android could not open the installer.")
        }
    }
}
