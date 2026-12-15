package ai.jarvis.jarvis_mobile

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat

/**
 * Foreground service with a persistent notification ("JARVIS is ready").
 *
 * What it does: keeps the app process alive in the background so the connection to the JARVIS
 * server stays open; commands and notes from your other devices then arrive while the app is not
 * on screen. Its buttons open JARVIS to listen, or trigger the emergency stop.
 *
 * What it does NOT do: it never records audio in the background. Listening only happens after you
 * tap Ask / the tile / the bubble, with the app in front, as Android requires.
 */
class AssistantService : Service() {
    companion object {
        const val CHANNEL = "jarvis_service"
        const val NOTIFICATION_ID = 7101
        const val ACTION_QUIT = "ai.jarvis.QUIT_SERVICE"
        @Volatile var running = false

        fun start(context: Context) {
            val i = Intent(context, AssistantService::class.java)
            if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(i) else context.startService(i)
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, AssistantService::class.java))
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_QUIT) {
            stopSelf()
            return START_NOT_STICKY
        }
        ensureChannel()
        val type = if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0
        ServiceCompat.startForeground(this, NOTIFICATION_ID, buildNotification(), type)
        running = true
        return START_STICKY
    }

    override fun onDestroy() {
        running = false
        super.onDestroy()
    }

    private fun ensureChannel() {
        if (Build.VERSION.SDK_INT < 26) return
        val nm = getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(CHANNEL) == null) {
            nm.createNotificationChannel(
                NotificationChannel(CHANNEL, "JARVIS background", NotificationManager.IMPORTANCE_LOW).apply {
                    description = "Keeps JARVIS connected to your other devices"
                    setShowBadge(false)
                },
            )
        }
    }

    private fun buildNotification(): Notification {
        val quit = android.app.PendingIntent.getService(
            this, 3, Intent(this, AssistantService::class.java).setAction(ACTION_QUIT),
            android.app.PendingIntent.FLAG_IMMUTABLE or android.app.PendingIntent.FLAG_UPDATE_CURRENT,
        )
        return NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_jarvis)
            .setContentTitle("JARVIS is ready")
            .setContentText("Connected to your devices. Tap Ask to talk.")
            .setOngoing(true)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .setContentIntent(JarvisActions.pending(this, JarvisActions.OPEN, 10))
            .addAction(0, "Ask", JarvisActions.pending(this, JarvisActions.LISTEN, 11))
            .addAction(0, "Emergency stop", JarvisActions.pending(this, JarvisActions.STOP, 12))
            .addAction(0, "Turn off", quit)
            .build()
    }
}
