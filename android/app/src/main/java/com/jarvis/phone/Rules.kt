package com.jarvis.phone

import java.text.Normalizer

/*
 * What needs the user's yes. The same rules as jarvis/hands/android.py on the PC,
 * and nothing from Android in here, so that they can be tested without a phone.
 */

data class Box(val left: Int, val top: Int, val right: Int, val bottom: Int) {
    fun holds(x: Int, y: Int, slop: Int = 0) =
        x in left - slop until right + slop && y in top - slop until bottom + slop
    fun around(other: Box) = left <= other.left && top <= other.top && right >= other.right && bottom >= other.bottom
    val area get() = (right - left).toLong() * (bottom - top)
    val middle get() = Pair((left + right) / 2, (top + bottom) / 2)
}

/** One control on the screen. `full` is what Android calls it, with what is written inside it. */
data class Control(
    val box: Box, val app: String, val full: String = "", val id: String = "", val hint: String = "",
    val clickable: Boolean = false, val field: Boolean = false, val button: Boolean = false,
    val password: Boolean = false, val focused: Boolean = false,
    val ownId: Boolean = true,      // named by the app itself, not by a web page
    val switch: Boolean = false,    // can be on or off, or holds something that can
    val label: String = "",         // a field's name for screen readers, without what is written in it
)

enum class Kind { APP, KEYBOARD, OWN }

data class Window(val box: Box, val kind: Kind, val app: String, val controls: List<Control>, val focused: Boolean = true,
                  val readable: Boolean = true)

/** The windows from the topmost down. */
data class Screen(val windows: List<Window>) {
    val controls get() = windows.filter { it.kind == Kind.APP }.flatMap { it.controls }
    fun windowAt(x: Int, y: Int) = windows.firstOrNull { it.box.holds(x, y) }

    /** The control a tap there would reach. */
    fun at(x: Int, y: Int): Control? {
        val here = windowAt(x, y)?.controls.orEmpty().filter { it.box.holds(x, y) }
        return here.lastOrNull { it.clickable } ?: here.lastOrNull()
    }

    /** The text field that has the keyboard. */
    fun field() = windows.filter { it.kind == Kind.APP && it.focused }.flatMap { it.controls }
        .lastOrNull { it.focused }?.takeIf { it.field }
}

/** Exactly what the user is asked. A yes counts only while all of this stays the same. */
data class Ask(
    val what: String, val app: String, val name: String, val effect: String, val beside: String,
    val written: String, val around: String, val place: List<Int>, val box: Box?, val id: String,
) {
    /** Things that cost money or can't be undone are asked twice. */
    val times get() = if (effect == "gone" || effect == "money") 2 else 1

    /** A clock or "online" may change meanwhile; nothing at all where it is asked twice. */
    fun same(now: Ask) = this == now ||
        times == 1 && copy(around = Rules.settled(around)) == now.copy(around = Rules.settled(now.around))
}

class Refused(message: String) : Exception(message)

object Rules {
    const val OWN = "com.jarvis.phone"
    private const val ENDS = "(?:e?s|ed|ing)?(?![a-z])"

    private fun words(list: String) =
        Regex("(?<![a-z])(?:$list)$ENDS", setOf(RegexOption.IGNORE_CASE))

    private val gone = words(
        "delete|remove|erase|uninstall|bin|empty|archive|leave|exit group|turn off|reset|wipe|clear|discard|trash|" +
            "format|hatao|मिटाएं|हटाएं|हटाएँ")
    private val money = words(
        "pay|buy|purchase|checkout|order|withdraw|deposit|redeem|bid|invest|sell|transfer|subscribe|donate|recharge|" +
            "book|upi|भुगतान|पेमेंट")
    private val leaves = words(
        "send|submit|post|repost|share|publish|reply|forward|call|dial|record|install|update|allow|accept|agree|grant|" +
            "permit|confirm|continue|approve|authori[sz]e|answer|connect|pair|link|unlock|sign.?in|log.?in|sign.?up|" +
            "register|apply|follow|unfollow|request|invit|upload|start|activate|switch on|next|like|react|vote|comment|" +
            "swipe|slide|ok|yes|done|proceed|turn on|enable|disable|sign out|log out|block|report|join|invite|save|" +
            "भेजें|कॉल|अनुमति दें|ठीक है|हाँ|हां")
    private val price = Regex("[₹$€£¥]\\s?\\d|\\d\\s?[₹€]|(?<![a-z])(?:rs\\.?|inr|usd|eur)\\s?\\d", RegexOption.IGNORE_CASE)
    private val search = Regex("search|find|query", RegexOption.IGNORE_CASE)
    private val address = Regex("://|\\w\\.\\w|/|url", RegexOption.IGNORE_CASE)
    private val link = Regex("://|www\\.|(?<![\\w@])[\\w-]+\\.(?:com|org|net|in|io|co|app|me|info|xyz|link|ly|gl)(?!\\w)", RegexOption.IGNORE_CASE)
    private val slider = Regex("slide|swipe|slider", RegexOption.IGNORE_CASE)
    private val harmless = Regex(
        "(?:back|navigate up|go back|close|cancel|dismiss|no|no,? thanks|not now|later|skip|got it|home|search|menu|" +
            "open (?:navigation )?(?:menu|drawer)|more(?: options)?|show (?:more|less)|see (?:more|all)|expand|collapse|" +
            "all|chats|updates|status|communities|settings|profile|library|explore|shorts|play|pause|mute|unmute|" +
            "full ?screen|zoom (?:in|out)|refresh|scroll \\w+|previous|वापस|खोजें|बंद करें)(?:,? tab(?: \\d+ of \\d+)?)?",
        RegexOption.IGNORE_CASE)
    // harmless words that may still hand over what is written
    private val submits = Regex("(?:skip|got it|search|more|all|खोजें)(?![a-z]).*", RegexOption.IGNORE_CASE)
    private val secret = Regex(
        "(?<![a-z])(?:[mt]?pin|password|passwd|passcode|otp|cv[vc]2?|card (?:number|no)|expiry|expiration|" +
            "(?:verification|security|one.?time|login|sms|auth\\w*) code|\\d.?digit (?:code|pin|number)|" +
            "account (?:number|no)|aadhaa?r|ssn|पासवर्ड|पिन)(?![a-z])", RegexOption.IGNORE_CASE)
    // any letter but plain Latin and Devanagari may pass for another one
    private val lookalike = Regex("[\\p{L}\\p{M}&&[^A-Za-z\\u0900-\\u097F]]")
    private val readable = Regex("[A-Za-z\\u0900-\\u097F]")
    private val grants = Regex("packageinstaller|permissioncontroller|com\\.android\\.vending")

    /** Is the phone in a language whose words are listed here? Otherwise more is asked. */
    @Volatile var covered = true

    /** What a person would read: look-alike letters and invisible ones don't hide a word. */
    fun plain(text: String) = Normalizer.normalize(text, Normalizer.Form.NFKC).replace(Regex("[\\p{Cf}\\p{Cc}]"), "")

    /** cardNumber, card_number: the words in a name made for programs. */
    fun wordsOf(text: String) = plain(text).replace(Regex("(?<=[a-z])(?=[A-Z])|_"), " ")

    internal fun settled(text: String) =
        text.replace(Regex("(?<!\\d)\\d{1,2}:\\d{2}(?!\\d)(?:\\s?[ap]m)?|online|typing\\W*|" +
            "last seen(?: (?:today|yesterday|at|on|recently))*|\\s+", RegexOption.IGNORE_CASE), "")

    /** "gone", "money", "leaves" or "unknown" when a tap there needs a yes, else "". */
    fun effect(c: Control?): String {
        if (c == null) return "unknown"
        if (c.field) return if (c.clickable) "" else "unknown"      // it only gets the keyboard
        val name = plain(c.full).trim()
        val words = name + " / " + wordsOf(c.id)
        when {
            gone.containsMatchIn(words) -> return "gone"
            money.containsMatchIn(words) -> return "money"
            leaves.containsMatchIn(words) -> return "leaves"
            !c.clickable || name.isEmpty() -> return "unknown"
            price.containsMatchIn(words) -> return "money"
            link.containsMatchIn(name) -> return "leaves"
        }
        val known = name.split(" / ").all { harmless.matches(it) }
        if (grants.containsMatchIn(c.app) && !known && (c.button || !c.app.startsWith("com.android.vending"))) return "leaves"
        if (known && !c.switch) return ""
        return if (c.button || c.switch || !covered || lookalike.containsMatchIn(name) || !readable.containsMatchIn(name))
            "unknown" else ""
    }

    private fun window(screen: Screen, c: Control?) =
        screen.windows.firstOrNull { it.kind == Kind.APP && (c == null || c in it.controls) }?.controls.orEmpty()

    private fun ask(what: String, c: Control?, effect: String, screen: Screen, place: List<Int> = emptyList()) = Ask(
        what, c?.app ?: screen.windows.firstOrNull { it.kind == Kind.APP }?.app.orEmpty(),
        c?.full?.ifEmpty { c.id }.orEmpty(), effect,
        if (c == null) "" else window(screen, c)
            .filter { it != c && it.full.isNotEmpty() && !it.password && it.box.around(c.box) }
            .minByOrNull { it.box.area }?.full.orEmpty(),
        screen.controls.filter { it.field && it.full.isNotEmpty() && !it.password }.joinToString(" | ") { it.full },
        window(screen, c).filter { !it.field && it.full.isNotEmpty() && !it.password }
            .map { it.full }.let { all -> all.filterIndexed { i, text -> i < 4 || price.containsMatchIn(text) } }.joinToString(" | "),
        place, c?.box, c?.id.orEmpty())

    private fun ours(screen: Screen, x: Int, y: Int) {
        when (screen.windowAt(x, y)?.kind) {
            Kind.OWN -> throw Refused("That is JARVIS's own window. Only the user may use it.")
            Kind.KEYBOARD -> throw Refused("The keyboard is there. Use the action type, or go back to close it.")
            else -> Unit
        }
    }

    /** The question before a tap (or hold) at that place, or null when it may just happen. */
    fun tap(screen: Screen, x: Int, y: Int, hold: Boolean = false): Ask? {
        ours(screen, x, y)
        val c = screen.at(x, y)
        val effect = touched(screen, c)
        if (effect.isEmpty()) return null
        return ask(if (hold) "hold" else "tap", c, effect, screen,
            if (c == null || effect == "unknown") listOf(x, y) else emptyList())
    }

    private fun touched(screen: Screen, c: Control?) =
        effect(c).ifEmpty { if (c != null && !c.field && handsOver(screen, c)) "leaves" else "" }

    /** A row below a field that is being written in (an address, a recipient) may send that text off. */
    private fun handsOver(screen: Screen, c: Control): Boolean {
        val field = screen.field() ?: return false
        // a web page may call its button "Close"; only the app's own controls are believed
        val known = c.ownId && c.id.isNotEmpty() &&
            plain(c.full).trim().split(" / ").all { harmless.matches(it) && !submits.matches(it) }
        return field.full.isNotEmpty() && !known && !searches(field)
    }

    // the app's own search field; an address would carry text to a stranger
    private fun searches(field: Control) =
        field.ownId && search.containsMatchIn(field.id) && !address.containsMatchIn(field.full + field.id)

    fun swipe(screen: Screen, x: Int, y: Int, toX: Int, toY: Int): Ask? {
        val path = (0..8).map { Pair(x + (toX - x) * it / 8, y + (toY - y) * it / 8) }
        path.forEach { (a, b) -> ours(screen, a, b) }
        val c = screen.at(x, y)
        val wide = Math.abs(toX - x)
        val high = Math.abs(toY - y)
        // a swipe that hardly moves, or ends on the control where it began, is a tap; "slide to pay" is a button too
        val tap = wide + high < 80 || c != null && c.clickable && c.box.holds(toX, toY, 30)
        val slides = screen.controls.any { o ->
            path.any { (a, b) -> o.box.holds(a, b) } && slider.containsMatchIn(plain(o.full) + " " + o.id)
        }
        val aside = wide > high && c != null && c.clickable         // archives or deletes in lists
        if (c != null && !slides && !aside && !tap) return null
        val effect = touched(screen, c).ifEmpty { if (slides || aside) "leaves" else "" }
        return if (effect.isEmpty()) null else ask("swipe", c, effect, screen, listOf(x, y, toX, toY))
    }

    /** The field that may be written in. */
    fun type(screen: Screen): Control {
        val field = screen.field()
            ?: throw Refused("No text field is active, or it can't be read. Tap one first.")
        if (secretField(screen, field))
            throw Refused("That field is for a password, PIN, code or card. Ask the user to type it themselves.")
        return field
    }

    private fun secretField(screen: Screen, field: Control): Boolean {
        val near = screen.controls.filter {         // its label
            // a long text counts too, but not the tall box that holds half the screen
            !it.field && (it.full.length <= 40 || it.box.bottom - it.box.top <= 400) && it.box.top < field.box.bottom + 60 && it.box.bottom > field.box.top - 200
        }.map { it.full }
        val own = screen.controls.filter { it.focused || it == field }
        return own.any { it.password } ||
            secret.containsMatchIn(wordsOf((own.flatMap { listOf(it.hint, it.id, it.label) } + near).joinToString(" / ")))
    }

    /** Is something secret on the screen, or may it be? Then no picture of it leaves the phone. */
    fun secretShown(screen: Screen) = screen.windows.isEmpty() || screen.windows.any { it.kind == Kind.APP && !it.readable } ||
        screen.controls.any { it.password || it.field && secretField(screen, it) }

    /** What Claude is told about a control. */
    fun shown(screen: Screen, c: Control) =
        if (c.password || c.field && secretField(screen, c)) "(secret, not shown)" else c.full.ifEmpty { c.hint.ifEmpty { c.id } }

    fun enter(screen: Screen): Ask? {
        val field = type(screen)
        if (searches(field)) return null
        return ask("press Enter in", field, "leaves", screen)
    }

    /** The whole question. Nothing is cut, and nothing invisible can reorder it. */
    fun question(ask: Ask, appName: String): String {
        fun clean(s: String) = s.replace(Regex("[\\p{Cf}\\p{Cc}]"), " ")
        return buildString {
            append(ask.what.replaceFirstChar { it.uppercase() }).append(' ')
            append(if (ask.name.isEmpty()) "something without a name" else "“${clean(ask.name)}”")
            append(" in ").append(clean(appName)).append("?")
            if (ask.beside.isNotEmpty()) append("\n\nBeside it: ").append(clean(ask.beside))
            if (ask.written.isNotEmpty()) append("\n\nWritten there: ").append(clean(ask.written))
            if (ask.around.isNotEmpty()) append("\n\nOn the screen: ").append(clean(ask.around))
        }
    }
}
