package com.jarvis.phone

/** Where the books are kept: SharedPreferences on the phone, a map in the tests. */
interface Store {
    fun get(key: String): Double?
    /** Must be on the disk when this returns. */
    fun put(key: String, value: Double)
}

/** Tokens of one attempt, as the API counts them. */
data class Tokens(val input: Long, val written: Long, val read: Long, val output: Long)

class LimitReached : Exception("This month's limit is reached. It can be changed in the settings.")

/**
 * Keeps spending under a monthly limit. The most a call can cost is written down as
 * spent before the call, and corrected afterwards: if the app is killed or the line
 * breaks in between, the books err on the high side.
 */
class Budget(private val store: Store, private val month: () -> String) {
    var limit: Double
        get() = store.get("limit") ?: 10.0
        set(value) = store.put("limit", value.coerceIn(0.0, 1000.0))

    val spent get() = store.get("spent " + month()) ?: 0.0

    /** Returns what to call when the real cost is known. */
    @Synchronized
    fun hold(most: Double): (Double) -> Unit {
        val key = "spent " + month()
        if (spent + most > limit) throw LimitReached()
        store.put(key, spent + most)
        var open = true
        return { real ->
            synchronized(this) {
                if (open) store.put(key, maxOf(0.0, (store.get(key) ?: 0.0) - most + real))
                open = false
            }
        }
    }

    companion object {
        // dollars per million tokens: input, cache write, cache read, output
        // https://platform.claude.com/docs/en/about-claude/pricing (read 2026-12-26)
        private val prices = mapOf(
            "claude-opus-5-6" to doubleArrayOf(4.0, 5.0, .20, 20.0),
            "claude-opus-5-5" to doubleArrayOf(4.0, 5.0, .20, 20.0),
            "claude-opus-4-8" to doubleArrayOf(5.0, 6.25, .50, 25.0),
        )
        private val highest = doubleArrayOf(10.0, 12.5, 1.0, 50.0)      // for a model not listed
        const val PICTURE = 4784L           // the most tokens one picture can count for

        fun cost(model: String, t: Tokens): Double {
            val p = prices[model] ?: highest
            return (t.input * p[0] + t.written * p[1] + t.read * p[2] + t.output * p[3]) / 1e6
        }

        /** Text never has more tokens than bytes. A refusal may run it again on another model. */
        fun most(known: Long, newBytes: Long, pictures: Int, maxOut: Long): Double {
            val input = known + newBytes + pictures * PICTURE + 2000
            return cost("claude-opus-5-6", Tokens(0, input, 0, maxOut)) +
                cost("claude-opus-4-8", Tokens(0, input, 0, maxOut))
        }
    }
}
