import SwiftUI

/// The looks. They have the same names and colors as on the PC, in parts/remote.html.
struct Look: Equatable {
    let key: String, name: String
    let paper, card, button, words, gold, soft: Color   // words are the ones on a button
    var icon: String? = nil
    var picture: String? = nil

    static let all: [Look] = [
        Look(key: "clouds", name: "Nebula clouds, from Nebbi", paper: .hex(0x151a50), card: .hex(0x232a72), button: .hex(0x9aa4ff), words: .hex(0x10143f), gold: .hex(0xffd97a), soft: .hex(0xc3ccf6), icon: "AppIconNebbi", picture: "clouds.jpg"),
        Look(key: "nebbi", name: "Nebbi nebula", paper: .hex(0x070a20), card: .hex(0x131b3b), button: .hex(0x14cdcd), words: .hex(0x04202b), gold: .hex(0xffcf3a), soft: .hex(0xb2cbea), icon: "AppIconNebbi"),
        Look(key: "jelx", name: "Jelx purple", paper: .hex(0x1c1139), card: .hex(0x2e1f5e), button: .hex(0xa47bff), words: .hex(0x170b36), gold: .hex(0xffd23f), soft: .hex(0xc5b8ea)),
        Look(key: "dungeon", name: "Misty valley", paper: .hex(0x151a15), card: .hex(0x242b23), button: .hex(0xd6ad66), words: .hex(0x1c1507), gold: .hex(0xf4d181), soft: .hex(0xd6caac), icon: "AppIconValley", picture: "dungeon.jpg"),
        Look(key: "bluemuted", name: "Muted blue", paper: .hex(0x1c2b4a), card: .hex(0x273a60), button: .hex(0x4fb4f5), words: .hex(0x0d1a33), gold: .hex(0xf0cb62), soft: .hex(0xb3c3de)),
        Look(key: "blue", name: "Royal blue", paper: .hex(0x18296a), card: .hex(0x22388a), button: .hex(0x4fb4f5), words: .hex(0x0b173d), gold: .hex(0xf0cb62), soft: .hex(0xb9c8ee)),
        Look(key: "dark", name: "Dark", paper: .hex(0x1f1f1f), card: .hex(0x2a2a2b), button: .hex(0x0067b8), words: .white, gold: .hex(0xffcf3a), soft: .hex(0xa6a6a6)),
    ]
    static let first = all.first { $0.key == "jelx" }!

    static func of(_ key: String) -> Look { all.first { $0.key == key } ?? first }

    /// "own" is what you picked on this phone, or nothing to look like the PC. "look" is what it looks like now.
    static func keep(_ look: String, own: String) {
        guard own.isEmpty || all.contains(where: { $0.key == own }), all.contains(where: { $0.key == look }) else { return }
        UserDefaults.standard.set(own, forKey: "own")
        UserDefaults.standard.set(look, forKey: "look")
    }

    /// The icon goes along with a look, but only when you picked that look yourself. iOS shows a message each time.
    /// iOS can say that it's busy, and then the icon stays the old one. So it tries a few times.
    static func sign(_ tries: Int = 5, again: Bool = false) {
        DispatchQueue.main.async {
            let own = UserDefaults.standard.string(forKey: "own") ?? "", icon = own.isEmpty ? nil : of(own).icon
            guard UIApplication.shared.supportsAlternateIcons, again || UIApplication.shared.alternateIconName != icon else { return }
            UIApplication.shared.setAlternateIconName(icon) { e in
                if e != nil, tries > 1 { DispatchQueue.main.asyncAfter(deadline: .now() + 2) { sign(tries - 1, again: true) } }
                DispatchQueue.main.async { NSLog("icon %@, now %@: %@", icon ?? "first", UIApplication.shared.alternateIconName ?? "first", e.map { String(describing: $0) } ?? "fine") }
            }
        }
    }
}

private extension Color {
    static func hex(_ n: UInt32) -> Color { Color(red: Double(n >> 16 & 255) / 255, green: Double(n >> 8 & 255) / 255, blue: Double(n & 255) / 255) }
}

private struct LookKey: EnvironmentKey { static let defaultValue = Look.first }
extension EnvironmentValues { var look: Look { get { self[LookKey.self] } set { self[LookKey.self] = newValue } } }

/// What's behind everything.
struct Behind: View {
    let look: Look, words: Bool   // is there a lot to read on top of it?
    private let stars: [(Double, Double, Double)] = [(0.12, 0.18, 1.5), (0.78, 0.09, 1.0), (0.64, 0.31, 1.5), (0.33, 0.44, 1.0), (0.88, 0.57, 1.5), (0.19, 0.71, 1.0), (0.52, 0.83, 1.5), (0.42, 0.06, 1.0), (0.07, 0.4, 1.0), (0.7, 0.92, 1.0)]

    init(look: Look, words: Bool) { self.look = look; self.words = words }

    var body: some View {
        GeometryReader { g in
            ZStack {
                look.paper
                if let p = look.picture, let i = UIImage(named: p) {
                    Image(uiImage: i).resizable().scaledToFill().frame(width: g.size.width, height: g.size.height, alignment: .bottom).clipped()
                    look.paper.opacity(words ? 0.66 : look.key == "dungeon" ? 0.55 : 0.4)
                } else if look.key == "nebbi" {
                    RadialGradient(colors: [Color(red: 0.48, green: 0.24, blue: 0.77).opacity(0.55), .clear], center: .init(x: 0.9, y: 0.14), startRadius: 0, endRadius: g.size.height * 0.45)
                    RadialGradient(colors: [Color(red: 0.08, green: 0.66, blue: 0.8).opacity(0.42), .clear], center: .init(x: 0.05, y: 0.6), startRadius: 0, endRadius: g.size.height * 0.45)
                    Canvas { c, s in
                        for (x, y, r) in stars {
                            c.fill(Path(ellipseIn: CGRect(x: x * s.width, y: y * s.height, width: r * 2, height: r * 2)), with: .color(.white.opacity(0.85)))
                        }
                    }
                }
            }
        }
        .ignoresSafeArea().accessibilityHidden(true)
    }
}
