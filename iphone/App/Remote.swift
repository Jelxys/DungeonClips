import CryptoKit
import SwiftUI
import WebKit

/// How it goes with the PC.
enum Line: Equatable {
    case trying, on, away
    case other          // something answers there, but it isn't the PC from the code
    case lost(String)   // the PC doesn't know this phone, with its reason
    case scan           // you want to scan a new code
}

/// The remote itself. Your PC makes this page, so a new version there is a new version here.
struct Remote: UIViewRepresentable {
    let pc: PC
    let once: String?
    @Binding var line: Line

    func makeCoordinator() -> Guard { Guard(self) }

    func makeUIView(context: Context) -> WKWebView {
        let c = WKWebViewConfiguration()
        c.userContentController.add(Weak(context.coordinator), name: "remote")
        let web = WKWebView(frame: .zero, configuration: c)
        web.navigationDelegate = context.coordinator
        web.isOpaque = false
        web.backgroundColor = .clear
        web.scrollView.backgroundColor = .clear
        web.scrollView.contentInsetAdjustmentBehavior = .never   // the page leaves room for the edges itself
        web.allowsLinkPreview = false
        context.coordinator.web = web
        context.coordinator.open()
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) {
        context.coordinator.my = self
        web.isHidden = line == .other   // really gone, so VoiceOver doesn't read it, and it asks that PC nothing. Not while it's loading, because iOS can leave a hidden page hanging
    }

    static func dismantleUIView(_ web: WKWebView, coordinator: Guard) {
        coordinator.web = nil
        web.stopLoading()
        web.configuration.userContentController.removeAllScriptMessageHandlers()
    }

    final class Guard: NSObject, WKNavigationDelegate, WKScriptMessageHandler {
        var my: Remote
        weak var web: WKWebView?
        private var once: String?
        private var strange = false, ended = false
        private var turn = 0   // which try to open the page this is

        init(_ my: Remote) { self.my = my; once = my.once }

        func open() {
            strange = false
            turn += 1
            let this = turn
            DispatchQueue.main.asyncAfter(deadline: .now() + 15) { [weak self] in   // iOS can leave a page hanging without saying so
                guard let self, self.turn == this, self.web != nil, !self.strange, !self.ended else { return }
                NSLog("page: nothing in 15 seconds")
                self.web?.stopLoading()
                self.away()
            }
            let own = UserDefaults.standard.string(forKey: "own") ?? "", c = web?.configuration.userContentController   // the page starts in the look that you picked. Only names from the list ever get in there
            c?.removeAllUserScripts()
            c?.addUserScript(WKUserScript(source: "try { '\(own)' ? localStorage.setItem('look', '\(own)') : localStorage.removeItem('look') } catch { }", injectionTime: .atDocumentStart, forMainFrameOnly: true))
            var u = URLComponents(url: my.pc.address, resolvingAgainstBaseURL: false)!
            u.fragment = once   // this part stays on the phone. The page sends it when it pairs
            web?.load(URLRequest(url: u.url!, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 8))
        }

        private func say(_ l: Line) {
            if ended { return }   // the page can still finish loading after it said that it's over
            switch l { case .lost, .scan: ended = true; default: break }
            DispatchQueue.main.async { if self.web != nil, self.my.line != l { self.my.line = l } }
        }

        /// Nobody can pretend to be your PC: only the exact certificate from the code is good, for the page and for every tap.
        func webView(_ web: WKWebView, didReceive q: URLAuthenticationChallenge, completionHandler done: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
            let s = q.protectionSpace
            guard s.authenticationMethod == NSURLAuthenticationMethodServerTrust, let trust = s.serverTrust else { return done(.cancelAuthenticationChallenge, nil) }
            guard s.host == my.pc.host, s.port == PC.port, let its = (SecTrustCopyCertificateChain(trust) as? [SecCertificate])?.first,
                  SHA256.hash(data: SecCertificateCopyData(its) as Data).map({ String(format: "%02X", $0) }).joined() == my.pc.pin else {
                strange = true
                say(.other)
                return done(.cancelAuthenticationChallenge, nil)
            }
            done(.useCredential, URLCredential(trust: trust))
        }

        func webView(_ web: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler done: @escaping (WKNavigationActionPolicy) -> Void) {
            let u = a.request.url
            done(u?.scheme == "https" && u?.host == my.pc.host && u?.port == PC.port ? .allow : .cancel)
        }

        func webView(_ web: WKWebView, didFinish n: WKNavigation!) {
            once = nil   // the page has it now
            turn += 1
            say(.on)
        }

        func webView(_ web: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) { missed(e) }
        func webView(_ web: WKWebView, didFail n: WKNavigation!, withError e: Error) { missed(e) }

        private func missed(_ e: Error) {
            if strange || (e as NSError).code == NSURLErrorCancelled { return }   // it was this app that stopped it
            away()
        }

        private func away() {
            turn += 1
            say(.away)
            DispatchQueue.main.asyncAfter(deadline: .now() + 3) { [weak self] in if self?.web != nil, self?.strange == false { self?.open() } }
        }

        func webViewWebContentProcessDidTerminate(_ web: WKWebView) { open() }

        func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
            guard m.frameInfo.isMainFrame, let d = m.body as? [String: Any] else { return }
            if d["tap"] != nil { UIImpactFeedbackGenerator(style: .light).impactOccurred() }
            if let look = d["look"] as? String {
                Look.keep(look, own: d["own"] as? String ?? "")
                if d["picked"] != nil { Look.sign() }
            }
            if d["scan"] != nil { say(.scan) }
            if let why = d["lost"] as? String { say(.lost(why)) }
        }
    }

    /// A web view holds on to whoever listens to it, and this breaks that circle.
    final class Weak: NSObject, WKScriptMessageHandler {
        weak var to: Guard?
        init(_ to: Guard) { self.to = to }
        func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) { to?.userContentController(c, didReceive: m) }
    }
}
