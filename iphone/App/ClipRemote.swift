import AVFoundation
import SwiftUI

@main
struct ClipRemote: App {
    init() {
        if ProcessInfo.processInfo.arguments.contains("-fresh") { PC.saved = nil; Look.keep("jelx", own: "") }   // for the test
    }

    var body: some Scene { WindowGroup { Home().preferredColorScheme(.dark) } }
}

struct Home: View {
    @State private var pc = PC.saved
    @State private var once: String?
    @State private var line = Line.trying
    @State private var turn = 0
    @AppStorage("look") private var key = "jelx"
    @Environment(\.scenePhase) private var phase

    var body: some View {
        let look = Look.of(key)
        ZStack {
            Behind(look: look, words: pc == nil || scanning)
            if let pc, !scanning {
                if line != .other {   // then the page goes away completely, so it asks that PC nothing and VoiceOver doesn't read it. again() opens a new one
                    Remote(pc: pc, once: once, line: $line).id(turn).ignoresSafeArea().opacity(line == .on ? 1 : 0)
                }
                if line != .on { Waiting(line: line, scan: { line = .scan }) }
            } else {
                Connect(words: words, back: pc != nil && line == .scan ? { again() } : nil, use: use)
            }
        }
        .tint(look.gold).environment(\.look, look)
        .onAppear { awake() }
        .onChange(of: line) { _ in awake() }
        .onChange(of: phase) { p in
            guard p == .active else { return }
            if line == .other { again() }   // you can be on another Wi-Fi now
            awake()
        }
    }

    private var scanning: Bool { switch line { case .lost, .scan: return true; default: return false } }
    private var words: String { if case .lost(let w) = line { return w }; return "" }

    private func use(_ code: Code) {
        PC.saved = code.pc
        pc = code.pc
        once = code.once
        again()
    }

    private func again() { line = .trying; turn += 1 }

    /// The screen stays on while the remote is open.
    private func awake() { UIApplication.shared.isIdleTimerDisabled = line == .on }
}

/// When the PC doesn't answer.
struct Waiting: View {
    let line: Line
    let scan: () -> Void
    @Environment(\.look) private var look

    var body: some View {
        VStack(spacing: 14) {
            if line == .other {
                Image(systemName: "exclamationmark.shield").font(.system(size: 44)).foregroundStyle(look.gold)
                Text("This isn't the PC from your code").font(.title2.bold())
                Text("Another device has its address now, or your PC made a new certificate. It does that one time a year. Nothing was sent. On your PC, open Studio, click Phone remote, and scan the new code.").foregroundStyle(look.soft)
            } else {
                ProgressView().controlSize(.large)
                Text(line == .away ? "Can't reach your PC" : "Connecting").font(.title2.bold())
                if line == .away { Text("Is the program open on your PC, and is this phone on the same Wi-Fi? Did your phone ask about your local network? Tap Allow there, or turn it on in Settings, Privacy & Security, Local Network. It tries again by itself.").foregroundStyle(look.soft) }
            }
            if line != .trying { Button("Scan a new code", action: scan).buttonStyle(Big()) }
        }
        .multilineTextAlignment(.center).padding(24).frame(maxWidth: 460)
    }
}

/// Where you connect a PC.
struct Connect: View {
    let words: String
    let back: (() -> Void)?
    let use: (Code) -> Void
    @State private var camera = AVCaptureDevice.authorizationStatus(for: .video)
    @State private var text = ""
    @State private var wrong = ""
    @FocusState private var typing: Bool
    @Environment(\.look) private var look
    @AppStorage("own") private var own = ""

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack {
                    Text("Connect your PC").font(.largeTitle.bold())
                    Spacer()
                    if let back { Button("Back", action: back) }
                    Menu {
                        Picker("How it looks", selection: Binding(get: { own }, set: { Look.keep($0.isEmpty ? look.key : $0, own: $0); Look.sign() })) {
                            Text("Like my PC").tag("")
                            ForEach(Look.all, id: \.key) { Text($0.name).tag($0.key) }
                        }
                    } label: { Image(systemName: "paintpalette.fill").font(.title3).frame(width: 44, height: 44).background(look.card, in: Circle()) }
                    .accessibilityLabel("Change how it looks")
                }
                if !words.isEmpty { Text(words).foregroundStyle(look.gold) }
                Text("1. Put this phone on the same Wi-Fi as your PC.\n2. On your PC, open **Studio** and click **Phone remote**.\n3. Click **App** there, and scan the code.")
                eye
                if !wrong.isEmpty { Text(wrong).foregroundStyle(look.gold).accessibilityIdentifier("wrong") }
                Text("Can't scan it? Click **Copy it as text** on your PC, send it to yourself, and paste it here.").font(.callout).foregroundStyle(look.soft)
                HStack {
                    TextField("The text from your PC", text: $text).textInputAutocapitalization(.never).autocorrectionDisabled().focused($typing).submitLabel(.go).onSubmit { take(text) }
                        .padding(12).background(look.card, in: RoundedRectangle(cornerRadius: 10))
                    Button("Connect") { take(text) }.buttonStyle(Big()).disabled(text.isEmpty)
                }
            }
            .padding(20).frame(maxWidth: 560).frame(maxWidth: .infinity)
        }
        .clipped()   // so the words don't go behind the clock
        .scrollDismissesKeyboard(.interactively)
    }

    @ViewBuilder private var eye: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 16).fill(look.card)
            switch camera {
            case .authorized: Scanner(found: take).clipShape(RoundedRectangle(cornerRadius: 16)).accessibilityLabel("Camera. Point it at the code on your PC")
            case .notDetermined: Button("Scan the code") { AVCaptureDevice.requestAccess(for: .video) { _ in DispatchQueue.main.async { camera = AVCaptureDevice.authorizationStatus(for: .video) } } }.buttonStyle(Big())
            default:
                VStack(spacing: 12) {
                    Text("This app may not use your camera.")
                    Button("Open Settings") { UIApplication.shared.open(URL(string: UIApplication.openSettingsURLString)!) }.buttonStyle(Big())
                }.padding()
            }
        }
        .aspectRatio(1.25, contentMode: .fit)
    }

    private func take(_ t: String) {
        do {
            let c = try Code(t)
            wrong = ""
            typing = false
            use(c)
        } catch Code.Wrong.browser {
            wrong = "That's the code for a browser. On your PC, click App above the code, and scan that one."
        } catch {
            wrong = "That isn't the code from Phone remote on your PC."
        }
    }
}

struct Big: ButtonStyle {
    @Environment(\.isEnabled) private var on
    @Environment(\.look) private var look

    func makeBody(configuration c: Configuration) -> some View {
        c.label.fontWeight(.semibold).foregroundStyle(look.words).padding(.horizontal, 18).padding(.vertical, 12)
            .background(look.button.opacity(c.isPressed ? 0.7 : on ? 1 : 0.4), in: RoundedRectangle(cornerRadius: 10))
    }
}
