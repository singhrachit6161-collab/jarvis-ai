package ai.jarvis.jarvis_mobile

import android.annotation.SuppressLint
import android.app.Service
import android.content.Context
import android.content.Intent
import android.graphics.PixelFormat
import android.os.Build
import android.os.IBinder
import android.provider.Settings
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.ImageView
import kotlin.math.abs

/**
 * Floating JARVIS bubble drawn over other apps. Needs the "Display over other apps" permission,
 * which the user grants in system settings (the app opens that screen; it cannot grant itself).
 * Tap: open JARVIS and start listening. Drag: move. Long-press: hide the bubble.
 */
class BubbleService : Service() {
    companion object {
        @Volatile var showing = false
        fun canDraw(context: Context) = Build.VERSION.SDK_INT < 23 || Settings.canDrawOverlays(context)
        fun show(context: Context): Boolean {
            if (!canDraw(context)) return false
            context.startService(Intent(context, BubbleService::class.java))
            return true
        }
        fun hide(context: Context) {
            context.stopService(Intent(context, BubbleService::class.java))
        }
    }

    private var wm: WindowManager? = null
    private var view: View? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (view == null && canDraw(this)) addBubble()
        return START_NOT_STICKY
    }

    @SuppressLint("ClickableViewAccessibility")
    private fun addBubble() {
        val wm = getSystemService(WINDOW_SERVICE) as WindowManager
        val size = (64 * resources.displayMetrics.density).toInt()
        val params = WindowManager.LayoutParams(
            size, size,
            if (Build.VERSION.SDK_INT >= 26) WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
            else @Suppress("DEPRECATION") WindowManager.LayoutParams.TYPE_PHONE,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = resources.displayMetrics.widthPixels - size - 16
            y = resources.displayMetrics.heightPixels / 3
        }
        val bubble = ImageView(this).apply {
            setImageResource(R.drawable.bubble_jarvis)
            contentDescription = "JARVIS: tap to talk, long-press to hide"
            elevation = 12f
        }
        var downX = 0f; var downY = 0f; var startX = 0; var startY = 0; var downAt = 0L
        bubble.setOnTouchListener { _, e ->
            when (e.action) {
                MotionEvent.ACTION_DOWN -> {
                    downX = e.rawX; downY = e.rawY; startX = params.x; startY = params.y; downAt = e.eventTime; true
                }
                MotionEvent.ACTION_MOVE -> {
                    params.x = startX + (e.rawX - downX).toInt()
                    params.y = startY + (e.rawY - downY).toInt()
                    wm.updateViewLayout(bubble, params); true
                }
                MotionEvent.ACTION_UP -> {
                    val moved = abs(e.rawX - downX) > 12 || abs(e.rawY - downY) > 12
                    if (!moved) {
                        if (e.eventTime - downAt > 600) stopSelf()
                        else startActivity(JarvisActions.intent(this, JarvisActions.LISTEN))
                    }
                    true
                }
                else -> false
            }
        }
        wm.addView(bubble, params)
        this.wm = wm
        this.view = bubble
        showing = true
    }

    override fun onDestroy() {
        view?.let { runCatching { wm?.removeView(it) } }
        view = null
        showing = false
        super.onDestroy()
    }
}
