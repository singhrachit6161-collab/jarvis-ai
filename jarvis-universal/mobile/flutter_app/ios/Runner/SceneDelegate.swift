import Flutter
import UIKit

class SceneDelegate: FlutterSceneDelegate {
  // jarvis:// links from widgets, Shortcuts or other apps
  override func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options connectionOptions: UIScene.ConnectionOptions) {
    super.scene(scene, willConnectTo: session, options: connectionOptions)
    connectionOptions.urlContexts.forEach(handle)
  }

  override func scene(_ scene: UIScene, openURLContexts URLContexts: Set<UIOpenURLContext>) {
    super.scene(scene, openURLContexts: URLContexts)
    URLContexts.forEach(handle)
  }

  override func sceneDidBecomeActive(_ scene: UIScene) {
    super.sceneDidBecomeActive(scene)
    JarvisNative.shared.flushShared()   // App Intents / share extension hand-offs
  }

  private func handle(_ ctx: UIOpenURLContext) {
    if let action = JarvisShared.action(from: ctx.url) { JarvisNative.shared.emit(action) }
  }
}
