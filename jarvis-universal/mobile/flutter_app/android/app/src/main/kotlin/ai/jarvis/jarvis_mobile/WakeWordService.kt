package ai.jarvis.jarvis_mobile

import android.Manifest
import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.ToneGenerator
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.os.SystemClock
import android.provider.Settings
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat

/**
 * "Hey JARVIS" — optional, off by default, turned on by you in Settings > This phone.
 *
 * While on, Android shows a permanent "Listening for Hey JARVIS" notification (it requires one for
 * any app that uses the microphone in the background). The microphone audio is analysed on the
 * phone by [HeyJarvisDetector], 80 ms at a time, and thrown away: nothing is recorded, stored or
 * sent until you say "Hey JARVIS". Then JARVIS beeps and opens (also over the lock screen) to
 * listen for your command, using the normal voice flow of the app.
 *
 * The detector pauses while the app itself is listening, so the two never fight for the mic.
 * Turn it off from the notification, or in the app.
 */
class WakeWordService : Service() {
    companion object {
        private const val TAG = "JarvisWake"
        const val CHANNEL = "jarvis_wake"
        const val CHANNEL_ALERT = "jarvis_wake_alert"
        const val NOTIFICATION_ID = 7102
        const val ALERT_ID = 7103
        const val ACTION_QUIT = "ai.jarvis.WAKE_QUIT"
        const val ACTION_PAUSE = "ai.jarvis.WAKE_PAUSE"      // from the notification: pause until "Resume"
        const val ACTION_RESUME = "ai.jarvis.WAKE_RESUME"
        const val EXTRA_WAKE = "ai.jarvis.FROM_WAKE"
        /** Score needed to wake. 0.5 = openWakeWord default; lower wakes more easily (and more often by mistake). */
        @Volatile var threshold = 0.35f
        private const val AUTO_RESUME_MS = 45_000L         // if the app never says it is done listening

        @Volatile var running = false
        // Live numbers for the app's "Test Hey JARVIS" screen
        @Volatile var level = 0f            // microphone loudness 0..1
        @Volatile var score = 0f            // highest "hey jarvis" score since the app last asked, 0..1
        @Volatile var detections = 0
        @Volatile var listening = false     // the microphone is open right now
        /** While the app's test screen is open, a detection is only counted (JARVIS does not open). */
        @Volatile var testMode = false

        fun setSensitivity(ctx: Context, t: Float) {
            threshold = t.coerceIn(0.05f, 0.9f)
            prefs(ctx).edit().putFloat("threshold", threshold).apply()
        }

        fun stats(): Map<String, Any?> {
            val peak = score
            score = 0f
            return statsWith(peak)
        }
        private fun statsWith(peak: Float): Map<String, Any?> = mapOf(
            "running" to running, "listening" to listening, "level" to level.toDouble(), "score" to peak.toDouble(),
            "threshold" to threshold.toDouble(), "detections" to detections, "error" to lastError,
        )
        @Volatile var lastError: String? = null
        @Volatile private var service: WakeWordService? = null

        // Crash guard: set while the wake-word engine starts, cleared once it has processed audio.
        // If it is still set on the next start, the engine crashed the app last time: do not start
        // again (the app would close every time it opens), and say why instead.
        private const val PREFS = "jarvis_wake"
        private const val STARTING = "engine_starting"
        private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

        fun hasMic(ctx: Context) =
            ContextCompat.checkSelfPermission(ctx, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

        /** Must be called while the app is on screen (Android does not let the mic start from the background). */
        fun start(ctx: Context): Boolean {
            threshold = prefs(ctx).getFloat("threshold", threshold)
            if (!hasMic(ctx)) { lastError = "Microphone permission is not granted."; return false }
            if (prefs(ctx).getBoolean(STARTING, false)) {
                prefs(ctx).edit().putBoolean(STARTING, false).commit()
                lastError = "Hey JARVIS stopped unexpectedly last time on this phone, so it was turned off. Turn it on again to retry."
                return false
            }
            val i = Intent(ctx, WakeWordService::class.java)
            return try {
                if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i) else ctx.startService(i)
                true
            } catch (e: Exception) { lastError = e.message; false }
        }

        fun stop(ctx: Context) { ctx.stopService(Intent(ctx, WakeWordService::class.java)) }

        /** The app is about to listen / has finished listening (called from Flutter). */
        fun pauseForApp() { service?.holdUntil(SystemClock.elapsedRealtime() + AUTO_RESUME_MS) }
        fun resumeForApp() { service?.holdUntil(0) }
    }

    @Volatile private var holdUntil = 0L          // detector paused until this time (0 = listening)
    @Volatile private var userPaused = false
    @Volatile private var quit = false
    private var thread: Thread? = null
    private var wakeLock: PowerManager.WakeLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_QUIT -> { stopSelf(); return START_NOT_STICKY }
            ACTION_PAUSE -> { userPaused = true; notifyState(); return START_STICKY }
            ACTION_RESUME -> { userPaused = false; holdUntil = 0; notifyState(); return START_STICKY }
        }
        ensureChannels()
        val type = if (Build.VERSION.SDK_INT >= 30) ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE else 0
        try {
            ServiceCompat.startForeground(this, NOTIFICATION_ID, buildNotification(), type)
        } catch (e: Exception) {
            // Android 14+: a microphone service cannot be (re)started while the app is in the background.
            lastError = "Open JARVIS once to turn Hey JARVIS back on (${e.javaClass.simpleName})."
            Log.w(TAG, "startForeground failed", e)
            stopSelf(); return START_NOT_STICKY
        }
        if (thread == null) {
            service = this
            running = true
            lastError = null
            quit = false
            wakeLock = (getSystemService(POWER_SERVICE) as PowerManager)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "jarvis:wakeword").apply { setReferenceCounted(false); acquire() }
            thread = Thread(::loop, "hey-jarvis").apply { priority = Thread.NORM_PRIORITY; start() }
        }
        return START_STICKY
    }

    override fun onDestroy() {
        quit = true
        thread?.interrupt()
        thread = null
        running = false
        listening = false
        if (service === this) service = null
        wakeLock?.let { if (it.isHeld) it.release() }
        super.onDestroy()
    }

    fun holdUntil(t: Long) { holdUntil = t }

    private fun paused() = userPaused || SystemClock.elapsedRealtime() < holdUntil

    @SuppressLint("MissingPermission")   // checked in start()
    private fun loop() {
        prefs(this).edit().putBoolean(STARTING, true).commit()
        var engineOk = false
        val detector = try {
            HeyJarvisDetector(asset("melspectrogram.onnx"), asset("embedding_model.onnx"), asset("hey_jarvis_v0.1.onnx"))
        } catch (e: Throwable) {
            lastError = "Wake word model failed to load: ${e.message}"
            Log.e(TAG, "model", e)
            prefs(this).edit().putBoolean(STARTING, false).commit()
            stopSelf(); return
        }
        val frame = ShortArray(HeyJarvisDetector.FRAME)
        val minBuf = AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        var rec: AudioRecord? = null
        try {
            while (!quit) {
                if (paused()) {
                    // release the microphone so the app's own listening (or another app) can use it
                    rec?.run { stop(); release() }; rec = null
                    listening = false; level = 0f
                    Thread.sleep(250); continue
                }
                if (rec == null) {
                    rec = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, 16000, AudioFormat.CHANNEL_IN_MONO,
                        AudioFormat.ENCODING_PCM_16BIT, maxOf(minBuf, HeyJarvisDetector.FRAME * 4))
                    if (rec.state != AudioRecord.STATE_INITIALIZED) {
                        lastError = "The microphone is busy."; rec.release(); rec = null; Thread.sleep(2000); continue
                    }
                    rec.startRecording()
                    detector.reset()
                    listening = true
                }
                var got = 0
                while (got < frame.size && !quit) {
                    val n = rec.read(frame, got, frame.size - got)
                    if (n <= 0) break
                    got += n
                }
                if (got < frame.size) { rec.run { stop(); release() }; rec = null; listening = false; Thread.sleep(500); continue }
                var sum = 0.0
                for (v in frame) sum += v.toDouble() * v
                level = (Math.sqrt(sum / frame.size) / 8000.0).toFloat().coerceIn(0f, 1f)
                val s = detector.process(frame)
                if (s > score) score = s
                if (!engineOk) { engineOk = true; prefs(this).edit().putBoolean(STARTING, false).apply() }
                if (s >= threshold && testMode) {
                    detections++
                    detector.reset()           // count once per phrase
                    continue
                }
                if (s >= threshold) {
                    detections++
                    holdUntil = SystemClock.elapsedRealtime() + AUTO_RESUME_MS
                    rec.run { stop(); release() }; rec = null
                    listening = false; level = 0f
                    onWake()
                }
            }
        } catch (_: InterruptedException) {
        } catch (e: Throwable) {
            lastError = e.message; Log.e(TAG, "loop", e)
        } finally {
            rec?.run { try { stop() } catch (_: Exception) {}; release() }
            detector.close()
        }
    }

    private fun asset(name: String) = assets.open("wakeword/$name").use { it.readBytes() }

    /** "Hey JARVIS" heard: beep, then open JARVIS listening (over the lock screen too). */
    private fun onWake() {
        Log.i(TAG, "wake word")
        try {
            val tone = ToneGenerator(AudioManager.STREAM_NOTIFICATION, 80)
            tone.startTone(ToneGenerator.TONE_PROP_BEEP2, 180); Thread.sleep(220); tone.release()
        } catch (_: Exception) {}
        val open = Intent(this, MainActivity::class.java)
            .putExtra(JarvisActions.EXTRA_ACTION, JarvisActions.LISTEN)
            .putExtra(EXTRA_WAKE, true)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)
        // Android lets a background app open its screen only with "Display over other apps";
        // otherwise a full-screen notification opens it on the lock screen, or shows "Tap to talk".
        val direct = Build.VERSION.SDK_INT < 29 || Settings.canDrawOverlays(this)
        if (direct) {
            try { startActivity(open); return } catch (e: Exception) { Log.w(TAG, "startActivity", e) }
        }
        val pi = PendingIntent.getActivity(this, 20, open, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val n = NotificationCompat.Builder(this, CHANNEL_ALERT)
            .setSmallIcon(R.drawable.ic_jarvis)
            .setContentTitle("Yes, Sir?")
            .setContentText("Tap to talk to JARVIS")
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_CALL)
            .setAutoCancel(true)
            .setTimeoutAfter(15_000)
            .setContentIntent(pi)
            .setFullScreenIntent(pi, true)
            .build()
        getSystemService(NotificationManager::class.java).notify(ALERT_ID, n)
    }

    private fun ensureChannels() {
        if (Build.VERSION.SDK_INT < 26) return
        val nm = getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(CHANNEL) == null) {
            nm.createNotificationChannel(NotificationChannel(CHANNEL, "Hey JARVIS", NotificationManager.IMPORTANCE_LOW).apply {
                description = "Shown while JARVIS listens for \"Hey JARVIS\""; setShowBadge(false)
            })
        }
        if (nm.getNotificationChannel(CHANNEL_ALERT) == null) {
            nm.createNotificationChannel(NotificationChannel(CHANNEL_ALERT, "Hey JARVIS: wake up", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "Opens JARVIS when you say \"Hey JARVIS\""; setSound(null, null)
            })
        }
    }

    private fun notifyState() {
        getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, buildNotification())
    }

    private fun buildNotification(): Notification {
        fun svc(action: String, code: Int) = PendingIntent.getService(this, code,
            Intent(this, WakeWordService::class.java).setAction(action), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val b = NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_jarvis)
            .setContentTitle(if (userPaused) "Hey JARVIS is paused" else "Listening for \"Hey JARVIS\"")
            .setContentText(if (userPaused) "Tap Resume to turn it back on." else "Audio stays on this phone until you say Hey JARVIS.")
            .setOngoing(true)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .setContentIntent(JarvisActions.pending(this, JarvisActions.OPEN, 21))
        if (userPaused) b.addAction(0, "Resume", svc(ACTION_RESUME, 22)) else b.addAction(0, "Pause", svc(ACTION_PAUSE, 23))
        return b.addAction(0, "Turn off", svc(ACTION_QUIT, 24)).build()
    }
}
