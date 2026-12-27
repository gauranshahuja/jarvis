package com.jarvis.phone

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.app.KeyguardManager
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Path
import android.graphics.Rect
import android.os.Bundle
import android.view.Display
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo
import java.io.ByteArrayOutputStream
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.math.max
import kotlin.math.roundToInt

/** What Claude gets to see: a picture (null when something secret is shown) and the controls. */
class Look(val picture: ByteArray?, val text: String)

/** Reads the screen and acts on it. Runs only while Jarvis works on a request; events are ignored. */
class Hands : AccessibilityService() {
    private var seen: Rect? = null      // the size of the screen in the last look

    override fun onServiceConnected() {
        current = this
        language()
    }

    override fun onConfigurationChanged(config: android.content.res.Configuration) = language()

    private fun language() { Rules.covered = resources.configuration.locales[0].language in listOf("en", "hi") }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) = Unit
    override fun onInterrupt() = Unit

    override fun onUnbind(intent: Intent?): Boolean {
        current = null
        Jarvis.stop()
        return super.onUnbind(intent)
    }

    // ----- reading ----------------------------------------------------------

    private fun size() = getSystemService(WindowManager::class.java).maximumWindowMetrics.bounds
    private fun scale(size: Rect) = max(1f, max(size.width(), size.height()) / LONG_EDGE)

    fun read(): Screen {
        if (getSystemService(KeyguardManager::class.java).isKeyguardLocked)
            throw Refused("The phone is locked. The user must unlock it.")
        return Screen(windows.sortedByDescending { it.layer }.map { w ->
            val root = w.root
            val app = root?.packageName?.toString().orEmpty()
            val kind = when {
                w.type == AccessibilityWindowInfo.TYPE_INPUT_METHOD -> Kind.KEYBOARD
                w.type == AccessibilityWindowInfo.TYPE_ACCESSIBILITY_OVERLAY || app == Rules.OWN -> Kind.OWN
                else -> Kind.APP
            }
            val at = Rect().also { w.getBoundsInScreen(it) }
            val found = ArrayList<Control?>()
            // with too many to read, none is known, so that every tap there asks
            val all = root == null || kind != Kind.APP || walk(root, found, 0) != null
            Window(box(at), kind, app, if (all) switches(found.filterNotNull()) else emptyList(), w.isFocused,
                root != null && all)
        })
    }

    /** A row with a switch in it is a switch. */
    private fun switches(all: List<Control>): List<Control> {
        val on = all.filter { it.switch }
        return if (on.isEmpty()) all else all.map { c ->
            if (c.clickable && !c.switch && on.any { c.box.around(it.box) }) c.copy(switch = true) else c
        }
    }

    private fun box(r: Rect) = Box(r.left, r.top, r.right, r.bottom)

    /** The texts in and under a node, or null when there is too much to read. */
    private fun walk(node: AccessibilityNodeInfo, found: ArrayList<Control?>, depth: Int, web: Boolean = false): List<String>? {
        if (found.size > 4000 || depth > 80) return null
        val place = found.size
        found.add(null)
        val type = node.className?.toString().orEmpty()
        val page = web || "WebView" in type         // a page can give its things any id, the app's own too
        val inside = ArrayList<String>()
        for (i in 0 until node.childCount) node.getChild(i)?.let { inside += walk(it, found, depth + 1, page) ?: return null }
        val field = node.isEditable || "EditText" in type
        val own = if (node.isPassword) emptyList() else listOfNotNull(
            node.text?.toString()?.takeUnless { node.isShowingHintText }, node.contentDescription?.toString())
            .map { it.trim() }.filter { it.isNotEmpty() }
        val clickable = node.isClickable || node.isLongClickable
        if (node.isVisibleToUser) {
            val id = node.viewIdResourceName.orEmpty()
            found[place] = Control(
                box(Rect().also { node.getBoundsInScreen(it) }), node.packageName?.toString().orEmpty(),
                (if (field) own else own + inside).distinct().joinToString(" / "), id.substringAfterLast('/'),
                node.hintText?.toString().orEmpty(), clickable, field, BUTTON.containsMatchIn(type),
                node.isPassword, node.isFocused, !page && id.startsWith("${node.packageName}:id/"), node.isCheckable,
                label = if (field) node.contentDescription?.toString().orEmpty() else "")
        }
        // what is inside a control that can be tapped belongs to that one only, and what is written in a field to the field
        return if (clickable || field || node.isPassword) emptyList() else own + inside
    }

    fun look(): Look {
        val screen = read()
        val size = size()
        val by = scale(size)
        seen = size
        val top = screen.windows.firstOrNull { it.kind != Kind.KEYBOARD && it.box.area > size.width().toLong() * size.height() / 2 }
        if (top?.kind == Kind.OWN) return Look(null, "JARVIS's own app is open. Open the app you need.")
        val list = screen.controls.filter { it.clickable && (it.full.isNotEmpty() || it.id.isNotEmpty()) }.take(90)
            .joinToString("\n") { c ->
                val (x, y) = c.box.middle
                "(${(x / by).roundToInt()}, ${(y / by).roundToInt()}) ${if (c.field) "field: " else ""}" +
                    Rules.shown(screen, c).replace('\n', ' ').take(160)
            }
        val texts = screen.controls.filter { !it.clickable && !it.field && it.full.isNotEmpty() }.map { it.full }
            .distinct().joinToString(" | ").replace('\n', ' ').take(3000)
        var secret = Rules.secretShown(screen)
        var picture = if (secret) null else picture(by)
        if (picture != null && Rules.secretShown(read())) {     // it appeared while the picture was taken
            secret = true
            picture = null
        }
        return Look(picture, "App: ${top?.app}\n" +
            (if (secret) "There may be something secret on the screen, so there is no picture.\n" else
                if (picture == null) "This app allows no pictures.\n" else "") +
            "Controls (middle, name):\n$list\nOther text: $texts")
    }

    private fun picture(by: Float, again: Boolean = true): ByteArray? {
        val done = CountDownLatch(1)
        var bytes: ByteArray? = null
        var soon = false
        takeScreenshot(Display.DEFAULT_DISPLAY, { it.run() }, object : TakeScreenshotCallback {
            override fun onSuccess(shot: ScreenshotResult) {
                try {
                    shot.hardwareBuffer.use { buffer ->
                        val hard = Bitmap.wrapHardwareBuffer(buffer, shot.colorSpace) ?: return
                        val soft = hard.copy(Bitmap.Config.ARGB_8888, false)
                        val small = Bitmap.createScaledBitmap(soft, (soft.width / by).roundToInt(),
                            (soft.height / by).roundToInt(), true)
                        bytes = ByteArrayOutputStream().also { small.compress(Bitmap.CompressFormat.JPEG, 78, it) }.toByteArray()
                    }
                } finally {
                    done.countDown()
                }
            }

            override fun onFailure(error: Int) {
                soon = error == ERROR_TAKE_SCREENSHOT_INTERVAL_TIME_SHORT
                done.countDown()
            }
        })
        done.await(6, TimeUnit.SECONDS)
        if (!soon || !again) return bytes
        Thread.sleep(1100)          // Android allows one picture a second
        return picture(by, false)
    }

    // ----- acting -----------------------------------------------------------

    /** Does one step. Asks the user first where the rules say so. */
    fun act(args: Map<*, *>): String {
        fun number(name: String) = (args[name] as? Number)?.toFloat() ?: throw Refused("$name is missing.")
        fun text() = args["text"] as? String ?: throw Refused("text is missing.")
        fun point(x: String, y: String): Pair<Int, Int> {
            val size = size()
            if (seen == null) throw Refused("Look first.")
            if (seen != size) throw Refused("The phone was turned. Look again.")
            val by = scale(size)
            val at = Pair((number(x) * by).roundToInt(), (number(y) * by).roundToInt())
            if (!size.contains(at.first, at.second)) throw Refused("That is outside the screen.")
            return at
        }
        return when (val action = args["action"]) {
            "look" -> "Here is the screen."
            "open_app" -> openApp(text())
            "tap", "hold" -> {
                val (x, y) = point("x", "y")
                agree { Rules.tap(it, x, y, action == "hold") }
                gesture(x, y, x, y, if (action == "hold") 900 else 60)
            }
            "swipe" -> {
                val (x, y) = point("x", "y")
                val (toX, toY) = point("to_x", "to_y")
                agree { Rules.swipe(it, x, y, toX, toY) }
                gesture(x, y, toX, toY, 350)
            }
            "type" -> type(text(), args["replace"] == true)
            "enter" -> {
                agree { Rules.enter(it) }
                if (!focused(Rules.type(read())).performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id))
                    throw Refused("This field has no Enter. Tap its button instead.")
                "Done."
            }
            "back", "home", "recent_apps" -> {
                read()
                performGlobalAction(when (action) {
                    "back" -> GLOBAL_ACTION_BACK
                    "home" -> GLOBAL_ACTION_HOME
                    else -> GLOBAL_ACTION_RECENTS
                })
                "Done."
            }
            else -> throw Refused("Unknown action.")
        }
    }

    /** Works out the question; after a yes, once more: the screen must still show the same. */
    private fun agree(question: (Screen) -> Ask?) {
        val ask = question(read())
        if (ask != null) {
            val app = appName(ask.app)
            repeat(ask.times) { round ->
                if (!Overlay.ask(this, Rules.question(ask, app), round > 0))
                    throw Refused("The user said no. Don't try another way; ask what they want instead.")
            }
            Thread.sleep(250)       // until the question is gone from the screen
            val now = question(read())
            if (now == null || !ask.same(now)) throw Refused("The screen changed meanwhile, so nothing was done. Look again.")
        }
        if (Jarvis.stopped) throw Refused("Stopped by the user.")
    }

    /** The very field that was checked, and no other. */
    private fun focused(field: Control): AccessibilityNodeInfo {
        val node = findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: throw Refused("No text field is active. Tap one first.")
        if (node.isPassword || node.packageName?.toString() == packageName) throw Refused("That field is not for me.")
        if (box(Rect().also { node.getBoundsInScreen(it) }) != field.box || node.packageName?.toString().orEmpty() != field.app)
            throw Refused("The screen is moving. Look again.")
        return node
    }

    private fun type(text: String, replace: Boolean): String {
        if (text.length > 4000) throw Refused("That text is too long.")
        val node = focused(Rules.type(read()))
        val before = if (replace || node.isShowingHintText) "" else node.text?.toString().orEmpty()
        val args = Bundle()
        args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, before + text)
        if (!node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) throw Refused("This field takes no text from me.")
        return "Typed."
    }

    private fun gesture(x: Int, y: Int, toX: Int, toY: Int, millis: Long): String {
        val path = Path().apply { moveTo(x.toFloat(), y.toFloat()); lineTo(toX.toFloat(), toY.toFloat()) }
        val done = CountDownLatch(1)
        var ok = false
        dispatchGesture(GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0, millis)).build(), object : GestureResultCallback() {
            override fun onCompleted(d: GestureDescription?) { ok = true; done.countDown() }
            override fun onCancelled(d: GestureDescription?) { done.countDown() }
        }, null)
        done.await(5, TimeUnit.SECONDS)
        return if (ok) "Done." else throw Refused("The touch was interrupted. Look again.")
    }

    private fun appName(app: String) = try {
        packageManager.getApplicationLabel(packageManager.getApplicationInfo(app, 0)).toString() + " ($app)"
    } catch (e: android.content.pm.PackageManager.NameNotFoundException) {
        app.ifEmpty { "an unknown app" }
    }

    private fun openApp(name: String): String {
        read()                      // not on a locked phone
        val apps = packageManager.queryIntentActivities(
            Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)
            .filter { it.activityInfo.packageName != packageName }
            .associate { it.loadLabel(packageManager).toString() to it.activityInfo.packageName }
        val wanted = name.trim()
        val label = apps.keys.firstOrNull { it.equals(wanted, true) }
            ?: apps.keys.filter { wanted.length > 2 && it.contains(wanted, true) }.minByOrNull { it.length }
            ?: throw Refused("No app is called $wanted. There are: " + apps.keys.sorted().joinToString().take(2000))
        val open = packageManager.getLaunchIntentForPackage(apps.getValue(label)) ?: throw Refused("$label can't be opened.")
        startActivity(open.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        return "Opened $label."
    }

    companion object {
        private const val LONG_EDGE = 1280f
        private val BUTTON = Regex("Button|Switch|Check|Toggle|Image|Chip|FloatingAction|SeekBar")
        @Volatile var current: Hands? = null
            private set
    }
}
