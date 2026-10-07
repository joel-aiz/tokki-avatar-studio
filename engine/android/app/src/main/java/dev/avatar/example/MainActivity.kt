package dev.avatar.example

import android.app.Activity
import android.graphics.Bitmap
import android.os.Bundle
import android.util.Log
import android.view.Choreographer
import android.view.View
import android.widget.AdapterView
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.SeekBar
import android.widget.Spinner
import android.widget.TextView
import com.sun.jna.Native
import com.sun.jna.Pointer
import java.nio.ByteBuffer
import org.json.JSONObject
import uniffi.avatar_ffi.AvatarBundle
import uniffi.avatar_ffi.AvatarEngine
import uniffi.avatar_ffi.Performance
import uniffi.avatar_ffi.SpokenLine

private const val W = 545
private const val H = 763

/** One avatar on the screen: its engine, its own bitmap and its own direct buffer the engine draws into. */
private class Actor(val engine: AvatarEngine, val view: ImageView) {
    val bitmap: Bitmap = Bitmap.createBitmap(W, H, Bitmap.Config.ARGB_8888)
    // the frame's memory, allocated once outside the Java heap: the engine draws straight into it (nothing for the GC)
    val pixels: ByteBuffer = ByteBuffer.allocateDirect(W * H * 4)
    val address = Pointer.nativeValue(Native.getDirectBufferPointer(pixels)).toULong()
    var performance: Performance? = null
    var lines: List<SpokenLine> = emptyList()  // read once per plan, not per frame

    fun show(seconds: Double) {
        engine.seek(seconds)
        if (engine.renderInto(address, pixels.capacity().toULong(), W.toUInt(), H.toUInt())) {
            pixels.rewind()
            bitmap.copyPixelsFromBuffer(pixels)  // RGBA, opaque: as ARGB_8888 keeps it in memory (the one copy left)
            view.setImageBitmap(bitmap)
        }
    }

    fun replace(next: Performance?) {
        performance?.close()
        performance = next
        lines = next?.lines() ?: emptyList()
    }

    fun close() {
        replace(null)
        engine.close()
    }
}

class MainActivity : Activity(), Choreographer.FrameCallback {
    private var bundle: AvatarBundle? = null
    private var me: Actor? = null
    private var other: Actor? = null
    private lateinit var lineView: TextView
    private lateinit var timeView: TextView
    private lateinit var msView: TextView
    private lateinit var seekBar: SeekBar
    private lateinit var playButton: Button
    private val ids = mutableListOf<String>()
    private var combos: JSONObject? = null

    private var playing = false
    private var time = 0.0
    private var duration = 0.0
    private var last = 0L
    private var spent = 0.0
    private var frames = 0

    private fun bundleFiles(dir: String = "bundle", base: String = ""): Map<String, ByteArray> =
        assets.list(dir)!!.flatMap { name ->
            val path = "$dir/$name"
            val inner = assets.list(path)!!
            if (inner.isEmpty()) listOf((if (base.isEmpty()) name else "$base/$name") to assets.open(path).use { it.readBytes() })
            else bundleFiles(path, if (base.isEmpty()) name else "$base/$name").toList()
        }.toMap()

    private fun asset(path: String): ByteArray = assets.open(path).use { it.readBytes() }

    private fun selection(who: String): Map<String, String> {
        val o = combos!!.getJSONObject(who)
        return o.keys().asSequence().associateWith { o.getString(it) }
    }

    private var error: String? = null  // while set, the line view shows it and frames do not overwrite it
    private var faulted = false        // a frame failed: no drawing until the next successful load

    private fun fail(what: String, e: Throwable) {
        Log.e("avatar", what, e)
        error = "$what: ${e.message ?: e.javaClass.simpleName}"
        lineView.text = error
    }

    private fun setText(v: TextView, s: String) { if (v.text.toString() != s) v.text = s }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        lineView = TextView(this).apply { textSize = 18f; minLines = 2; setPadding(16, 8, 16, 8) }
        timeView = TextView(this).apply { text = "0.0 / 0.0초" }
        msView = TextView(this)
        seekBar = SeekBar(this)
        playButton = Button(this).apply { text = "멈춤" }
        val otherView = ImageView(this)
        val meView = ImageView(this)
        val spinner = Spinner(this)
        val again = Button(this).apply { text = "다시" }

        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                addView(otherView, LinearLayout.LayoutParams(0, -1, 1f))
                addView(meView, LinearLayout.LayoutParams(0, -1, 1f))
            }, LinearLayout.LayoutParams(-1, 0, 1f))
            addView(lineView)
            addView(spinner)
            addView(LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                addView(playButton, LinearLayout.LayoutParams(0, -2, 1f))
                addView(again, LinearLayout.LayoutParams(0, -2, 1f))
            })
            addView(seekBar)
            addView(timeView)
            addView(msView)
        })

        try {
            val loaded = AvatarBundle(bundleFiles())
            bundle = loaded
            val index = JSONObject(String(asset("performances/index.json"), Charsets.UTF_8))
            combos = index.getJSONObject("combos")
            val titles = mutableListOf<String>()
            val samples = index.getJSONArray("samples")
            for (i in 0 until samples.length()) {
                ids += samples.getJSONObject(i).getString("id")
                titles += samples.getJSONObject(i).getString("title")
            }
            other = Actor(AvatarEngine(loaded, selection("other")), otherView)
            me = Actor(AvatarEngine(loaded, selection("me")), meView)
            val missing = (other!!.engine.missing() + me!!.engine.missing()).distinct()
            Log.i("avatar", "loaded, missing: $missing")
            spinner.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, titles)
            spinner.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
                override fun onItemSelected(p: AdapterView<*>?, v: View?, position: Int, id: Long) = load(position)
                override fun onNothingSelected(p: AdapterView<*>?) {}
            }  // (the spinner reports its first item at start: that is the auto-play of the first sample)
        } catch (e: Throwable) {
            fail("불러오기 실패", e)
        }

        playButton.setOnClickListener {
            if (me?.performance == null) return@setOnClickListener
            if (playing) playing = false
            else {
                if (time >= duration) time = 0.0
                playing = true
            }
            playButton.text = if (playing) "멈춤" else "재생"
        }
        again.setOnClickListener {
            if (me?.performance == null) return@setOnClickListener
            time = 0.0
            playing = true
            playButton.text = "멈춤"
        }
        seekBar.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(s: SeekBar, p: Int, fromUser: Boolean) {
                if (!fromUser) return
                playing = false
                playButton.text = "재생"
                time = p / 100.0
            }
            override fun onStartTrackingTouch(s: SeekBar) { playing = false; playButton.text = "재생" }
            override fun onStopTrackingTouch(s: SeekBar) {}
        })
    }

    /** Loads the two plans of a sample, plays both from 0. A bad plan is shown, not thrown. */
    private fun load(position: Int) {
        val id = ids[position]
        try {
            val a = other!!
            val b = me!!
            val otherPlan = Performance(asset("performances/${id}__other.json"))
            val mePlan = try { Performance(asset("performances/${id}__me.json")) } catch (e: Throwable) { otherPlan.close(); throw e }
            try {
                a.engine.play(otherPlan)
                b.engine.play(mePlan)
            } catch (e: Throwable) {
                // keep the previous sample on both engines
                a.performance?.let { try { a.engine.play(it) } catch (_: Throwable) {} }
                otherPlan.close(); mePlan.close()
                throw e
            }
            a.replace(otherPlan)
            b.replace(mePlan)
            error = null
            faulted = false
            duration = maxOf(otherPlan.duration(), mePlan.duration())
            seekBar.max = (duration * 100).toInt()
            time = 0.0
            playing = true
            playButton.text = "멈춤"
            spent = 0.0; frames = 0
            Log.i("avatar", "sample $id: ${duration}s")
        } catch (e: Throwable) {
            fail("계획을 불러오지 못함($id)", e)
        }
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
        other?.close(); other = null
        me?.close(); me = null
        bundle?.close(); bundle = null
        super.onDestroy()
    }

    // Both plans of a sample carry the same lines. In ME's plan the speaker is "bot" for ME and "user" for the partner,
    // so ME's plan alone gives the one line being said and who says it.
    private fun said(): String {
        val actor = me ?: return ""
        val s = actor.performance?.said(time) ?: return ""
        val line = actor.lines.getOrNull(s.line.toInt()) ?: return ""
        val n = minOf(s.chars.toInt(), line.text.codePointCount(0, line.text.length))
        val who = if (line.speaker == "bot") "나" else "상대"
        return "$who: " + line.text.substring(0, line.text.offsetByCodePoints(0, n))
    }

    override fun doFrame(frameTimeNanos: Long) {
        try {
            // a step is at most 0.1 s: after a pause in the background the chat goes on where it was
            val dt = if (last == 0L) 0.0 else minOf((frameTimeNanos - last) / 1e9, 0.1)
            last = frameTimeNanos
            val a = other
            val b = me
            if (!faulted && a?.performance != null && b?.performance != null) {
                if (playing) {
                    time += dt
                    if (time >= duration) { time = duration; playing = false; playButton.text = "재생" }
                    seekBar.progress = (time * 100).toInt()
                }
                val t = System.nanoTime()
                a.show(time)
                b.show(time)
                val took = (System.nanoTime() - t) / 1e6
                if (error == null) setText(lineView, said())
                setText(timeView, "%.1f / %.1f초".format(time, duration))
                setText(msView, "계산·그리기 %.1f ms (두 명)".format(took))
                if (playing) {
                    spent += took
                    if (++frames == 60) {  // (the mean of a second's frames, for `adb logcat -s avatar`)
                        Log.i("avatar", "frame ms %.2f (two avatars)".format(spent / frames))
                        spent = 0.0; frames = 0
                    }
                }
            }
        } catch (e: Throwable) {
            faulted = true  // logged once; drawing resumes only after a successful load
            playing = false
            playButton.text = "재생"
            fail("그리기 실패", e)
        }
        Choreographer.getInstance().postFrameCallback(this)
    }
}
