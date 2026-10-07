package dev.avatar.example

import android.app.Activity
import android.graphics.Bitmap
import android.os.Bundle
import android.util.Log
import android.view.Choreographer
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.SeekBar
import android.widget.TextView
import com.sun.jna.Native
import com.sun.jna.Pointer
import java.nio.ByteBuffer
import uniffi.avatar_ffi.AvatarBundle
import uniffi.avatar_ffi.AvatarEngine
import uniffi.avatar_ffi.Side

class MainActivity : Activity(), Choreographer.FrameCallback {
    private lateinit var bundle: AvatarBundle
    private lateinit var engine: AvatarEngine
    private lateinit var view: ImageView
    private lateinit var ms: TextView
    private val bitmap = Bitmap.createBitmap(545, 763, Bitmap.Config.ARGB_8888)
    // the frame's memory, allocated once outside the Java heap: the engine draws straight into it (nothing for the GC)
    private val pixels: ByteBuffer = ByteBuffer.allocateDirect(545 * 763 * 4)
    private val address = Pointer.nativeValue(Native.getDirectBufferPointer(pixels)).toULong()
    private var joy = 0f; private var gaze = 0f; private var arm = 0f
    private var last = 0L
    private var spent = 0.0; private var frames = 0

    private fun bundleFiles(dir: String = "bundle", base: String = ""): Map<String, ByteArray> =
        assets.list(dir)!!.flatMap { name ->
            val path = "$dir/$name"
            val inner = assets.list(path)!!
            if (inner.isEmpty()) listOf((if (base.isEmpty()) name else "$base/$name") to assets.open(path).use { it.readBytes() })
            else bundleFiles(path, if (base.isEmpty()) name else "$base/$name").toList()
        }.toMap()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        bundle = AvatarBundle(bundleFiles())
        engine = AvatarEngine(bundle, mapOf("faceexpression" to "faceexpression001-01",
            "hair" to "hair001", "top" to "top003", "bottom" to "bottom001"))
        view = ImageView(this)
        ms = TextView(this)
        fun slider(max: Int, start: Int = 0, set: (Int) -> Unit) = SeekBar(this).apply {
            this.max = max
            progress = start
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(s: SeekBar, p: Int, u: Boolean) = set(p)
                override fun onStartTrackingTouch(s: SeekBar) {}
                override fun onStopTrackingTouch(s: SeekBar) {}
            })
        }
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(view, LinearLayout.LayoutParams(-1, 0, 1f))
            addView(slider(100) { joy = it / 100f })
            addView(slider(200, 100) { gaze = it / 100f - 1f })
            addView(slider(150) { arm = it.toFloat() })
            addView(ms)
        })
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
        if (::engine.isInitialized) engine.close()
        if (::bundle.isInitialized) bundle.close()
        super.onDestroy()
    }

    override fun doFrame(frameTimeNanos: Long) {
        engine.setFeeling("joy", joy)
        engine.setLook(gaze, 0f, 1f)
        engine.setArm(Side.RIGHT, arm)
        val t = System.nanoTime()
        engine.tick(if (last == 0L) 0f else (frameTimeNanos - last) / 1e9f)
        last = frameTimeNanos
        if (engine.renderInto(address, pixels.capacity().toULong(), 545u, 763u)) {
            pixels.rewind()
            bitmap.copyPixelsFromBuffer(pixels)  // RGBA, opaque: as ARGB_8888 keeps it in memory (the one copy left)
            val took = (System.nanoTime() - t) / 1e6
            ms.text = "계산·그리기 %.1f ms".format(took)
            spent += took
            if (++frames == 60) {  // (the mean of a second's frames, for `adb logcat -s avatar`)
                Log.i("avatar", "frame ms %.2f".format(spent / frames))
                spent = 0.0; frames = 0
            }
            view.setImageBitmap(bitmap)
        }
        Choreographer.getInstance().postFrameCallback(this)
    }
}
