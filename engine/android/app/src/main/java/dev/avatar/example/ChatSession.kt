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

/** A message said on the planning thread: its number, and its plans or why they failed (the message is in the chat either way). */
class Said(val number: ULong, val planned: Result<Planned>)

/** The plans are good for about this long (the engine plans ~40 s ahead); the chat asks again after it. */
const val REPLAN_SECONDS = 30.0

/**
 * The state of one open chat: the engine's `Chat`, the app's own list of messages, the clock and the time of the last plans.
 * It holds no views. The clock (`now`) is the app's seconds since the chat was opened; it only goes forward.
 *
 * `say` and `plans` (the functions marked "planning thread") run on the activity's planning thread, one at a time: a long
 * chat plans for up to ~0.1 s. Everything else runs on the main thread. The engine's `said` and `lines` do not wait for a
 * plan being made, so the bubble is read every frame on the main thread.
 */
class ChatSession(bundle: AvatarBundle, val atOnce: Boolean, seed: ULong) : AutoCloseable {
    private val chat = Chat(bundle, null, atOnce, seed)
    val messages = mutableListOf<Message>()
    var now = 0.0
        private set
    var lastPlansAt = 0.0
        private set

    /** Moves the clock on by a frame's step (never backwards). Main thread. */
    fun advance(dt: Double) {
        if (dt > 0.0) now += dt
    }

    fun due(): Boolean = now - lastPlansAt >= REPLAN_SECONDS

    /** The plans asked for at `at` (main thread): no other is asked for until the next 30 s step. */
    fun planning(at: Double) {
        lastPlansAt = at
    }

    /**
     * Planning thread: a message said at `at` and the plans at `at`. Throws (the chat unchanged) when the engine refuses
     * the text; plans that fail after it are in `Said.planned`.
     */
    fun say(mine: Boolean, text: String, at: Double): Said {
        val t = System.nanoTime()
        val number = chat.say(if (mine) Who.ME else Who.OTHER, text, at, null)
        return Said(number, runCatching { plan(at, t) })
    }

    /** Planning thread: a whole sample said as a script (no times: each line follows the one before), and the plans from 0. */
    fun script(sample: List<Pair<Boolean, String>>): Pair<List<ULong>, Planned> {
        val t = System.nanoTime()
        val numbers = sample.map { (mine, text) -> chat.say(if (mine) Who.ME else Who.OTHER, text, null, null) }
        return numbers to plan(0.0, t)
    }

    /** Planning thread: the plans at `at` (also every 30 s while the chat is open). The caller owns the plans' two handles. */
    fun plan(at: Double, from: Long = System.nanoTime()): Planned = Planned(chat.plans(at), (System.nanoTime() - from) / 1e6)

    /** Main thread: a message the chat took (`say`, `script`) goes into the app's own list. */
    fun record(number: ULong, mine: Boolean, text: String) {
        messages += Message(number, mine, text)
        recent = messages.takeLast(4).joinToString("\n") { (if (it.mine) "나: " else "상대: ") + it.text }
    }

    /**
     * The line being said now and the part of it said so far (the whole text when the chat acts a message at once), from the
     * engine's own line (its text has tags in square brackets removed, and the characters said count that text). The lookup
     * and the string are made again only when the line or the characters said change. Main thread, every frame.
     */
    fun bubble(): String {
        val said = chat.said(now)
        if (said == null || said.chars.toInt() < 0) { shownLine = null; return "" }
        if (said.line == shownLine && said.chars == shownChars) return shownBubble
        if (said.line != shownLine) lines = chat.lines()  // a new line: the window as the chat has it now
        val line = lines.firstOrNull { it.number == said.line }
        shownLine = said.line
        shownChars = said.chars
        shownBubble = if (line == null) "" else {
            val text = line.text
            val shown = if (atOnce) text else text.substring(0, text.offsetByCodePoints(0, minOf(said.chars.toInt(), text.codePointCount(0, text.length))))
            (if (line.mine) "나: " else "상대: ") + shown
        }
        return shownBubble
    }

    private var lines: List<SpokenLine> = emptyList()
    private var shownLine: ULong? = null
    private var shownChars = 0u
    private var shownBubble = ""

    /** The app's own last few messages, as they were sent (made again only when a message is added). */
    var recent = ""
        private set

    override fun close() = chat.close()
}
