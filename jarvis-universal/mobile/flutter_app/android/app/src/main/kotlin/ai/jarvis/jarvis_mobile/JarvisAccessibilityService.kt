package ai.jarvis.jarvis_mobile

import android.accessibilityservice.AccessibilityService
import android.content.Context
import android.os.Build
import android.provider.Settings
import android.view.accessibility.AccessibilityEvent

/**
 * OPTIONAL. Only active if the user turns it on in Settings > Accessibility after reading the
 * in-app explanation. It performs only Android "global actions" (Back, Home, Recents,
 * notifications, quick settings, lock screen, screenshot) when JARVIS is asked to.
 * It does not read screen content (canRetrieveWindowContent=false), type, or tap anywhere.
 * Every use still goes through the app's automation switch and confirmation for remote commands.
 */
class JarvisAccessibilityService : AccessibilityService() {
    companion object {
        @Volatile var instance: JarvisAccessibilityService? = null

        val ACTIONS: Map<String, Int> = buildMap {
            put("back", GLOBAL_ACTION_BACK)
            put("home", GLOBAL_ACTION_HOME)
            put("recents", GLOBAL_ACTION_RECENTS)
            put("notifications", GLOBAL_ACTION_NOTIFICATIONS)
            put("quick_settings", GLOBAL_ACTION_QUICK_SETTINGS)
            if (Build.VERSION.SDK_INT >= 28) {
                put("lock_screen", GLOBAL_ACTION_LOCK_SCREEN)
                put("screenshot", GLOBAL_ACTION_TAKE_SCREENSHOT)
            }
        }

        fun enabled(context: Context): Boolean {
            val list = Settings.Secure.getString(context.contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES) ?: return false
            return list.split(':').any { it.endsWith("/${JarvisAccessibilityService::class.java.name}") || it.endsWith("/.JarvisAccessibilityService") }
        }

        /** Returns null on success, or a reason it could not run. */
        fun perform(name: String): String? {
            val action = ACTIONS[name] ?: return "Unknown action '$name'."
            val svc = instance ?: return "Accessibility access is off. Turn it on in Settings > Accessibility > JARVIS."
            return if (svc.performGlobalAction(action)) null else "Android refused the action."
        }
    }

    override fun onServiceConnected() {
        instance = this
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {}   // events are not read
    override fun onInterrupt() {}

    override fun onDestroy() {
        instance = null
        super.onDestroy()
    }
}
