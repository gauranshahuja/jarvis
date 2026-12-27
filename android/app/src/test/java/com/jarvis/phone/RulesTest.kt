package com.jarvis.phone

import org.junit.Assert.*
import org.junit.Test

class RulesTest {
    private val app = "com.whatsapp"

    private fun c(name: String = "", box: Box = Box(0, 0, 100, 400), clickable: Boolean = true, field: Boolean = false,
                  button: Boolean = false, id: String = "", hint: String = "", password: Boolean = false,
                  focused: Boolean = false, ownId: Boolean = true, app: String = this.app) =
        Control(box, app, name, id, hint, clickable, field, button, password, focused, ownId)

    private fun screen(vararg c: Control, kind: Kind = Kind.APP) =
        Screen(listOf(Window(Box(0, 0, 1000, 2000), kind, app, c.toList())))

    private fun refused(what: () -> Unit) {
        try { what() } catch (e: Refused) { return }
        fail("not refused")
    }

    @Test fun whatNeedsAYes() {
        for ((name, effect) in mapOf("Send" to "leaves", "Delete chat" to "gone", "Pay ₹500" to "money",
                "Allow" to "leaves", "Calls" to "leaves", "भेजें" to "leaves", "हटाएं" to "gone",
                "Chats" to "", "Rahul" to "", "Payal" to "", "送信" to "unknown", "" to "unknown"))
            assertEquals(name, effect, Rules.effect(c(name)))
        assertEquals("unknown", Rules.effect(null))
        assertEquals("unknown", Rules.effect(c("Rahul", clickable = false)))
        assertEquals("leaves", Rules.effect(c(id = "btn_send")))
        assertEquals("gone", Rules.effect(c(id = "deleteAll")))
    }

    @Test fun buttonsAskUnlessKnown() {
        for (name in listOf("Enviar", "Go", "Chats now")) assertEquals("unknown", Rules.effect(c(name, button = true)))
        assertEquals("money", Rules.effect(c("Get it for ₹499", button = true)))
        for (name in listOf("Back", "Not now", "Home, tab 1 of 5")) assertEquals("", Rules.effect(c(name, button = true)))
    }

    @Test fun rowsWithAPriceOrALinkAsk() {
        assertEquals("money", Rules.effect(c("Order again ₹499".removePrefix("Order again "))))
        assertEquals("money", Rules.effect(c("Netflix / Rs. 199")))
        for (name in listOf("evil.com/?q=1", "https://x.example", "www.x.example")) assertEquals("leaves", Rules.effect(c(name)))
        assertEquals("", Rules.effect(c("Rahul / 10.30")))
    }

    @Test fun rowsThatTakeTheWrittenTextAsk() {
        val row = c("cats and dogs", Box(0, 500, 100, 600))
        val f = { text: String, id: String, own: Boolean -> screen(row, c(text, Box(0, 0, 100, 90), field = true,
            focused = true, id = id, ownId = own)) }
        assertNotNull(Rules.tap(f("cats", "url_bar", true), 5, 550))
        assertNotNull(Rules.tap(f("cats", "search_src", false), 5, 550))
        assertNull(Rules.tap(f("cats", "search_src", true), 5, 550))
        assertNull(Rules.tap(f("", "entry", true), 5, 550))
        val behind = Screen(f("cats", "url_bar", true).windows.map { it.copy(focused = false) })
        refused { Rules.type(behind) }
    }

    @Test fun aHarmlessNameDoesNotHandOverWhatIsWritten() {
        val f = { name: String, id: String, own: Boolean -> screen(
            c("my address", Box(0, 0, 100, 90), field = true, focused = true, id = "entry"),
            c(name, Box(0, 500, 100, 600), id = id, ownId = own)) }
        assertEquals("leaves", Rules.tap(f("Close", "x", false), 5, 550)!!.effect)
        assertEquals("leaves", Rules.tap(f("Close", "", true), 5, 550)!!.effect)
        assertEquals("leaves", Rules.tap(f("Search", "go", true), 5, 550)!!.effect)
        assertNull(Rules.tap(f("Back", "up", true), 5, 550))
    }

    @Test fun secretFieldsAreKnownByEveryName() {
        val field = c("481516", Box(0, 300, 1000, 400), field = true, focused = true)
        val label = "Enter the 6-digit verification code we have just sent to your phone"
        assertTrue(Rules.secretShown(screen(field.copy(label = "One-time code"))))
        assertTrue(Rules.secretShown(screen(c(label, Box(0, 200, 1000, 280), clickable = false), field)))
        assertFalse(Rules.secretShown(screen(c(label, Box(0, 0, 1000, 2000), clickable = false), field)))
        refused { Rules.type(screen(field.copy(label = "One-time code"))) }
    }

    @Test fun wordsCannotBeHidden() {
        assertEquals("gone", Rules.effect(c("Del\u200bete")))
        assertEquals("leaves", Rules.effect(c("Ｓｅｎｄ")))
        val text = Rules.question(Rules.tap(screen(c("Send \u202Eto mum" + "x".repeat(500) + "END")), 5, 5)!!, "WhatsApp")
        assertFalse(text.contains('\u202E'))
        assertTrue(text.contains("END"))
    }

    @Test fun permissionsAndInstallsAsk() {
        for (app in listOf("com.google.android.permissioncontroller", "com.google.android.packageinstaller"))
            assertEquals("leaves", Rules.effect(c("While using the app", app = app)))
        assertEquals("", Rules.effect(c("Cancel", button = true, app = "com.google.android.packageinstaller")))
    }

    @Test fun moneyAndDeletingAskTwice() {
        assertEquals(2, Rules.tap(screen(c("Pay")), 5, 5)!!.times)
        assertEquals(2, Rules.tap(screen(c("Delete")), 5, 5)!!.times)
        assertEquals(1, Rules.tap(screen(c("Send")), 5, 5)!!.times)
        assertNull(Rules.tap(screen(c("Chats")), 5, 5))
    }

    @Test fun ownWindowsAndTheKeyboardAreOffLimits() {
        refused { Rules.tap(screen(c("Yes"), kind = Kind.OWN), 5, 5) }
        refused { Rules.tap(screen(c("a"), kind = Kind.KEYBOARD), 5, 5) }
        val question = Window(Box(0, 1000, 1000, 2000), Kind.OWN, Rules.OWN, emptyList())
        val both = Screen(listOf(question) + screen(c("Chats", Box(0, 0, 1000, 2000))).windows)
        assertNull(Rules.tap(both, 5, 5))
        refused { Rules.tap(both, 5, 1500) }
        refused { Rules.swipe(both, 5, 100, 5, 1900) }
    }

    @Test fun aYesIsForExactlyThat() {
        fun row(what: String, top: Int) = arrayOf(c(what, Box(0, top, 200, top + 50), clickable = false),
            c("Remove", Box(100, top, 200, top + 50)))
        val list = screen(*row("Milk", 0), *row("Passport", 100))
        val milk = Rules.tap(list, 150, 10)!!
        assertEquals("Milk", milk.beside)
        assertFalse(milk.same(Rules.tap(list, 150, 110)!!))
        assertTrue(milk.same(Rules.tap(list, 160, 20)!!))
        val send = { text: String, state: String -> Rules.tap(screen(c("Mum $state", Box(0, 500, 100, 600)),
            c(text, Box(0, 600, 100, 700), field = true), c("Send")), 5, 5)!! }
        assertTrue(send("hi", "online").same(send("hi", "last seen 10:42")))
        assertFalse(send("hi", "online").same(send("bye", "online")))
        assertFalse(milk.same(milk.copy(app = "com.evil")))
    }

    @Test fun aYesForMoneyKeepsTheAmount() {
        val pay = { around: String, name: String -> Rules.tap(screen(c("a"), c("b"), c("c"), c("d"),
            c(around, Box(0, 500, 100, 600), clickable = false), c(name)), 5, 5)!! }
        assertTrue(pay("Total ₹99", "Pay").around.contains("₹99"))
        assertFalse(pay("Total ₹99", "Pay").same(pay("Total ₹9999", "Pay")))
        assertFalse(pay("Total ₹99", "Send").same(pay("Total ₹9999", "Send")))
    }

    @Test fun switchesAndLookalikesAsk() {
        assertEquals("unknown", Rules.effect(c("Wi-Fi").copy(switch = true)))
        assertEquals("unknown", Rules.effect(c("D\u0435l\u0435te")))         // Cyrillic е
        assertEquals("unknown", Rules.effect(c("De\u0142ete")))
        assertEquals("", Rules.effect(c("राहुल 😀")))
        assertEquals("unknown", Rules.effect(c("\u1D05\u1D07ʟᴇᴛᴇ now")))
        Rules.covered = false
        try {
            assertEquals("unknown", Rules.effect(c("Supprimer")))
            assertEquals("", Rules.effect(c("Home")))
        } finally { Rules.covered = true }
    }

    @Test fun aSwipeOnOneControlIsATap() {
        val rows = screen(c("cats", Box(0, 0, 1000, 90), field = true, focused = true, id = "url_bar"),
            c("Send", Box(0, 100, 1000, 300)), c("dogs", Box(0, 400, 1000, 600)), c("Rahul", Box(0, 700, 1000, 900)))
        assertEquals("leaves", Rules.swipe(rows, 500, 110, 500, 290)!!.effect)
        assertEquals("leaves", Rules.swipe(rows, 500, 410, 500, 590)!!.effect)     // hands over what is written
        assertNull(Rules.swipe(rows, 500, 800, 500, 200))
    }

    @Test fun noPictureWhenNoWindowIsKnown() {
        assertTrue(Rules.secretShown(Screen(emptyList())))
        assertFalse(Rules.secretShown(screen(c("Chats"))))
    }

    @Test fun swipes() {
        val list = screen(c("Rahul", Box(0, 1400, 1000, 1600)), c("Mum", Box(0, 400, 1000, 600)))
        assertNull(Rules.swipe(list, 500, 1500, 500, 300))
        assertNotNull(Rules.swipe(list, 100, 500, 900, 500))
        assertNotNull(Rules.swipe(screen(c("Send", Box(0, 0, 1000, 2000))), 500, 500, 500, 510))
        assertNotNull(Rules.swipe(screen(), 500, 1500, 500, 300))
        assertEquals("money", Rules.swipe(screen(c("Slide to pay", Box(0, 0, 1000, 2000))), 100, 500, 100, 900)!!.effect)
    }

    @Test fun secretsAreNeverTyped() {
        val f = { hint: String, id: String, pw: Boolean ->
            c("", Box(0, 100, 100, 200), field = true, focused = true, hint = hint, id = id, password = pw) }
        for (field in listOf(f("", "", true), f("Enter OTP", "", false), f("", "cardNumber", false),
                f("6-digit code", "", false), f("UPI PIN", "", false))) {
            refused { Rules.type(screen(field)) }
            assertTrue(Rules.secretShown(screen(field)))
        }
        refused { Rules.type(screen(c("Enter MPIN", Box(0, 0, 100, 90), clickable = false), f("", "", false))) }
        refused { Rules.type(screen(c("Chats", focused = true))) }
        refused { Rules.type(screen()) }
        assertEquals("Message", Rules.type(screen(f("Message", "entry", false))).hint)
        assertFalse(Rules.secretShown(screen(f("Message", "entry", false))))
    }

    @Test fun secretsAreNotShown() {
        val code = c("481516", field = true, hint = "Enter OTP")
        assertFalse("481516" in Rules.shown(screen(code), code))
        val text = c("hello", field = true, hint = "Message")
        assertEquals("hello", Rules.shown(screen(text), text))
        assertTrue(Rules.secretShown(Screen(screen(text).windows.map { it.copy(readable = false) })))
    }

    @Test fun enterSends() {
        val f = { text: String, id: String, own: Boolean -> screen(c(text, field = true, focused = true, id = id, ownId = own)) }
        assertNull(Rules.enter(f("cats", "search_src", true)))
        assertNotNull(Rules.enter(f("cats", "search_src", false)))
        assertNotNull(Rules.enter(f("evil.example/?q=1", "search_src", true)))
        assertNotNull(Rules.enter(f("cats", "url_bar_search", true)))
        assertNotNull(Rules.enter(f("hi mum", "entry", true)))
    }
}

class BudgetTest {
    private class Memory : Store {
        val map = HashMap<String, Double>()
        override fun get(key: String) = map[key]
        override fun put(key: String, value: Double) { map[key] = value }
    }

    @Test fun staysUnderTheLimit() {
        val b = Budget(Memory()) { "2026-12" }
        assertEquals(10.0, b.limit, 0.0)
        val settle = b.hold(6.0)
        assertEquals(6.0, b.spent, 1e-9)        // counted before the call, in case we are killed
        try { b.hold(5.0); fail() } catch (e: LimitReached) { }
        settle(1.0)
        settle(0.0)                             // only once
        assertEquals(1.0, b.spent, 1e-9)
        b.hold(9.0)
    }

    @Test fun aNewMonthStartsAtZero() {
        var month = "2026-12"
        val b = Budget(Memory()) { month }
        val settle = b.hold(9.0)
        month = "2027-01"
        assertEquals(0.0, b.spent, 0.0)
        settle(2.0)                             // belongs to the old month
        assertEquals(0.0, b.spent, 0.0)
        month = "2026-12"
        assertEquals(2.0, b.spent, 1e-9)
    }

    @Test fun prices() {
        assertEquals(4.0, Budget.cost("claude-opus-5-6", Tokens(1_000_000, 0, 0, 0)), 1e-9)
        assertEquals(50.0, Budget.cost("something-new", Tokens(0, 0, 0, 1_000_000)), 1e-9)
        assertTrue(Budget.most(0, 100, 1, 1000) >
            Budget.cost("claude-opus-5-6", Tokens(100 + Budget.PICTURE, 0, 0, 1000)))
    }
}
