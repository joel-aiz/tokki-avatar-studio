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
    private val handler = Handler(Looper.getMainLooper())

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
            newChat(null)  // (in autodemo this is the chat the messages are sent to)
            if (autodemo) runAutodemo()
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

    /** Starts a new chat (clock back to 0, same avatars), empty or with a sample said as a script. */
    private fun newChat(sample: List<Pair<Boolean, String>>?) {
        val loaded = bundle ?: return
        val a = other ?: return
        val b = me ?: return
        var next: ChatSession? = null
        var plans: Planned? = null
        try {
            chatCount += 1
            next = ChatSession(loaded, allAtOnce.isChecked, "chat-$chatCount".hashCode().toLong().toULong())
            plans = if (sample == null) next.replan() else next.script(sample)
            take(a, b, plans, blended = false)
            session?.close()
            session = next
            faulted = false
            errorView.text = ""
            planMs = plans.ms
            Log.i("avatar", "new chat ${if (sample == null) "empty" else "sample of ${sample.size} lines"}: plan %.1f ms".format(plans.ms))
        } catch (e: Throwable) {
            next?.close()
            fail("대화를 시작하지 못함", e)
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

    private fun sendText(mine: Boolean, text: String, fromField: Boolean) {
        val s = session ?: return
        val a = other ?: return
        val b = me ?: return
        if (text.isEmpty()) return
        val before = s.messages.size
        try {
            val planned = s.send(mine, text)
            take(a, b, planned, blended = true)
            planMs = planned.ms
            errorView.text = ""
            if (fromField) input.setText("")
            Log.i("avatar", "plan %.1f ms (%s, %d characters, line %d)".format(planned.ms, if (mine) "me" else "other", text.length, s.messages.last().number.toLong()))
        } catch (e: Throwable) {
            // the engine's own message, never the typed text. `Refused`: nothing was taken, the text stays in the field to be
            // changed. Any other error after the message is in the chat: the text is in the chat too, so the field is cleared
            // (a second send would say it twice).
            fail(if (e is MobileException.Refused) "보내지 못함" else "보냈지만 계획하지 못함", e)
            if (fromField && e !is MobileException.Refused && s.messages.size > before) input.setText("")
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
        handler.removeCallbacksAndMessages(null)
        session?.close(); session = null
        other?.close(); other = null
        me?.close(); me = null
        bundle?.close(); bundle = null
        super.onDestroy()
    }

    override fun doFrame(frameTimeNanos: Long) {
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
                    try {
                        val planned = s.replan()
                        take(a, b, planned, blended = true)
                        planMs = planned.ms
                        Log.i("avatar", "replan at %.1f s: plan %.1f ms".format(s.now, planned.ms))
                    } catch (e: Throwable) {
                        s.postponeReplan()  // the avatars go on with the previous plans; the next try is 30 s later
                        fail("다시 계획하지 못함", e)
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
                frames += 1
                if (lastLog == 0L) lastLog = frameTimeNanos
                if (frameTimeNanos - lastLog >= 1_000_000_000L) {  // one line a second: the mean of its frames, for `adb logcat -s avatar`
                    Log.i("avatar", "frame ms %.2f (two avatars, %d frames) at %.1f s".format(spent / frames, frames, s.now))
                    meanMs = spent / frames
                    spent = 0.0; frames = 0; lastLog = frameTimeNanos
                }
            }
        } catch (e: Throwable) {
            faulted = true  // logged once; drawing resumes only after a successful new chat
            fail("그리기 실패", e)
        }
        Choreographer.getInstance().postFrameCallback(this)
    }
}
