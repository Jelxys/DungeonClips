import Foundation

/// The PC that this phone belongs to: its address at home, and the fingerprint of the one certificate that it may show.
struct PC: Codable, Equatable {
    let host: String
    let pin: String
    static let port = 8392

    var address: URL { URL(string: "https://\(host):\(PC.port)/")! }

    static var saved: PC? {
        get { UserDefaults.standard.data(forKey: "pc").flatMap { try? JSONDecoder().decode(PC.self, from: $0) } }
        set { UserDefaults.standard.set(newValue.flatMap { try? JSONEncoder().encode($0) }, forKey: "pc") }
    }
}

/// What the code on the PC says: https://address:8392|fingerprint|a code that works one time.
/// The DM made this way to pair, for Stream Remote.
struct Code: Equatable {
    let pc: PC
    let once: String

    enum Wrong: Error { case browser, other }

    init(_ text: String) throws {
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        let parts = text.split(separator: "|", omittingEmptySubsequences: false).map(String.init)
        guard parts.count == 3 else { throw text.hasPrefix("https://") && text.contains(":\(PC.port)/#") ? Wrong.browser : Wrong.other }
        guard let url = URLComponents(string: parts[0]), url.scheme == "https", url.port == PC.port, url.path.isEmpty, url.query == nil, url.fragment == nil, url.user == nil,
              let host = url.host, Code.home(host),
              parts[1].range(of: "^[0-9A-F]{64}$", options: .regularExpression) != nil,
              parts[2].range(of: "^[A-Za-z0-9_-]{22}$", options: .regularExpression) != nil else { throw Wrong.other }
        pc = PC(host: host, pin: parts[1])
        once = parts[2]
    }

    /// Only an address that a home network gives out.
    static func home(_ host: String) -> Bool {
        let n = host.split(separator: ".", omittingEmptySubsequences: false).map { $0.count < 4 && !($0.count > 1 && $0.hasPrefix("0")) ? UInt8($0) : nil }
        guard n.count == 4, let a = n[0], let b = n[1], n[2] != nil, let d = n[3], d != 0, d != 255 else { return false }
        return a == 10 || a == 172 && (16...31).contains(b) || a == 192 && b == 168
    }
}
