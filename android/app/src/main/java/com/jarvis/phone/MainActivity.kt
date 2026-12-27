package com.jarvis.phone

import android.Manifest.permission.POST_NOTIFICATIONS
import android.Manifest.permission.RECORD_AUDIO
import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.util.Locale

private const val BLUE = "#4FD8FF"

/** The only screen: what he still needs, the button to talk, and what was said. */
class MainActivity : Activity() {
    private lateinit var cards: LinearLayout
    private lateinit var talk: LinearLayout
    private lateinit var status: TextView
    private lateinit var spent: TextView
    private lateinit var scroll: ScrollView
    private lateinit var reactor: Reactor
    private var ears: SpeechRecognizer? = null
    private var voice: TextToSpeech? = null
    private var listening = false

    private fun dp(n: Int) = (n * resources.displayMetrics.density).toInt()

    private fun label(text: String, size: Float = 16f, color: String = "#DCEBF5") = TextView(this).apply {
        this.text = text; textSize = size; setTextColor(Color.parseColor(color))
    }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        // the key is typed here, so no picture of this window, by whatever app
        window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)
        cards = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        talk = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        status = label("", 15f, BLUE).apply { gravity = Gravity.CENTER }
        spent = label("", 13f, "#7C93A5")
        reactor = Reactor(this).apply {
            contentDescription = "Talk to JARVIS"
            setOnClickListener { press() }
        }
        scroll = ScrollView(this).apply {
            addView(LinearLayout(this@MainActivity).apply {
                orientation = LinearLayout.VERTICAL
                addView(cards)
                addView(talk)
            })
        }
        val write = EditText(this).apply {
            hint = "Or write to JARVIS"
            setTextColor(Color.WHITE)
            setHintTextColor(Color.parseColor("#7C93A5"))
            isSingleLine = true
            imeOptions = EditorInfo.IME_ACTION_SEND
            setOnEditorActionListener { v, _, _ ->
                val said = v.text.toString()
                if (said.isNotBlank() && ready()) { v.text = ""; Jarvis.request(said) }
                true
            }
        }
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            fitsSystemWindows = true
            setPadding(dp(18), dp(10), dp(18), dp(10))
            addView(LinearLayout(context).apply {
                gravity = Gravity.CENTER_VERTICAL
                addView(label("J.A.R.V.I.S.", 20f, BLUE).apply { letterSpacing = .2f }, LinearLayout.LayoutParams(0, -2, 1f))
                addView(spent)
                addView(Button(context).apply { text = "Settings"; setOnClickListener { settings() } })
            })
            addView(scroll, LinearLayout.LayoutParams(-1, 0, 1f))
            addView(reactor, LinearLayout.LayoutParams(dp(170), dp(170)).apply { gravity = Gravity.CENTER_HORIZONTAL })
            addView(status, LinearLayout.LayoutParams(-1, -2))
            addView(write, LinearLayout.LayoutParams(-1, -2))
        })
        voice = TextToSpeech(this) { }
    }

    override fun onStart() {
        super.onStart()
        Jarvis.changed = { show() }
        Jarvis.answered = { speak(it) }
        show()
    }

    override fun onResume() {
        super.onResume()
        show()              // back from Android's settings
    }

    override fun onStop() {
        ears?.cancel()      // never listens unseen
        listening = false
        super.onStop()
    }

    override fun onDestroy() {
        if (isFinishing) { Jarvis.changed = null; Jarvis.answered = null }
        ears?.destroy()
        voice?.shutdown()
        super.onDestroy()
    }

    override fun onRequestPermissionsResult(code: Int, names: Array<String>, results: IntArray) = show()

    // ----- what he needs ----------------------------------------------------

    private fun has(permission: String) = checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED

    private fun ready(): Boolean {
        if (Jarvis.vault.agreed && Jarvis.vault.hasKey) return true
        scroll.scrollTo(0, 0)
        status.text = "Please finish the steps above first."
        return false
    }

    private fun card(title: String, text: String, action: String, press: () -> Unit) {
        cards.addView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(14), dp(16), dp(10))
            background = GradientDrawable().apply {
                setColor(Color.parseColor("#0C1A28")); cornerRadius = dp(14).toFloat(); setStroke(dp(1), Color.parseColor("#1F4A63"))
            }
            addView(label(title, 17f, BLUE))
            addView(label(text, 15f).apply { setPadding(0, dp(6), 0, dp(4)) })
            addView(Button(context).apply { this.text = action; setOnClickListener { press() } })
        }, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(10) })
    }

    private fun show() {
        val vault = Jarvis.vault
        cards.removeAllViews()
        if (!vault.agreed) card("Before you start",
            "JARVIS thinks with Claude, on Anthropic's computers. What you say to him goes there. While he works on the " +
                "phone, pictures and texts of the screen go there too, also what others wrote to you if it is on the screen. " +
                "Your voice is turned into text by this phone's own speech service, usually Google's.\n\nHe acts only on " +
                "what you ask, and asks you before he sends, calls, pays, deletes, installs or allows anything. He can still " +
                "make mistakes, so keep an eye on him. Stop ends it at once.", "I agree") { vault.agreed = true; show() }
        else {
            if (!vault.hasKey) card("Your Claude API key",
                "From platform.claude.com. It is kept encrypted on this phone and is only sent to Anthropic. Every request " +
                    "costs money on that account; he stops at ${money(Jarvis.budget.limit)} a month, which you can change.",
                "Enter the key") { askKey() }
            if (!has(RECORD_AUDIO)) card("Microphone",
                "To hear you after you press the round button. He never listens on his own.", "Allow") { permit(RECORD_AUDIO) }
            if (Build.VERSION.SDK_INT >= 33 && !has(POST_NOTIFICATIONS)) card("Notifications",
                "To show that he is working, with a Stop button.", "Allow") { permit(POST_NOTIFICATIONS) }
            if (Hands.current == null) card("Use this phone for you",
                "The most powerful one: Android calls it accessibility. With it he can read whatever is on the screen, tap, " +
                    "swipe, type and open apps, in every app. He uses it only while he works on a request. Without it you can " +
                    "still talk to him.\n\nOn the next screen open JARVIS and switch it on. If Android says the setting is " +
                    "restricted: open the app info below, press the three dots, choose “Allow restricted settings”, then come back.",
                "Open the switch") { startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)) }
            if (Hands.current == null && Build.VERSION.SDK_INT >= 33) cards.addView(Button(this).apply {
                text = "App info"
                setOnClickListener { appInfo() }
            })
        }
        talk.removeAllViews()
        for (line in Jarvis.lines) talk.addView(label(line.text, 17f, if (line.who == "You") "#9FB6C6" else "#FFFFFF").apply {
            gravity = if (line.who == "You") Gravity.END else Gravity.START
            setPadding(0, dp(6), 0, dp(6))
            setTextIsSelectable(true)
        })
        if (Jarvis.lines.isNotEmpty() && cards.childCount == 0) scroll.post { scroll.fullScroll(View.FOCUS_DOWN) }
        spent.text = "${money(Jarvis.budget.spent)} of ${money(Jarvis.budget.limit)}  "
        status.text = when {
            Jarvis.working -> "Working. Press to stop."
            listening -> "Listening"
            else -> "Press to talk"
        }
        reactor.busy = Jarvis.working || listening
    }

    private fun money(usd: Double) = String.format(Locale.US, "$%.2f", usd)

    private fun appInfo() = startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName")))

    private fun permit(permission: String) {
        val asked = getPreferences(Context.MODE_PRIVATE)
        // after two refusals Android no longer asks: only its settings can change it
        if (asked.getBoolean(permission, false) && !shouldShowRequestPermissionRationale(permission)) return appInfo()
        asked.edit().putBoolean(permission, true).apply()
        requestPermissions(arrayOf(permission), 1)
    }

    private fun askKey() {
        val field = EditText(this).apply {
            hint = "sk-ant-…"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO
        }
        AlertDialog.Builder(this).setTitle("Claude API key").setView(field)
            .setPositiveButton("Save") { _, _ ->
                val key = field.text.toString().trim()
                if (key.startsWith("sk-ant-") && key.none { it.isWhitespace() }) {
                    Jarvis.vault.apiKey = key
                    Jarvis.forget()
                    show()
                } else status.text = "That does not look like a Claude API key."
            }.setNegativeButton("Cancel", null).show().window?.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
    }

    private fun settings() {
        val vault = Jarvis.vault
        val hindi = vault.language == "hi-IN"
        AlertDialog.Builder(this).setTitle("Settings").setItems(arrayOf(
            "Monthly limit: ${money(Jarvis.budget.limit)}",
            "I speak: " + if (hindi) "Hindi (press for English)" else "English (press for Hindi)",
            if (vault.hasKey) "Change the API key" else "Enter the API key", "Remove the API key")) { _, which ->
            when (which) {
                0 -> askLimit()
                1 -> vault.language = if (hindi) "en-IN" else "hi-IN"
                2 -> askKey()
                3 -> { vault.apiKey = null; Jarvis.forget(); show() }
            }
        }.show()
    }

    private fun askLimit() {
        val field = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_NUMBER or InputType.TYPE_NUMBER_FLAG_DECIMAL
            setText(Jarvis.budget.limit.toString())
        }
        AlertDialog.Builder(this).setTitle("Dollars a month, at most").setView(field)
            .setPositiveButton("Save") { _, _ ->
                field.text.toString().toDoubleOrNull()?.let { Jarvis.budget.limit = it }
                show()
            }.setNegativeButton("Cancel", null).show()
    }

    // ----- voice ------------------------------------------------------------

    private fun press() {
        when {
            Jarvis.working -> Jarvis.stop()
            listening -> ears?.stopListening()
            !ready() -> Unit
            !has(RECORD_AUDIO) -> permit(RECORD_AUDIO)
            !SpeechRecognizer.isRecognitionAvailable(this) -> status.text = "This phone has no speech service. Please write."
            else -> listen()
        }
    }

    private fun listen() {
        voice?.stop()
        val listener = object : RecognitionListener {
            override fun onResults(results: Bundle) = end(results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                ?.firstOrNull())
            override fun onError(error: Int) = end(null, if (error == SpeechRecognizer.ERROR_NETWORK) "No network." else
                "I did not catch that. Press and try again.")
            override fun onPartialResults(part: Bundle) {
                part.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.let { status.text = it }
            }
            override fun onReadyForSpeech(params: Bundle?) = Unit
            override fun onBeginningOfSpeech() = Unit
            override fun onRmsChanged(rms: Float) = Unit
            override fun onBufferReceived(buffer: ByteArray?) = Unit
            override fun onEndOfSpeech() = Unit
            override fun onEvent(type: Int, params: Bundle?) = Unit
        }
        ears = (ears ?: SpeechRecognizer.createSpeechRecognizer(this)).apply {
            setRecognitionListener(listener)
            startListening(Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE, Jarvis.vault.language)
                .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true))
        }
        listening = true
        show()
    }

    private fun end(said: String?, trouble: String = "I did not catch that. Press and try again.") {
        listening = false
        if (!said.isNullOrBlank()) Jarvis.request(said)
        show()
        if (said.isNullOrBlank()) status.text = trouble
    }

    private fun speak(text: String) {
        voice?.language = Locale.forLanguageTag(Jarvis.vault.language)
        voice?.speak(text.take(TextToSpeech.getMaxSpeechInputLength()), TextToSpeech.QUEUE_FLUSH, null, "answer")
    }
}

/** The arc reactor: the button to talk. */
class Reactor(context: Context) : View(context) {
    private val pen = Paint(Paint.ANTI_ALIAS_FLAG)
    private var turn = 0f
    var busy = false
        set(value) { field = value; invalidate() }

    override fun onDraw(canvas: Canvas) {
        val r = minOf(width, height) / 2f
        val x = width / 2f
        val y = height / 2f
        fun ring(size: Float, thick: Float, alpha: Int, parts: Int, gap: Float, from: Float) {
            pen.style = Paint.Style.STROKE
            pen.color = Color.parseColor(BLUE)
            pen.alpha = alpha
            pen.strokeWidth = r * thick
            val at = RectF(x - r * size, y - r * size, x + r * size, y + r * size)
            for (i in 0 until parts) canvas.drawArc(at, from + i * 360f / parts, 360f / parts - gap, false, pen)
        }
        ring(.92f, .012f, 120, 1, 0f, 0f)
        ring(.82f, .05f, 170, 3, 40f, turn)
        ring(.66f, .11f, 90, 12, 9f, -turn / 2)
        ring(.48f, .02f, 230, 2, 30f, -turn * 1.5f)
        pen.style = Paint.Style.FILL
        for ((size, alpha) in listOf(.40f to 40, .32f to 90, .22f to 255)) {
            pen.color = Color.parseColor(if (alpha == 255) "#D8F7FF" else BLUE)
            pen.alpha = alpha
            canvas.drawCircle(x, y, r * size, pen)
        }
        if (busy) {
            turn = (turn + 3f) % 720f
            postInvalidateOnAnimation()
        }
    }
}
