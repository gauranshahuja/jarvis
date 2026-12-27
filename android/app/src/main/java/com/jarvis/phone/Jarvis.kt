package com.jarvis.phone

import android.app.Application
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Handler
import android.os.Looper
import com.anthropic.errors.AnthropicIoException
import com.anthropic.errors.AnthropicServiceException
import com.anthropic.errors.RateLimitException
import com.anthropic.errors.UnauthorizedException
import java.time.LocalDate
import java.time.ZoneOffset
import java.util.concurrent.CancellationException

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        Jarvis.start(this)
    }
}

/** The Stop button in the notification. */
class StopReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) = Jarvis.stop()
}

/** Takes one request at a time and works on it in the background. */
object Jarvis {
    data class Line(val who: String, val text: String)

    private lateinit var app: Context
    lateinit var vault: Vault
        private set
    lateinit var budget: Budget
        private set
    private val main = Handler(Looper.getMainLooper())

    val lines = ArrayList<Line>()               // only touched on the main thread
    var changed: (() -> Unit)? = null           // the open window
    var answered: ((String) -> Unit)? = null
    @Volatile var working = false
        private set
    @Volatile var stopped = false
        private set
    private var brain: Brain? = null            // goes on while the last answer is fresh
    private var ended = 0L

    fun start(context: Context) {
        app = context
        vault = Vault(context)
        budget = Budget(vault.books) { LocalDate.now(ZoneOffset.UTC).toString().take(7) }
        context.getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel("work", "While JARVIS works", NotificationManager.IMPORTANCE_LOW))
    }

    fun stop() {
        stopped = true
        Overlay.cancel()
    }

    /** The key was changed or removed. */
    fun forget() {
        brain = null
    }

    /** Called on the main thread. */
    fun request(text: String) {
        if (working || text.isBlank() || !vault.agreed) return
        working = true
        stopped = false
        say("You", text)
        Thread({
            val hands = Hands.current
            hands?.let { Overlay.showStop(it) }
            notification(true)
            val answer = try {
                work(text)
            } catch (e: Exception) {
                brain = null
                explain(e)
            }
            ended = System.currentTimeMillis()
            hands?.let { Overlay.hideStop(it) }
            notification(false)
            main.post {
                working = false
                say("JARVIS", answer)
                answered?.invoke(answer)
            }
        }, "jarvis").start()
    }

    private fun work(text: String): String {
        val fresh = System.currentTimeMillis() - ended < 5 * 60_000
        val mind = brain?.takeIf { it.open && !it.long && fresh } ?: run {
            brain?.close()
            Brain(vault.apiKey ?: return "I need your Claude API key first.", budget).also { brain = it }
        }
        return mind.ask(text, { stopped }) { args ->
            val hands = Hands.current ?: throw Refused("The user has not allowed JARVIS to use the phone yet. " +
                "They can switch it on in JARVIS's app.")
            val done = hands.act(args)
            if (args["action"] != "look") Thread.sleep(900)         // until the screen has settled
            hands.look().let { Look(it.picture, done + "\n" + it.text) }
        }
    }

    private fun explain(e: Throwable) = when (e) {
        is CancellationException -> "Stopped."
        is LimitReached -> e.message!!
        is UnauthorizedException -> "Anthropic does not accept the API key. Please check it in the settings."
        is RateLimitException -> "Claude is busy. Please try again in a minute."
        is AnthropicServiceException ->
            if ("credit balance" in e.message.orEmpty()) "Your Anthropic account has no credit left."
            else "Claude answered with an error (${e.statusCode()})."
        is AnthropicIoException -> "I can't reach Claude. Is the phone online?"
        else -> {
            android.util.Log.e("JARVIS", "request failed: ${e.javaClass.name}")     // no texts of the user in the log
            "Something went wrong (${e.javaClass.simpleName})."
        }
    }

    private fun say(who: String, text: String) {
        lines += Line(who, text)
        while (lines.size > 40) lines.removeAt(0)
        changed?.invoke()
    }

    private fun notification(on: Boolean) {
        val manager = app.getSystemService(NotificationManager::class.java)
        if (!on) return manager.cancel(1)
        val stop = PendingIntent.getBroadcast(app, 0, Intent(app, StopReceiver::class.java), PendingIntent.FLAG_IMMUTABLE)
        manager.notify(1, Notification.Builder(app, "work").setSmallIcon(R.drawable.reactor)
            .setContentTitle("JARVIS is working").setContentText("Press Stop to end it at once.").setOngoing(true)
            .addAction(Notification.Action.Builder(null, "Stop", stop).build()).build())
    }
}
