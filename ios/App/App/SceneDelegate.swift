import UIKit
import Capacitor
import WebKit

/// Bridge view controller for the bundled game.
///
/// Customizations so the web content feels like a native app rather than a web page:
/// - disables the scroll view's rubber-band (bounce) effect
/// - paints the web view background with the game's own background color
///   (#f4efdf) so there is no white flash before the page renders
class ViewController: CAPBridgeViewController {
    override func capacitorDidLoad() {
        super.capacitorDidLoad()
        guard let webView = bridge?.webView else { return }
        let gameBackground = UIColor(red: 244.0 / 255.0, green: 239.0 / 255.0, blue: 223.0 / 255.0, alpha: 1.0)
        webView.scrollView.bounces = false
        webView.scrollView.alwaysBounceVertical = false
        webView.scrollView.backgroundColor = gameBackground
        webView.backgroundColor = gameBackground
        webView.isOpaque = false
    }
}

class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options connectionOptions: UIScene.ConnectionOptions) {
        guard let windowScene = scene as? UIWindowScene else { return }

        window = UIWindow(windowScene: windowScene)
        window?.rootViewController = ViewController()
        window?.makeKeyAndVisible()

        SceneDelegateProxy.shared.scene(scene, willConnectTo: session, options: connectionOptions)
    }

    func scene(_ scene: UIScene, openURLContexts URLContexts: Set<UIOpenURLContext>) {
        SceneDelegateProxy.shared.scene(scene, openURLContexts: URLContexts)
    }

    func scene(_ scene: UIScene, continue userActivity: NSUserActivity) {
        SceneDelegateProxy.shared.scene(scene, continue: userActivity)
    }
}
