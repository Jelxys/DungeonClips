import XCTest

/// Goes through the whole app like a person would, with the real phone server on the other side. test/pc.py is the PC.
final class RemoteTests: XCTestCase {
    let app = XCUIApplication()

    override func setUp() { continueAfterFailure = false; get("on") }

    @discardableResult func get(_ what: String) -> String {
        let done = expectation(description: what)
        var out = ""
        URLSession.shared.dataTask(with: URL(string: "http://127.0.0.1:8500/\(what)")!) { d, _, _ in out = d.flatMap { String(data: $0, encoding: .utf8) } ?? ""; done.fulfill() }.resume()
        wait(for: [done], timeout: 30)
        return out
    }

    func picture(_ name: String) {
        let a = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        a.name = name
        a.lifetime = .keepAlways
        add(a)
    }

    func start(_ fresh: Bool = true) {
        app.launchArguments = fresh ? ["-fresh"] : []
        app.launch()
    }

    func connect(_ code: String) {
        let f = app.textFields["The text from your PC"]
        XCTAssert(f.waitForExistence(timeout: 20))
        f.tap()
        f.typeText(code + "\n")
    }

    func see(_ words: String, _ s: TimeInterval = 20, line: UInt = #line) {
        let q = app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", words)).firstMatch
        if !q.waitForExistence(timeout: s) { picture("not there: " + words); XCTFail("Not there: \(words)\n" + app.debugDescription, line: line) }
    }

    func button(_ name: String) -> XCUIElement { app.webViews.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", name)).firstMatch }

    func test1Everything() {
        start()
        picture("1 connect")
        connect(get("code"))
        scenes()
        picture("2 scenes")
        button("Gameplay").tap()
        see("Gameplay on now")   // iOS calls a button that's pressed in a switch, so this isn't in buttons
        XCTAssert(get("did").contains(#"["SetCurrentProgramScene", {"sceneName": "Gameplay"}]"#))
        button("Effects").tap()
        see("Snow")
        button("Rain").tap()
        sleep(2)
        picture("3 effects")
        XCTAssert(get("did").contains(#""Rain""#))
        button("Music").tap()
        see("Song")
        see("Tavern night")
        see("Up next")
        button("Fights").tap()   // a playlist
        sleep(2)
        XCTAssert(get("did").contains(#"{"action": "category", "value": "Fights"}"#))
        picture("4 music")
        button("Chat").tap()
        see("Hello from Twitch")
        see("Hello from TikTok")
        picture("4 chat")
        button("Avatar").tap()
        see("Angry")
        picture("4 avatar")
        button("Alerts").tap()
        see("Follow")
        picture("4 alerts")
        button("Actions").tap()
        see("Confetti")
        button("Confetti").tap()
        sleep(1)
        XCTAssert(get("did").contains(#""Confetti""#))
        // it stays connected when you open it again
        app.terminate()
        start(false)
        see("Confetti")
        // the PC goes away, and comes back
        get("off")
        see("Can't reach your PC", 30)
        picture("5 away")
        get("on")
        see("Confetti", 40)
        app.terminate()
        // and it opens while the PC is away
        get("off")
        start(false)
        see("Can't reach your PC", 30)
        picture("6 opens while away")
        get("on")
        see("Confetti", 40)
        // another certificate on the same address
        get("renew")
        see("This isn't the PC from your code", 40)
        picture("7 another PC")
        sleep(8)   // the page behind it would have made its own button by now
        let scan = app.buttons.matching(NSPredicate(format: "label == 'Scan a new code'"))
        let n = scan.count
        scan.allElementsBoundByIndex.first { $0.isHittable }!.tap()
        connect(get("code"))
        see("Confetti", 30)
        XCTAssertEqual(n, 1, "The page behind it has to be hidden for VoiceOver too")
    }

    func test2WrongCodes() {
        start()
        connect("hello")
        see("That isn't the code from Phone remote")
        app.terminate()
        start()
        connect(get("browser"))
        see("That's the code for a browser")
        picture("8 wrong code")
        app.terminate()
        start()
        let before = get("did")
        connect(get("wrong"))
        see("This isn't the PC from your code", 30)
        XCTAssertEqual(before, get("did"))
        app.terminate()
        start()
        let once = get("code")
        connect(once)
        scenes()
        app.terminate()
        start()   // it forgot the PC, but the page still knows its own key. So a used code does no harm
        connect(once)
        scenes()
    }

    /// iOS says something when the icon changes. The one on a Mac can't always show that, so app.log has what happened.
    func ok() {
        let end = Date().addingTimeInterval(12)
        while Date() < end {
            for a in [app, XCUIApplication(bundleIdentifier: "com.apple.springboard")] {
                let b = a.alerts.buttons["OK"]
                if b.waitForExistence(timeout: 1) { b.tap(); return }
            }
        }
    }

    /// The remote remembers the tab from the last time.
    func scenes(line: UInt = #line) {
        let b = button("Scenes")
        XCTAssert(b.waitForExistence(timeout: 30), line: line)
        b.tap()
        see("Be right back", line: line)
    }

    func test4Looks() {
        start()
        app.buttons["Change how it looks"].tap()   // before there's a PC
        app.buttons["Nebula clouds, from Nebbi"].tap()
        ok()
        sleep(1)
        picture("10 Nebbi's clouds, connect")
        XCUIDevice.shared.press(.home)
        sleep(2)
        picture("10 icon of Nebbi's clouds")
        app.activate()
        connect(get("code"))
        scenes()
        picture("11 Nebbi's clouds")
        button("Change how it looks").tap()   // and on the remote itself
        see("Like my PC")
        picture("12 looks")
        button("Nebbi nebula").tap()
        sleep(1)
        picture("13 Nebbi nebula")
        get("off")
        see("Can't reach your PC", 30)
        picture("14 Nebbi nebula, away")
        get("on")
        see("Be right back", 40)   // the page opens again, and it's still Nebbi's look
        picture("15 Nebbi nebula again")
        button("Change how it looks").tap()
        button("Misty valley").tap()
        ok()
        sleep(1)
        picture("16 Misty valley")
        XCUIDevice.shared.press(.home)
        sleep(2)
        picture("17 home screen")
    }

    func test3Sideways() {
        start()
        connect(get("code"))
        scenes()
        XCUIDevice.shared.orientation = .landscapeLeft
        sleep(2)
        picture("9 sideways")
        XCUIDevice.shared.orientation = .portrait
    }
}
