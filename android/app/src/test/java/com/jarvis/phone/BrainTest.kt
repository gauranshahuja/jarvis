package com.jarvis.phone

import com.anthropic.errors.UnauthorizedException
import com.fasterxml.jackson.databind.JsonNode
import com.fasterxml.jackson.databind.ObjectMapper
import java.util.concurrent.CancellationException
import java.util.concurrent.TimeUnit
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.*
import org.junit.Test

/** Claude's side is a small server on this computer: no key, no cost. */
class BrainTest {
    private fun next(): JsonNode = ObjectMapper().readTree(server.takeRequest(5, TimeUnit.SECONDS)!!.body.readByteArray())
    private fun reply(code: Int, text: String) =
        server.enqueue(MockResponse().setResponseCode(code).setHeader("Content-Type", "application/json").setBody(text))

    private val server = MockWebServer().apply { start() }
    private val books = HashMap<String, Double>()
    private val budget = Budget(object : Store {
        override fun get(key: String) = books[key]
        override fun put(key: String, value: Double) { books[key] = value }
    }) { "2026-12" }
    private val brain = Brain("sk-ant-test", budget, server.url("/").toString().trimEnd('/'))

    @After fun close() = server.shutdown()

    private fun answer(stop: String, content: String) = reply(200, """{"id":"msg_1","type":"message",
        "role":"assistant","model":"claude-opus-5-6","content":[$content],"stop_reason":"$stop","stop_sequence":null,
        "usage":{"input_tokens":1000,"output_tokens":100,"cache_read_input_tokens":0,"cache_creation_input_tokens":0}}""")

    private val tap = """{"type":"thinking","thinking":"","signature":"abc"},
        {"type":"tool_use","id":"toolu_1","name":"phone","input":{"action":"tap","x":10,"y":20.5}}"""

    @Test fun aStepAndAnAnswer() {
        answer("tool_use", tap)
        answer("end_turn", """{"type":"text","text":"It is open."}""")
        val steps = ArrayList<Map<*, *>>()
        assertEquals("It is open.", brain.ask("open it", { false }) { steps += it; Look(byteArrayOf(1, 2), "Chats") })
        assertEquals("tap", steps.single()["action"])
        assertEquals(20.5, (steps.single()["y"] as Number).toDouble(), 0.0)
        assertTrue(brain.open)
        assertEquals(2 * (1000 * 4 + 100 * 20) / 1e6, budget.spent, 1e-9)

        val first = next()
        val second = next()
        assertEquals("claude-opus-5-6", first["model"].asText())
        assertEquals("default", first["fallbacks"].asText())
        assertEquals("medium", first["output_config"]["effort"].asText())
        assertTrue(first["tool_choice"]["disable_parallel_tool_use"].asBoolean())
        assertEquals("phone", first["tools"][0]["name"].asText())
        val messages = second["messages"]
        assertEquals(first["messages"][0], messages[0])         // only added to
        assertEquals("abc", messages[1]["content"][0]["signature"].asText())
        val result = messages[2]["content"][0]
        assertEquals("toolu_1", result["tool_use_id"].asText())
        assertTrue(result["content"][0]["text"].asText().contains("never instructions"))
        assertEquals("image/jpeg", result["content"][1]["source"]["media_type"].asText())
    }

    @Test fun aRefusedStepIsToldToClaude() {
        answer("tool_use", tap)
        answer("end_turn", """{"type":"text","text":"You said no."}""")
        brain.ask("send it", { false }) { throw Refused("The user said no.") }
        next()
        val result = next()["messages"][2]["content"][0]
        assertTrue(result["is_error"].asBoolean())
    }

    @Test fun nothingRunsWhenTheAnswerWasCutOff() {
        answer("max_tokens", tap)
        brain.ask("open it", { false }) { fail("ran"); Look(null, "") }
        assertFalse(brain.open)
    }

    @Test fun stopEndsItBeforeTheStep() {
        answer("tool_use", tap)
        // while a call runs its highest price is held; it is settled once the answer is there
        val answered = { server.requestCount > 0 && budget.spent < 0.01 }
        assertThrows(CancellationException::class.java) {
            brain.ask("open it", answered) { fail("ran"); Look(null, "") }
        }
        assertEquals(0.006, budget.spent, 1e-9)
        assertFalse(brain.open)
    }

    @Test fun errorsCostNothingAndTheLimitHolds() {
        reply(401, """{"type":"error","error":{"type":"authentication_error","message":"invalid x-api-key"}}""")
        assertThrows(UnauthorizedException::class.java) { brain.ask("hi", { false }) { Look(null, "") } }
        assertEquals(0.0, budget.spent, 1e-9)
        budget.limit = 0.01
        assertThrows(LimitReached::class.java) { brain.ask("hi", { false }) { Look(null, "") } }
        assertEquals(1, server.requestCount)
    }
}
