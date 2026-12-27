package com.jarvis.phone

import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** What lies over other apps: the Stop button while he works, and the questions. */
object Overlay {
    private val main = Handler(Looper.getMainLooper())
    private var stop: View? = null
    @Volatile private var waiting: CountDownLatch? = null

    private fun params(width: Int, height: Int, gravity: Int, flags: Int) = WindowManager.LayoutParams(width, height,
        WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY, flags, PixelFormat.TRANSLUCENT).apply { this.gravity = gravity }

    private fun panel(color: Int, radius: Float) = GradientDrawable().apply {
        setColor(color); cornerRadius = radius; setStroke(3, Color.parseColor("#4FD8FF"))
    }

    fun showStop(hands: Hands) = main.post {
        hideStopNow(hands)
        val pad = (12 * hands.resources.displayMetrics.density).toInt()
        val pill = TextView(hands).apply {
            text = "JARVIS is working  ■ Stop"
            setTextColor(Color.WHITE)
            setPadding(pad, pad / 2, pad, pad / 2)
            background = panel(Color.parseColor("#E0102030"), 60f)
            setOnClickListener { Jarvis.stop() }
        }
        val at = params(-2, -2, Gravity.TOP or Gravity.CENTER_HORIZONTAL, WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE)
        at.y = pad / 2
        runCatching { hands.getSystemService(WindowManager::class.java).addView(pill, at); stop = pill }
    }

    fun hideStop(hands: Hands) = main.post { hideStopNow(hands) }

    private fun hideStopNow(hands: Hands) {
        stop?.let { runCatching { hands.getSystemService(WindowManager::class.java).removeView(it) } }
        stop = null
    }

    /** Lets a waiting question go: the answer is no. */
    fun cancel() = waiting?.countDown()

    /** Shows the whole question and waits for the finger of the user. No answer in a minute is a no. */
    fun ask(hands: Hands, question: String, again: Boolean): Boolean {
        val done = CountDownLatch(1)
        var yes = false
        var box: View? = null
        waiting = done
        if (Jarvis.stopped) return false
        val windows = hands.getSystemService(WindowManager::class.java)
        main.post {
            val pad = (18 * hands.resources.displayMetrics.density).toInt()
            fun button(label: String, answer: Boolean) = Button(hands).apply {
                text = label
                // not through something another app has laid over it, and not by a tap meant for that app
                filterTouchesWhenObscured = true
                isEnabled = !answer
                if (answer) main.postDelayed({ isEnabled = true }, 900)
                setOnClickListener { yes = answer; done.countDown() }
            }
            val view = LinearLayout(hands).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(pad, pad, pad, pad)
                background = panel(Color.parseColor("#F8081420"), 40f)
                addView(TextView(hands).apply {
                    text = if (again) "Really? This can't be undone, or costs money." else "JARVIS asks"
                    textSize = 18f
                    setTextColor(Color.parseColor(if (again) "#FFB04F" else "#4FD8FF"))
                })
                addView(ScrollView(hands).apply {
                    addView(TextView(hands).apply {
                        text = question; textSize = 16f; setTextColor(Color.WHITE); setPadding(0, pad / 2, 0, pad / 2)
                    })
                }, LinearLayout.LayoutParams(-1, 0, 1f))
                addView(LinearLayout(hands).apply {
                    addView(button("No", false), LinearLayout.LayoutParams(0, -2, 1f))
                    addView(button(if (again) "Yes, really" else "Yes", true), LinearLayout.LayoutParams(0, -2, 1f))
                })
            }
            val height = hands.resources.displayMetrics.heightPixels / 2
            try {
                windows.addView(view, params(-1, height, Gravity.BOTTOM, WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE))
                box = view
            } catch (e: RuntimeException) {
                done.countDown()
            }
        }
        val answered = done.await(60, TimeUnit.SECONDS)
        waiting = null
        val gone = CountDownLatch(1)
        main.post { box?.let { runCatching { windows.removeViewImmediate(it) } }; gone.countDown() }
        gone.await(2, TimeUnit.SECONDS)
        return answered && yes && !Jarvis.stopped
    }
}
