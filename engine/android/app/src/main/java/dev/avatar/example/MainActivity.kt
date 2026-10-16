package dev.avatar.example

import android.app.Activity
import android.graphics.Bitmap
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.view.Choreographer
import android.view.View
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.AdapterView
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.Spinner
import android.widget.TextView
import com.sun.jna.Native
import com.sun.jna.Pointer
import java.nio.ByteBuffer
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import uniffi.avatar_ffi.AvatarBundle
import uniffi.avatar_ffi.AvatarEngine
import uniffi.avatar_ffi.MobileException
import uniffi.avatar_ffi.Performance

private const val W = 545
private const val H = 763
private const val BLEND = 0.2  // seconds a new plan is blended in over the one being played

// The two avatars' looks (the item ids the example's bundle has).
private val ME_LOOK = mapOf("faceexpression" to "faceexpression001-01", "hair" to "hair001", "top" to "top003", "bottom" to "bottom001")
private val OTHER_LOOK = mapOf("faceexpression" to "faceexpression002-01", "hair" to "hair028", "setup" to "setup033")

/** One avatar on the screen: its engine, its own bitmap and its own direct buffer the engine draws into. */
private class Actor(val engine: AvatarEngine, val view: ImageView) {
    val bitmap: Bitmap = Bitmap.createBitmap(W, H, Bitmap.Config.ARGB_8888)
    // the frame's memory, allocated once outside the Java heap: the engine draws straight into it (nothing for the GC)
    val pixels: ByteBuffer = ByteBuffer.allocateDirect(W * H * 4)
    val address = Pointer.nativeValue(Native.getDirectBufferPointer(pixels)).toULong()
    var performance: Performance? = null

    fun show(seconds: Double) {
        engine.seek(seconds)
        if (engine.renderInto(address, pixels.capacity().toULong(), W.toUInt(), H.toUInt())) {
            pixels.rewind()
            bitmap.copyPixelsFromBuffer(pixels)  // RGBA, opaque: as ARGB_8888 keeps it in memory (the one copy left)
            view.setImageBitmap(bitmap)
        }
    }

    /** Plays `next` (from the start for a new chat, or blended into what is being played); the actor still owns the old plan. */
    fun start(next: Performance, blended: Boolean) {
        if (blended) engine.playBlended(next, BLEND) else engine.play(next)
    }

    /** Puts the old plan back on the engine after a swap that failed on the other actor (best effort). */
    fun restore() {
        val old = performance ?: return
        try { engine.play(old) } catch (_: Throwable) {}
    }

    /** `next` is being played: the actor owns it from here and closes the plan it replaces. */
    fun own(next: Performance) {
        performance?.close()
        performance = next
    }

    fun close() {
        performance?.close()
        performance = null
        engine.close()
    }
}

class MainActivity : Activity(), Choreographer.FrameCallback {
    private var bundle: AvatarBundle? = null
    private var me: Actor? = null
    private var other: Actor? = null
    private var session: ChatSession? = null
    private var chatCount = 0
    private val samples = mutableListOf<Pair<String, List<Pair<Boolean, String>>>>()  // title, lines (mine?, text)

    private lateinit var bubbleView: TextView
    private lateinit var recentView: TextView
    private lateinit var errorView: TextView
    private lateinit var statusView: TextView
    private lateinit var input: EditText
    private lateinit var allAtOnce: CheckBox

    private var last = 0L
    private var spent = 0.0
    private var frames = 0
    private var lastLog = 0L
    private var planMs = 0.0
    private var frameMs = 0.0
    private var faulted = false  // a frame failed: no drawing until the next successful new chat
    private var chosen = -1  // the sample chosen in the spinner (index in `samples`), -1 for none
    private var meanMs = 0.0  // the mean drawing time of the last second, for the status line
    private var autodemo = false
    private var longChat = false
    private var frameMax = 0.0  // the longest frame (main thread) of the last second, for the log
    private val handler = Handler(Looper.getMainLooper())
    // `say` and `plans` run here, one at a time in the order asked (a long chat plans for up to ~0.1 s); their outcome comes
    // back to the main thread, which hands the plans to the actors. A chat's `said` and `lines` do not wait for them.
    private val planner = Executors.newSingleThreadExecutor()

    /** `work` on the planning thread, `done` with its outcome on the main thread. */
    private fun <T> onPlanner(work: () -> T, done: (Result<T>) -> Unit) {
        planner.execute {
            val outcome = runCatching(work)
            handler.post { done(outcome) }
        }
    }

    private fun bundleFiles(dir: String = "bundle", base: String = ""): Map<String, ByteArray> =
        assets.list(dir)!!.flatMap { name ->
            val path = "$dir/$name"
            val inner = assets.list(path)!!
            if (inner.isEmpty()) listOf((if (base.isEmpty()) name else "$base/$name") to assets.open(path).use { it.readBytes() })
            else bundleFiles(path, if (base.isEmpty()) name else "$base/$name").toList()
        }.toMap()

    private fun asset(path: String): ByteArray = assets.open(path).use { it.readBytes() }

    private fun fail(what: String, e: Throwable) {
        Log.e("avatar", what, e)
        errorView.text = "$what: ${e.message ?: e.javaClass.simpleName}"
    }

    private fun setText(v: TextView, s: String) { if (v.text.toString() != s) v.text = s }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        autodemo = intent.getBooleanExtra("autodemo", false)
        longChat = intent.getBooleanExtra("longchat", false)
        bubbleView = TextView(this).apply { textSize = 18f; minLines = 2; setPadding(16, 8, 16, 8) }
        recentView = TextView(this).apply { minLines = 4; setPadding(16, 0, 16, 0) }
        errorView = TextView(this).apply { setTextColor(0xFFB00020.toInt()); setPadding(16, 0, 16, 0) }
        statusView = TextView(this).apply { setPadding(16, 0, 16, 8) }
        input = EditText(this).apply {
            hint = "메시지"
            setSingleLine(true)
            imeOptions = EditorInfo.IME_ACTION_SEND
        }
        val otherView = ImageView(this)
        val meView = ImageView(this)
        val spinner = Spinner(this)
        val sendOther = Button(this).apply { text = "상대로 보내기" }
        val sendMe = Button(this).apply { text = "나로 보내기" }
        val again = Button(this).apply { text = "다시" }
        allAtOnce = CheckBox(this).apply { text = "한꺼번에 표시"; isChecked = true }

        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                addView(otherView, LinearLayout.LayoutParams(0, -1, 1f))
                addView(meView, LinearLayout.LayoutParams(0, -1, 1f))
            }, LinearLayout.LayoutParams(-1, 0, 1f))
            addView(bubbleView)
            addView(recentView)
            addView(input, LinearLayout.LayoutParams(-1, -2))
            addView(errorView)
            addView(LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                addView(sendOther, LinearLayout.LayoutParams(0, -2, 1f))
                addView(sendMe, LinearLayout.LayoutParams(0, -2, 1f))
            })
            addView(LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                addView(spinner, LinearLayout.LayoutParams(0, -2, 1f))
                addView(again, LinearLayout.LayoutParams(-2, -2))
                addView(allAtOnce, LinearLayout.LayoutParams(-2, -2))
            })
            addView(statusView)
        })

        try {
            val loaded = AvatarBundle(bundleFiles())
            bundle = loaded
            val parsed = JSONArray(String(asset("chat_samples.json"), Charsets.UTF_8))
            for (i in 0 until parsed.length()) {
                val sample = parsed.getJSONObject(i)
                val lines = sample.getJSONArray("lines")
                samples += sample.getString("title") to (0 until lines.length()).map {
                    lines.getJSONObject(it).let { l -> (l.getString("who") == "me") to l.getString("text") }
                }
            }
            other = Actor(AvatarEngine(loaded, OTHER_LOOK), otherView)
            me = Actor(AvatarEngine(loaded, ME_LOOK), meView)
            val missing = (other!!.engine.missing() + me!!.engine.missing()).distinct()
            Log.i("avatar", "loaded, missing: $missing")
            // the first entry is empty ("샘플"): the app starts on an empty chat, not on a sample
            spinner.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, listOf("샘플") + samples.map { it.first })
            spinner.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
                override fun onItemSelected(p: AdapterView<*>?, v: View?, position: Int, id: Long) {
                    if (position == 0) return  // (also what the spinner reports at start)
                    chosen = position - 1
                    newChat(samples[chosen].second)
                }
                override fun onNothingSelected(p: AdapterView<*>?) {}
            }
            allAtOnce.setOnCheckedChangeListener { _, _ ->
                chosen = -1
                spinner.setSelection(0)  // an empty chat: the spinner says no sample
                newChat(null)
            }
            again.setOnClickListener { if (chosen >= 0) newChat(samples[chosen].second) }
            newChat(null) {  // (in autodemo this is the chat the messages are sent to)
                if (autodemo) runAutodemo()
                if (longChat) runLongChat()
            }
        } catch (e: Throwable) {
            fail("불러오기 실패", e)
        }

        sendOther.setOnClickListener { send(false) }
        sendMe.setOnClickListener { send(true) }
        // the keyboard's send key only closes the keyboard (it does not say who sends), as on iOS
        input.setOnEditorActionListener { _, action, _ ->
            if (action == EditorInfo.IME_ACTION_SEND) { hideKeyboard(); true } else false
        }
    }

    private fun hideKeyboard() {
        (getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager).hideSoftInputFromWindow(input.windowToken, 0)
    }

    /**
     * Starts a new chat (clock back to 0, same avatars), empty or with a sample said as a script, made on the planning thread.
     * The last chat asked for wins: one asked for earlier and made later is dropped. `then` runs once it is on the screen.
     */
    private fun newChat(sample: List<Pair<Boolean, String>>?, then: (() -> Unit)? = null) {
        val loaded = bundle ?: return
        if (other == null || me == null) return
        chatCount += 1
        val asked = chatCount
        val atOnce = allAtOnce.isChecked
        val seed = "chat-$asked".hashCode().toLong().toULong()
        onPlanner({
            val next = ChatSession(loaded, atOnce, seed)
            try {
                if (sample == null) Pair(emptyList<ULong>(), next.plan(0.0)).let { next to it } else next to next.script(sample)
            } catch (e: Throwable) {
                next.close()
                throw e
            }
        }) { outcome ->
            outcome.fold({ (next, made) ->
                val (numbers, plans) = made
                val a = other
                val b = me
                if (asked != chatCount || a == null || b == null) {  // a later chat was asked for, or the activity is gone
                    plans.plans.destroy()
                    planner.execute { next.close() }
                    return@fold
                }
                try {
                    take(a, b, plans, blended = false)
                } catch (e: Throwable) {
                    planner.execute { next.close() }
                    fail("대화를 시작하지 못함", e)
                    return@fold
                }
                sample?.let { lines -> numbers.zip(lines).forEach { (n, line) -> next.record(n, line.first, line.second) } }
                // (closed after what the planning thread still does with it)
                session?.let { old -> planner.execute { old.close() } }
                session = next
                faulted = false
                errorView.text = ""
                planMs = plans.ms
                Log.i("avatar", "new chat ${if (sample == null) "empty" else "sample of ${sample.size} lines"}: plan %.1f ms".format(plans.ms))
                then?.invoke()
            }, { fail("대화를 시작하지 못함", it) })
        }
    }

    /**
     * Hands both new plans to the actors, all or nothing: if the second fails, the first goes back to its old plan and both
     * new plans are closed (once). On success the actors own the plans and close them when replaced; the `ChatPlans` wrapper
     * is not destroyed here because both of its `Performance`s are now owned by the actors (destroying it would close them twice).
     */
    private fun take(a: Actor, b: Actor, planned: Planned, blended: Boolean) {
        val forOther = planned.plans.other
        val forMe = planned.plans.me
        try {
            a.start(forOther, blended)
            try {
                b.start(forMe, blended)
            } catch (e: Throwable) {
                a.restore()
                throw e
            }
        } catch (e: Throwable) {
            planned.plans.destroy()
            throw e
        }
        a.own(forOther)
        b.own(forMe)
    }

    /** Sends the typed text as one of the two. Empty text does nothing; the text is only trimmed. */
    private fun send(mine: Boolean) {
        sendText(mine, input.text.toString().trim(), fromField = true)
        hideKeyboard()  // (with adjustResize the avatars stay shrunk while it is up)
    }

    /**
     * Said and planned on the planning thread at the clock's time; the plans are handed to the actors here. The engine's own
     * message is shown on an error, never the typed text. A message the engine refused leaves the text in the field; one it
     * took is in the chat (and the field is cleared, if it still holds that text) even when its plans then fail.
     */
    private fun sendText(mine: Boolean, text: String, fromField: Boolean) {
        val s = session ?: return
        if (text.isEmpty()) return
        val at = s.now
        onPlanner({ s.say(mine, text, at) }) { outcome ->
            if (session !== s) {  // another chat was opened meanwhile
                outcome.getOrNull()?.planned?.getOrNull()?.plans?.destroy()
                return@onPlanner
            }
            outcome.fold({ said ->
                s.record(said.number, mine, text)
                if (fromField && input.text.toString().trim() == text) input.setText("")
                said.planned.fold({ planned ->
                    val a = other
                    val b = me
                    if (a == null || b == null) { planned.plans.destroy(); return@fold }
                    try {
                        take(a, b, planned, blended = true)
                        planMs = planned.ms
                        errorView.text = ""
                        Log.i("avatar", "plan %.1f ms (%s, %d characters, line %d)".format(planned.ms, if (mine) "me" else "other", text.length, said.number.toLong()))
                    } catch (e: Throwable) {
                        fail("보냈지만 계획하지 못함", e)
                    }
                }, { fail("보냈지만 계획하지 못함", it) })
            }, { e -> fail(if (e is MobileException.Refused) "보내지 못함" else "보내지 못함 (엔진)", e) })
        }
    }

    /**
     * Autodemo (`--ez autodemo true`): the first sample's lines as typed messages, the first at 0 s and the rest 2 s apart;
     * `autodemo done` 35 s after the last message.
     */
    private fun runAutodemo() {
        val lines = samples.firstOrNull()?.second ?: return
        Log.i("avatar", "autodemo: ${lines.size} messages")
        lines.forEachIndexed { i, (mine, text) ->
            handler.postDelayed({ sendText(mine, text, fromField = false) }, 2000L * i)
        }
        handler.postDelayed({ Log.i("avatar", "autodemo done") }, 2000L * (lines.size - 1) + 35000L)
    }

    /**
     * `--ez longchat true`: 40 short messages, both sides, 1.5 s apart, so that the chat never rests and its plans grow long;
     * the log tells the plans' time and the main thread's longest frame (planning is off the main thread).
     */
    private fun runLongChat() {
        Log.i("avatar", "long chat: 40 messages")
        for (k in 0 until 40) handler.postDelayed({ sendText(k % 2 == 0, "${k}번째야, 좋아!", fromField = false) }, 1500L * (k + 1))
        handler.postDelayed({ Log.i("avatar", "long chat done") }, 1500L * 40 + 5000L)
    }

    override fun onResume() {
        super.onResume()
        last = 0L
        Choreographer.getInstance().postFrameCallback(this)
    }

    override fun onPause() {
        Choreographer.getInstance().removeFrameCallback(this)
        super.onPause()
    }

    override fun onDestroy() {
        planner.shutdownNow()  // what is being planned ends (the engine calls are not interrupted); nothing more is asked
        planner.awaitTermination(1, TimeUnit.SECONDS)
        handler.removeCallbacksAndMessages(null)
        session?.close(); session = null
        other?.close(); other = null
        me?.close(); me = null
        bundle?.close(); bundle = null
        super.onDestroy()
    }

    override fun doFrame(frameTimeNanos: Long) {
        val frameStart = System.nanoTime()
        try {
            // a step is at most 0.1 s: after a pause in the background the chat goes on where it was (its clock only goes forward)
            val dt = if (last == 0L) 0.0 else minOf((frameTimeNanos - last) / 1e9, 0.1)
            last = frameTimeNanos
            val s = session
            val a = other
            val b = me
            if (!faulted && s != null && a != null && b != null) {
                s.advance(dt)
                if (s.due()) {  // every 30 s: the avatars keep breathing and blinking while they wait
                    val at = s.now
                    s.planning(at)  // also when it fails: the avatars go on with the previous plans; the next try is 30 s later
                    onPlanner({ s.plan(at) }) { outcome ->
                        if (session !== s) { outcome.getOrNull()?.plans?.destroy(); return@onPlanner }
                        outcome.fold({ planned ->
                            val x = other
                            val y = me
                            if (x == null || y == null) { planned.plans.destroy(); return@fold }
                            try {
                                take(x, y, planned, blended = true)
                                planMs = planned.ms
                                Log.i("avatar", "replan at %.1f s: plan %.1f ms".format(at, planned.ms))
                            } catch (e: Throwable) {
                                fail("다시 계획하지 못함", e)
                            }
                        }, { fail("다시 계획하지 못함", it) })
                    }
                }
                val t = System.nanoTime()
                a.show(s.now)
                b.show(s.now)
                val took = (System.nanoTime() - t) / 1e6
                frameMs = took
                setText(bubbleView, s.bubble())
                setText(recentView, s.recent)
                if (meanMs == 0.0) meanMs = took
                setText(statusView, "계획 %.1f ms · 그리기 %.1f ms (두 명)".format(planMs, meanMs))
                spent += took
                frameMax = maxOf(frameMax, (System.nanoTime() - frameStart) / 1e6)
                frames += 1
                if (lastLog == 0L) lastLog = frameTimeNanos
                if (frameTimeNanos - lastLog >= 1_000_000_000L) {  // one line a second: the mean of its frames, for `adb logcat -s avatar`
                    Log.i("avatar", "frame ms %.2f (two avatars, %d frames, main thread max %.1f ms) at %.1f s".format(spent / frames, frames, frameMax, s.now))
                    meanMs = spent / frames
                    spent = 0.0; frames = 0; frameMax = 0.0; lastLog = frameTimeNanos
                }
            }
        } catch (e: Throwable) {
            faulted = true  // logged once; drawing resumes only after a successful new chat
            fail("그리기 실패", e)
        }
        Choreographer.getInstance().postFrameCallback(this)
    }
}
