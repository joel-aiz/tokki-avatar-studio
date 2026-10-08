package dev.avatar.example

import uniffi.avatar_ffi.AvatarBundle
import uniffi.avatar_ffi.Chat
import uniffi.avatar_ffi.ChatPlans
import uniffi.avatar_ffi.SpokenLine
import uniffi.avatar_ffi.Who

/** One message the app keeps: the engine keeps no history, only the window it plans. */
class Message(val number: ULong, val mine: Boolean, val text: String)

/** How long the last `say` + `plans` took, for the status line and the log. */
class Planned(val plans: ChatPlans, val ms: Double)

/** The plans are good for about this long (the engine plans ~40 s ahead); the chat asks again after it. */
const val REPLAN_SECONDS = 30.0

/**
 * The state of one open chat: the engine's `Chat`, the app's own list of messages, the clock and the time of the last plans.
 * It holds no views. The clock (`now`) is the app's seconds since the chat was opened; it only goes forward.
 *
 * Planning runs on the calling (main) thread here: it costs a few ms. An app with long chats should plan off the main thread.
 */
class ChatSession(bundle: AvatarBundle, val atOnce: Boolean, seed: ULong) : AutoCloseable {
    private val chat = Chat(bundle, null, atOnce, seed)
    val messages = mutableListOf<Message>()
    private var lines: List<SpokenLine> = emptyList()  // the window's lines, read after each say and plans (not per frame)
    var now = 0.0
        private set
    var lastPlansAt = 0.0
        private set

    /** Moves the clock on by a frame's step (never backwards). */
    fun advance(dt: Double) {
        if (dt > 0.0) now += dt
    }

    fun due(): Boolean = now - lastPlansAt >= REPLAN_SECONDS

    /** Adds a message at the clock's time and plans. Throws (the chat unchanged) when the engine refuses the text. */
    fun send(mine: Boolean, text: String): Planned {
        val t = System.nanoTime()
        val number = chat.say(if (mine) Who.ME else Who.OTHER, text, now, null)
        messages += Message(number, mine, text)
        return replan(t)
    }

    /** Adds a whole sample as a script (no times: each line follows the one before) and plans from 0. */
    fun script(sample: List<Pair<Boolean, String>>): Planned {
        val t = System.nanoTime()
        for ((mine, text) in sample) messages += Message(chat.say(if (mine) Who.ME else Who.OTHER, text, null, null), mine, text)
        return replan(t)
    }

    /** Plans again from the clock (also called every 30 s while the chat is open). The caller owns the plans' two handles. */
    fun replan(from: Long = System.nanoTime()): Planned {
        val plans = chat.plans(now)
        val window = try {
            chat.lines()
        } catch (e: Throwable) {
            plans.destroy()  // the caller never gets these handles
            throw e
        }
        lines = window
        lastPlansAt = now
        return Planned(plans, (System.nanoTime() - from) / 1e6)
    }

    /** After a failed re-plan: the next try is one step (30 s) later, not on the next frame. */
    fun postponeReplan() {
        lastPlansAt = now
    }

    /** The line being said now and the part of it said so far (the whole text when the chat acts a message at once). */
    fun bubble(): String {
        val said = chat.said(now) ?: return ""
        if (said.chars.toInt() < 0) return ""
        val message = messages.firstOrNull { it.number == said.line } ?: return ""
        val text = message.text
        val shown = if (atOnce) text else text.substring(0, text.offsetByCodePoints(0, minOf(said.chars.toInt(), text.codePointCount(0, text.length))))
        return (if (message.mine) "나: " else "상대: ") + shown
    }

    /** The last few messages that have started by now. */
    fun recent(count: Int): String {
        val started = lines.filter { it.start <= now }.map { it.number }.toSet()
        return messages.filter { it.number in started }.takeLast(count)
            .joinToString("\n") { (if (it.mine) "나: " else "상대: ") + it.text }
    }

    override fun close() = chat.close()
}
