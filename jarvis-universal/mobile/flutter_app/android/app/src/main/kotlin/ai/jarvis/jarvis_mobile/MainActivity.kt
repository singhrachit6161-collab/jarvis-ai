package ai.jarvis.jarvis_mobile

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel

/**
 * Bridges Android-only features to Flutter:
 *   MethodChannel "jarvis/native"  - background service, bubble, accessibility, permissions screens
 *   EventChannel  "jarvis/actions" - actions from the tile, bubble, notification buttons and share sheet
 */
class MainActivity : FlutterActivity() {
    private var sink: EventChannel.EventSink? = null
    private val pending = mutableListOf<Map<String, String>>()

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        val messenger = flutterEngine.dartExecutor.binaryMessenger

        EventChannel(messenger, "jarvis/actions").setStreamHandler(object : EventChannel.StreamHandler {
            override fun onListen(arguments: Any?, events: EventChannel.EventSink) {
                sink = events
                pending.forEach { events.success(it) }
                pending.clear()
            }
            override fun onCancel(arguments: Any?) { sink = null }
        })

        MethodChannel(messenger, "jarvis/native").setMethodCallHandler { call, result ->
            when (call.method) {
                "startService" -> { AssistantService.start(this); result.success(true) }
                "stopService" -> { AssistantService.stop(this); result.success(true) }
                "serviceRunning" -> result.success(AssistantService.running)
                "canDrawOverlays" -> result.success(BubbleService.canDraw(this))
                "openOverlaySettings" -> {
                    if (Build.VERSION.SDK_INT >= 23) {
                        startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
                    }
                    result.success(true)
                }
                "showBubble" -> result.success(BubbleService.show(this))
                "hideBubble" -> { BubbleService.hide(this); result.success(true) }
                "bubbleShowing" -> result.success(BubbleService.showing)
                "accessibilityEnabled" -> result.success(JarvisAccessibilityService.enabled(this))
                "openAccessibilitySettings" -> {
                    startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)); result.success(true)
                }
                // "Hey JARVIS" (always-listening wake word, see WakeWordService)
                "startWakeWord" -> result.success(WakeWordService.start(this))
                "stopWakeWord" -> { WakeWordService.stop(this); result.success(true) }
                "wakeWordRunning" -> result.success(WakeWordService.running)
                "wakeWordError" -> result.success(WakeWordService.lastError)
                "pauseWakeWord" -> { WakeWordService.pauseForApp(); result.success(true) }
                "resumeWakeWord" -> { WakeWordService.resumeForApp(); result.success(true) }
                "wakeWordStats" -> result.success(WakeWordService.stats())
                "wakeWordTest" -> { WakeWordService.testMode = call.argument<Boolean>("on") == true; result.success(true) }
                "setWakeSensitivity" -> {
                    WakeWordService.setSensitivity(this, (call.argument<Double>("threshold") ?: 0.35).toFloat()); result.success(true)
                }
                "globalActions" -> result.success(JarvisAccessibilityService.ACTIONS.keys.toList())
                "globalAction" -> {
                    val name = call.argument<String>("name") ?: ""
                    result.success(JarvisAccessibilityService.perform(name))   // null = success
                }
                else -> result.notImplemented()
            }
        }
        handleIntent(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIntent(intent)
    }

    /** Opened by "Hey JARVIS": show over the lock screen and turn the screen on, for this visit only. */
    private fun showOverLockScreen(on: Boolean) {
        if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(on); setTurnScreenOn(on) }
        else {
            @Suppress("DEPRECATION")
            val flags = android.view.WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or android.view.WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON
            if (on) window.addFlags(flags) else window.clearFlags(flags)
        }
    }

    override fun onStop() {
        super.onStop()
        showOverLockScreen(false)   // the next normal visit needs the phone unlocked as usual
    }

    private fun handleIntent(intent: Intent?) {
        if (intent == null) return
        if (intent.getBooleanExtra(WakeWordService.EXTRA_WAKE, false)) {
            intent.removeExtra(WakeWordService.EXTRA_WAKE)
            showOverLockScreen(true)
            getSystemService(android.app.NotificationManager::class.java).cancel(WakeWordService.ALERT_ID)
        }
        val event: Map<String, String>? = when {
            intent.action == Intent.ACTION_SEND && intent.type?.startsWith("text/") == true -> {
                val text = intent.getStringExtra(Intent.EXTRA_TEXT)?.take(8000)
                val subject = intent.getStringExtra(Intent.EXTRA_SUBJECT)
                if (text.isNullOrBlank()) null
                else mapOf("action" to "share", "text" to (if (subject.isNullOrBlank()) text else "$subject\n$text"))
            }
            intent.hasExtra(JarvisActions.EXTRA_ACTION) ->
                mapOf("action" to (intent.getStringExtra(JarvisActions.EXTRA_ACTION) ?: JarvisActions.OPEN))
            else -> null
        }
        // consume so a configuration change does not replay it
        intent.removeExtra(JarvisActions.EXTRA_ACTION)
        if (intent.action == Intent.ACTION_SEND) intent.action = Intent.ACTION_MAIN
        event ?: return
        sink?.success(event) ?: pending.add(event)
    }
}
