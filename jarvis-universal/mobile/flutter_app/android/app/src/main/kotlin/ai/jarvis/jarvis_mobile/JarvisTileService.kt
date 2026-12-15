package ai.jarvis.jarvis_mobile

import android.annotation.SuppressLint
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService

/** Quick Settings tile: one tap opens JARVIS and starts listening. */
class JarvisTileService : TileService() {
    override fun onStartListening() {
        qsTile?.apply {
            state = Tile.STATE_INACTIVE
            label = "JARVIS"
            if (Build.VERSION.SDK_INT >= 29) subtitle = "Tap to talk"
            updateTile()
        }
    }

    @SuppressLint("StartActivityAndCollapseDeprecated")
    override fun onClick() {
        if (Build.VERSION.SDK_INT >= 34) {
            startActivityAndCollapse(JarvisActions.pending(this, JarvisActions.LISTEN, 20))
        } else {
            @Suppress("DEPRECATION")
            startActivityAndCollapse(JarvisActions.intent(this, JarvisActions.LISTEN))
        }
    }
}
