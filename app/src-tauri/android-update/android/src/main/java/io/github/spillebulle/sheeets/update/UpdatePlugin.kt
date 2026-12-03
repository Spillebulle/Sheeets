package io.github.spillebulle.sheeets.update

import android.app.Activity
import android.app.Application
import android.content.Intent
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.view.View
import android.view.WindowManager
import android.webkit.WebView
import androidx.core.content.FileProvider
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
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

@InvokeArg
class BarsArgs {
    var red: Int = 0
    var green: Int = 0
    var blue: Int = 0
}

@InvokeArg
class WholeArgs {
    var on: Boolean = false
}

@TauriPlugin
class UpdatePlugin(private val activity: Activity) : Plugin(activity) {
    // The window there is now, and its colour.  Android makes a new one when
    // the text size or the display's scale is changed; the plugin, and the
    // activity it was made with, stay the first one's.
    private var shown = activity
    private var colour: Int? = null
    private var whole = false
    private var page: WebView? = null

    override fun load(webView: WebView) {
        page = webView
        keepClear(activity)
        activity.application.registerActivityLifecycleCallbacks(object : Application.ActivityLifecycleCallbacks {
            override fun onActivityResumed(activity: Activity) {
                shown = activity
                keepClear(activity)
                colour?.let { paint(it) }
                if (whole) hideBars(true)
            }
            override fun onActivityCreated(activity: Activity, savedInstanceState: Bundle?) {}
            override fun onActivityStarted(activity: Activity) {}
            override fun onActivityPaused(activity: Activity) {}
            override fun onActivityStopped(activity: Activity) {}
            override fun onActivitySaveInstanceState(activity: Activity, outState: Bundle) {}
            override fun onActivityDestroyed(activity: Activity) {}
        })
    }

    /**
     * Keep the page out from under the status bar, the navigation bar, a
     * camera hole and the keyboard.  Tauri's activity draws to the edges of
     * the screen, and the WebView does not tell the page how much of that is
     * covered: the clock stood on the interface's own top bar, and on its
     * buttons (2026-12-02, in the pictures of the update test).  Not about
     * updating; it is here because this is the one piece of Kotlin there is.
     */
    private fun keepClear(activity: Activity) {
        val around = activity.findViewById<View>(android.R.id.content) ?: return
        ViewCompat.setOnApplyWindowInsetsListener(around) { view, insets ->
            val covered = insets.getInsets(
                WindowInsetsCompat.Type.systemBars() or
                    WindowInsetsCompat.Type.displayCutout() or
                    WindowInsetsCompat.Type.ime()
            )
            if (whole) {
                // A piece has all of the screen, also the strip beside a camera
                // hole.  That strip was kept clear with the bars gone, and was
                // the black band the owner saw where the status bar had been
                // (2026-12-03).  The page is told how far down the hole goes
                // and keeps its buttons off it, not the music: the WebView's
                // own `env(safe-area-inset-top)` was 0 here.
                tellHole(insets.getInsets(WindowInsetsCompat.Type.displayCutout()).top)
                view.setPadding(0, 0, 0, insets.getInsets(WindowInsetsCompat.Type.ime()).bottom)
                return@setOnApplyWindowInsetsListener WindowInsetsCompat.CONSUMED
            }
            tellHole(0)
            view.setPadding(covered.left, covered.top, covered.right, covered.bottom)
            WindowInsetsCompat.CONSUMED
        }
        ViewCompat.requestApplyInsets(around)
    }

    private fun tellHole(pixels: Int) {
        val high = pixels / shown.resources.displayMetrics.density
        page?.evaluateJavascript("document.documentElement.style.setProperty('--hole', '${high}px')", null)
    }

    private fun paint(colour: Int) {
        shown.findViewById<View>(android.R.id.content)?.setBackgroundColor(colour)
        val light = Color.red(colour) * 299 + Color.green(colour) * 587 + Color.blue(colour) * 114 > 128_000
        WindowCompat.getInsetsController(shown.window, shown.window.decorView).apply {
            isAppearanceLightStatusBars = light
            isAppearanceLightNavigationBars = light
        }
    }

    /** The interface's own colour round the page, and the clock dark or light on it. */
    @Command
    fun bars(invoke: Invoke) {
        val args = invoke.parseArgs(BarsArgs::class.java)
        activity.runOnUiThread {
            Color.rgb(args.red, args.green, args.blue).let { colour = it; paint(it) }
            invoke.resolve()
        }
    }

    private fun hideBars(on: Boolean) {
        val bars = WindowInsetsCompat.Type.systemBars()
        WindowCompat.getInsetsController(shown.window, shown.window.decorView).apply {
            // Swiped in from an edge they lie over the page for a moment and
            // go again; the page keeps its size, so no line of music moves.
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            if (on) hide(bars) else show(bars)
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            shown.window.attributes = shown.window.attributes.apply {
                layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
            }
        }
        shown.findViewById<View>(android.R.id.content)?.let { ViewCompat.requestApplyInsets(it) }
    }

    /** The whole screen for the page: no status bar and no navigation bar. */
    @Command
    fun whole(invoke: Invoke) {
        val args = invoke.parseArgs(WholeArgs::class.java)
        activity.runOnUiThread {
            whole = args.on
            hideBars(args.on)
            invoke.resolve()
        }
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
            shown.startActivity(Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, "application/vnd.android.package-archive")
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            })
            invoke.resolve()
        } catch (e: Exception) {
            invoke.reject(e.message ?: "Android could not open the installer.")
        }
    }
}
