package ai.jarvis.jarvis_mobile

import android.app.PendingIntent
import android.content.Context
import android.content.Intent

/**
 * Entry points from outside the app (Quick Settings tile, floating bubble, notification buttons,
 * share sheet) all open MainActivity with an action extra. MainActivity forwards the action to
 * Flutter, where the shared controller handles it. Nothing here executes commands by itself.
 */
object JarvisActions {
    const val EXTRA_ACTION = "jarvis_action"
    const val LISTEN = "listen"
    const val OPEN = "open"
    const val STOP = "stop"

    fun intent(context: Context, action: String): Intent =
        Intent(context, MainActivity::class.java)
            .putExtra(EXTRA_ACTION, action)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)

    fun pending(context: Context, action: String, requestCode: Int): PendingIntent =
        PendingIntent.getActivity(
            context, requestCode, intent(context, action),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
}
