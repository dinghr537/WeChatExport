// Run by build.sh in its isolated stage with a generated MediaDemo.
import Foundation
import AVFoundation
import SQLite3
import SwiftUI

@main @MainActor
struct WorkflowTests {
    static func expect(_ ok: Bool, _ step: String) {
        guard ok else {
            print("FAIL app workflow · " + step)
            exit(1)
        }
    }

    static func wait(_ model: Model, _ step: String, checkSpace: Bool = false) async throws {
        for _ in 0..<3000 {
            if !model.busy && (!checkSpace || model.destinationStatus != nil) { break }
            try await Task.sleep(nanoseconds: 10_000_000)
        }
        expect(!model.busy && model.control == nil, step + " timed out")
        if checkSpace { expect(model.destinationStatus != nil, step + " capacity check") }
    }

    static func settle(_ browser: ChatBrowser, stale: Bool = false) async throws {
        for _ in 0..<1500 {
            if browser.loading == nil && browser.extending == nil { break }
            try await Task.sleep(nanoseconds: 10_000_000)
        }
        expect(browser.loading == nil && browser.extending == nil && browser.stale == stale, "browser state")
        if !stale { expect(browser.failure == nil, "read-only browser reply") }
    }

    // Used only on the fresh SecondDevice copy of the synthetic fixture.
    static func prepareSecondDevice(in copy: URL, tone: URL) throws {
        var db: OpaquePointer?
        let manifest = copy.appendingPathComponent("Manifest.db")
        expect(sqlite3_open_v2(manifest.path, &db, SQLITE_OPEN_READONLY, nil) == SQLITE_OK, "sample manifest")
        defer { sqlite3_close(db) }
        var statement: OpaquePointer?
        let sql = """
            SELECT fileID,relativePath FROM Files
            WHERE relativePath LIKE '%/603.pic_hd' OR relativePath LIKE '%/603.pic' OR relativePath LIKE '%/608.aud'
            """
        expect(sqlite3_prepare_v2(db,sql,-1,&statement,nil) == SQLITE_OK, "sample photo query")
        defer { sqlite3_finalize(statement) }
        var count = 0
        while sqlite3_step(statement) == SQLITE_ROW {
            let id = String(cString: sqlite3_column_text(statement, 0))
            expect(id.count == 40 && id.allSatisfy(\.isHexDigit), "sample photo id")
            let file = copy.appendingPathComponent(String(id.prefix(2))).appendingPathComponent(id)
            if String(cString: sqlite3_column_text(statement, 1)).hasSuffix(".aud") {
                try Data(contentsOf: tone).write(to: file, options: .atomic)
            } else {
                // Identifiable BMP header, but not a decodable image.
                try Data("BMtruncated-file".utf8).write(to: file, options: .atomic)
            }
            count += 1
        }
        expect(count == 3, "damage original and medium, preserve thumbnail and install SILK sample")
    }

    static func started(_ chat: ChatBrowser, _ label: String) async throws {
        let playback = chat.playback
        for _ in 0..<1000 {
            if playback.clock.elapsed > 0.15 || playback.state == .failed { break }
            try await Task.sleep(nanoseconds: 15_000_000)
        }
        expect(playback.state == .playing && playback.clock.elapsed > 0.15, label + " playback time advances")
        expect(playback.player?.isMuted == true, "tests keep audio muted")
        expect(playback.player?.currentItem?.asset.referenceRestrictions.contains(.forbidAll) == true,
               "disallow all external media references")
    }

    static func checkPlayback(_ chat: ChatBrowser) async throws {
        let records = chat.current!.result.messages
        let voice = records.first { $0.kind == .audio }!
        let video = records.first { $0.kind == .video }!
        expect(voice.duration == 3 && video.duration == 3, "voice and video durations")
        let poster = try await chat.session.poster(video.id)
        expect(poster.pixels != nil && poster.reason == nil, "video has a real cover and a movie")
        let playback = chat.playback
        chat.play(voice)
        chat.play(voice)
        try await Task.sleep(nanoseconds: 80_000_000)
        expect(playback.state == .idle && playback.player == nil, "cancel before first sample")
        chat.play(voice)
        try await started(chat,"voice")
        chat.play(voice)
        let pausedAt = playback.clock.elapsed
        try await Task.sleep(nanoseconds: 280_000_000)
        expect(playback.state == .paused && playback.clock.elapsed == pausedAt, "voice pauses")
        chat.play(voice)
        expect(playback.state == .playing, "voice resumes")
        let previous = playback.player
        chat.play(video)
        expect(previous?.currentItem == nil && chat.covered, "opening video tears down voice")
        try await started(chat,"video")
        let output = AVPlayerItemVideoOutput(pixelBufferAttributes: nil)
        let item = playback.player!.currentItem!
        item.add(output)
        var frame = false
        for _ in 0..<100 {
            try await Task.sleep(nanoseconds: 20_000_000)
            if let pixels = output.copyPixelBuffer(forItemTime: item.currentTime(), itemTimeForDisplay: nil) {
                frame = CVPixelBufferGetWidth(pixels) > 50 && CVPixelBufferGetHeight(pixels) > 50
                break
            }
        }
        item.remove(output)
        expect(frame,"video has a decoded frame")
        playback.toggle()
        playback.seek(to: 1.25)
        try await Task.sleep(nanoseconds: 200_000_000)
        expect(playback.state == .paused && abs(item.currentTime().seconds - 1.25) < 0.1, "seek paused video")
        playback.toggle()
        expect(chat.back() && !chat.covered && playback.player == nil, "close video, stay in conversation")
        chat.search(kind: .audio)
        try await settle(chat)
        chat.play(chat.current!.result.messages[0])
        try await started(chat,"search voice")
        chat.context(chat.current!.result.messages[0])
        try await settle(chat)
        expect(playback.state == .idle && chat.inContext && chat.current?.focus == voice.id,
               "voice stops on context jump")
        chat.returnToResults()
        chat.reset()
        try await settle(chat)
        print("PASS native voice, pause/resume, video decode, seek, stop and context")
    }

    static func checkBrowsing(_ model: Model, first: Chat) async throws {
        model.browse(first, photos: true)
        let gallery = ChatBrowser(target: model.browser!)
        gallery.start()
        gallery.stop()
        expect(gallery.loading == nil && gallery.current == nil, "stop before loading a gallery")
        gallery.retry()
        try await settle(gallery)
        expect(gallery.current?.result.total == 2 && gallery.showingPhotos, "open directly to images")
        let small = try await gallery.session.image(1, large: true)
        let absent = try await gallery.session.image(2, large: false)
        expect(small.pixels != nil && small.thumbnail && absent.reason != nil, "thumbnail and missing image")
        gallery.visiblePhotos([1], in: gallery.current!.id)
        expect(gallery.currentPhoto?.id == 1, "space opens a photo in the viewport")
        gallery.visiblePhotos([2,1], in: gallery.current!.id)
        gallery.openPhoto(gallery.current!.pictures.first!)
        expect(gallery.picturePosition == "1 / 2", "photo number in gallery")
        gallery.movePhoto(1)
        expect(gallery.picture?.id == 1 && gallery.picturePosition == "2 / 2" && !gallery.canMovePhoto(1),
               "gallery navigation")
        expect(gallery.back() && !gallery.covered && gallery.selectedPhoto == 1, "close only the preview")
        gallery.openPhoto(gallery.current!.pictures.last!)
        gallery.context(gallery.picture!)
        try await settle(gallery)
        expect(gallery.current?.focus == 1 && gallery.current?.result.total == 6, "image in original conversation")
        expect(gallery.backLabel == "返回图片列表", "one clear way back from context")
        gallery.openPhoto(gallery.current!.result.messages[1])
        expect(gallery.picturePosition == "1 / 2", "inline order follows the timeline")
        gallery.movePhoto(1)
        expect(gallery.picture?.id == 2 && !gallery.canMovePhoto(1), "inline photo order")
        expect(gallery.back() && gallery.inContext && !gallery.covered, "preview back preserves context")
        expect(gallery.back() && !gallery.back(), "second back to pictures, then the chat list")
        expect(gallery.current?.focus == 1 && gallery.showingPhotos, "restore gallery position")
        gallery.close()
        await gallery.session.finish()
        model.browser = nil
        let group = model.sessions.first { $0.count == 612 }!
        model.browse(group)
        let chat = ChatBrowser(target: model.browser!)
        chat.start()
        try await settle(chat)
        expect(chat.current?.result.messages.last?.id == 611, "latest messages")
        try await checkPlayback(chat)
        chat.openPhoto(chat.current!.pictures.first!)
        expect(chat.picturePosition == "1 / 1" && !chat.canMovePhoto(1), "stickers are not mixed with photos")
        chat.dismissPreview()
        let scrollID = chat.current!.id
        expect(chat.current!.displayNumber == 13 && chat.current!.number(at: 1) == 12, "oldest to newest page order")
        for number in 1...5 {
            chat.extend(to: number)
            try await settle(chat)
            chat.visiblePage(number, in: scrollID)
            let page = chat.current!
            expect(page.id == scrollID && page.result.page == number, "scroll without rebuilding the view")
            let merged = page.sections.flatMap { $0.messages.map(\.id) }
            expect(page.sections.count <= 3 && merged == Array(merged.first!...merged.last!), "bounded continuous history")
        }
        chat.turnPage(1)
        try await settle(chat)
        expect(chat.current?.result.page == 4 && chat.current?.sections.count == 1, "page ahead stays chronological")
        chat.visiblePage(0, in: scrollID)
        expect(chat.current?.result.page == 4, "ignore late scroll reports")
        chat.goToPage(12)
        try await settle(chat)
        expect(chat.current?.result.messages.first?.id == 0, "first messages")
        let oldestPage = chat.current?.id
        chat.editKeyword("")
        try await settle(chat)
        expect(chat.current?.id == oldestPage, "leaving an unchanged search field preserves the page")
        chat.editKeyword("蓝莓 ")
        try await Task.sleep(nanoseconds: 450_000_000)
        try await settle(chat)
        expect(chat.keyword == "蓝莓 " && chat.current?.result.total == 1, "keep word separator during live search")
        let sameResult = chat.current?.id
        chat.editKeyword(chat.keyword)
        try await Task.sleep(nanoseconds: 420_000_000)
        try await settle(chat)
        expect(chat.current?.id == sameResult, "refocusing the same keyword does not reset results")
        chat.search(kind: .file)
        chat.editKeyword("周末路线")
        chat.search()
        try await settle(chat)
        expect(chat.filter.kind == .file && chat.current?.result.total == 1, "new search supersedes stale result")
        chat.reset()
        try await settle(chat)
        chat.pickMembers()
        try await settle(chat)
        expect((chat.members?.count ?? 0) >= 3, "distinct group members")
        let last = Date(timeIntervalSince1970: Double(group.latest))
        chat.keyword = "蓝莓 灯塔"
        chat.search(kind: .text, dates: (last,last), senders: ["me"])
        try await settle(chat)
        expect(chat.current?.result.total == 0, "author excludes another member")
        let people = Set(chat.members!.map(\.id)).subtracting(["me"])
        chat.search(senders: people)
        try await settle(chat)
        expect(chat.current?.result.total == 1 && chat.current?.result.messages.first?.id == 610, "combined conditions")
        chat.context(chat.current!.result.messages[0])
        try await settle(chat)
        expect(chat.inContext && chat.current?.focus == 610 && chat.current?.result.total == 612, "return to original")
        chat.goToPage(0)
        try await settle(chat)
        expect(chat.current?.startAtBottom == true && chat.current?.focus == nil &&
               chat.previous?.focus == 610, "latest on the same page must not recenter on the search result")
        chat.refocus()
        try await settle(chat)
        expect(chat.current?.focus == 610, "jump to the original hit again")
        expect(chat.backLabel == "返回搜索结果" && chat.back(), "return to the filtered search")
        expect(!chat.inContext && chat.filter.senders == people && chat.current?.result.total == 1, "restore filters")
        chat.keyword = ""
        chat.search(kind: .image, clearDate: true, senders: [])
        try await settle(chat)
        expect(chat.current?.result.total == 1, "group image gallery")
        let tile = try await chat.session.image(602, large: false)
        expect((tile.pixels?.width ?? 0) >= 440 && !tile.thumbnail,
               "grid downsamples the original instead of enlarging the 112px thumbnail")
        let image = try await chat.session.image(602, large: true)
        expect(image.pixels != nil && !image.thumbnail, "group image decoded in memory")
        chat.search(kind: .sticker)
        try await settle(chat)
        let sticker = try await chat.session.image(606, large: false)
        expect(chat.current?.result.total == 1 && sticker.pixels != nil, "offline sticker")
        chat.close()
        await chat.session.finish()
        model.browser = nil
        expect(model.selected.isEmpty && model.outcome == nil, "viewing does not select or export")
        print("PASS native history, photo decoding, filters, context and session teardown")
    }

    static func checkSessionClose(_ target: ChatTarget) async throws {
        for i in 0..<10 {
            let session = BrowserSession(target: target)
            let opening = Task { try await session.page(filter: RecordFilter()) }
            if i.isMultiple(of: 2) {
                _ = try await opening.value
            } else {
                try await Task.sleep(nanoseconds: 4_000_000)
            }
            session.close()
            session.close()
            async let first: Void = session.finish()
            async let second: Void = session.finish()
            _ = await (first, second)
            _ = try? await opening.value
            do {
                _ = try await session.page(filter: RecordFilter())
                expect(false, "a closed browser cannot reopen")
            } catch is CancellationError {}
        }
        print("PASS repeated close while opening, after reading and concurrent exit waiters")
    }

    // SwiftUI's List retains its viewport independently of Model.selected.
    // Exercise the real view off-screen so a future step switch can't regress it.
    static func checkChatPosition(_ stage: URL) async throws {
        NSApplication.shared.setActivationPolicy(.prohibited)
        let source = stage.appendingPathComponent("ScrollInput", isDirectory: true)
        let output = stage.appendingPathComponent("ScrollOutput", isDirectory: true)
        for dir in [source, output] {
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: false)
        }
        var db: OpaquePointer?
        expect(sqlite3_open(source.appendingPathComponent("message_1.sqlite").path,&db) == SQLITE_OK, "scroll fixture")
        var setup = "BEGIN;"
        for i in 0..<360 {
            let id = String(format:"%08x",i) + String(repeating: i%4 == 0 ? "d" : "b", count:24)
            setup += "CREATE TABLE Chat_\(id)(Message TEXT,CreateTime INTEGER,Type INTEGER,Des INTEGER);"
            setup += "INSERT INTO Chat_\(id) VALUES('synthetic',\(1700000000+i),1,0);"
        }
        expect(sqlite3_exec(db,setup+"COMMIT;",nil,nil,nil) == SQLITE_OK,"seed long list")
        sqlite3_close(db)
        let model = Model()
        model.load(source)
        try await wait(model,"long chat list")
        expect(model.sessions.count == 360,"all synthetic chats")
        model.output = output
        var fields: Range<CGFloat>?
        let content = ExportView(testModel: model)
            .onPreferenceChange(ChatFieldBounds.self) { fields = $0 }
        let host = NSHostingView(rootView: content)
        let window = NSWindow(contentRect:NSRect(x:0,y:0,width:940,height:700),
                              styleMask:[.titled,.resizable],backing:.buffered,defer:false)
        window.contentView = host
        defer { window.contentView = nil }
        func list(in view: NSView) -> NSTableView? {
            if let t = view as? NSTableView, t.numberOfRows > 100 { return t }
            for child in view.subviews { if let result = list(in:child) { return result } }
            return nil
        }
        func layout() async throws {
            try await Task.sleep(nanoseconds: 160_000_000)
            host.layoutSubtreeIfNeeded()
            window.displayIfNeeded()
        }
        // Measure the real List viewport. A persistent scrollbar takes space
        // away from the rows, even when the outer window is unchanged.
        func columns() -> (Range<CGFloat>, CGFloat) {
            guard let bounds = fields, let table = list(in: host) else {
                print("FAIL missing chat column bounds")
                exit(1)
            }
            let width = table.visibleRect.width
            expect(bounds.lowerBound > 60 && width - bounds.upperBound > 78,
                   "column span excludes checkbox, avatar and view buttons")
            return (bounds, width)
        }
        try await layout()
        let (initial, initialWidth) = columns()
        // In Automatic mode the system can change scrollbar styles between
        // passes. Compare both margins to the table's current visible edges.
        func checkMargins() -> CGFloat {
            let (span, width) = columns()
            expect(abs(span.lowerBound - initial.lowerBound) <= 1 &&
                   abs((width - span.upperBound) - (initialWidth - initial.upperBound)) <= 1,
                   "column anchors follow the list's usable width, including scrollbar changes")
            return width
        }
        window.setContentSize(NSSize(width: 790, height: 540))
        try await layout()
        let narrowWidth = checkMargins()
        expect(initialWidth > narrowWidth, "list shrinks with window")
        window.setContentSize(NSSize(width: 940, height: 700))
        try await layout()
        expect(checkMargins() > narrowWidth, "list grows with window")
        print("PASS chat column anchors at minimum and default widths")
        for row in [305,217] {
            if row == 217 {
                model.kind = .unknown
                model.query = "bbbbbbbb"
                model.sortChats(by: .name)
            }
            try await layout()
            guard let table = list(in:host), table.numberOfRows > row,
                  let scroll = table.enclosingScrollView else { print("FAIL chat list"); exit(1) }
            let selected = model.visible[row].id
            let origin = NSPoint(x: 0, y: table.rect(ofRow: row).minY - 138.5)
            scroll.contentView.scroll(to: origin)
            scroll.reflectScrolledClipView(scroll.contentView)
            try await layout()
            model.toggle(selected)
            try await layout()
            let offset = table.visibleRect.minY
            expect(offset > 500 && table.rows(in:table.visibleRect).contains(row),"scroll deep into chat list")
            let previous = columns()
            for language in [InterfaceLanguage.english, .traditional, .simplified] {
                InterfaceSettings.shared.selection = language
                try await layout()
                guard let current = list(in:host) else { print("FAIL language switch lost chat list"); exit(1) }
                let (fields, viewport) = columns()
                let currentMargin = viewport - fields.upperBound
                let originalMargin = previous.1 - previous.0.upperBound
                expect(abs(currentMargin - originalMargin - (language == .english ? 22 : 0)) <= 1,
                       "language switch relayouts visible columns")
                expect(model.visible[row].id == selected && model.selected == [selected] &&
                       abs(current.visibleRect.minY - offset) <= 1, "language switch preserves viewport and selection")
            }
            func checkReturn() async throws {
                model.goBack()
                try await layout()
                guard let current = list(in:host) else { print("FAIL missing chat list"); exit(1) }
                expect(current.rows(in:current.visibleRect).contains(row) && abs(current.visibleRect.minY-offset) <= 1,
                       "restore prior viewport without jumping to the top")
                expect(model.selected == [selected] && model.visible[row].id == selected, "keep choice and order")
            }
            model.openSettings()
            try await wait(model,"scroll settings",checkSpace:true)
            try await layout()
            model.export()
            try await wait(model,"scroll export")
            try await layout()
            guard case .saved(let result) = model.outcome else { print("FAIL scroll export"); exit(1) }
            expect(result.singleLayout == true && result.page.lastPathComponent == ExportResult.singleEntry &&
                   FileManager.default.fileExists(atPath:result.page.path),"open single-chat reader")
            try await checkReturn()
            model.showLastOutcome()
            try await layout()
            try await checkReturn()
            model.openSettings()
            try await layout()
            try await checkReturn()
            model.toggle(selected)
        }
        print("PASS native chat position after export, history and settings, with and without filters")
    }

    static func checkLanguages(_ model: Model) throws {
        let settings = InterfaceSettings.shared
        let original = settings.selection
        defer { settings.selection = original; model.refreshLanguage() }
        expect(InterfaceLanguage.preferred(["zh_CN"]) == .simplified &&
               InterfaceLanguage.preferred(["zh-Hant-HK"]) == .traditional &&
               InterfaceLanguage.preferred(["zh-TW"]) == .traditional &&
               InterfaceLanguage.preferred(["zh-Hans-HK"]) == .simplified &&
               InterfaceLanguage.preferred(["fr-FR", "en-GB"]) == .english &&
               InterfaceLanguage.preferred([]) == .english, "language matching and fallback")
        let selected = model.selected, shown = model.visible.map(\.id)
        let names = model.sessions.map(\.name)
        let literal = "{1} 100% 图片"
        let peer = ChatMember(id: "member-1", name: "我", handle: "", count: 1)
        let sample = Data(#"{"id":1,"stamp":0,"part":0,"who":"我","text":"[图片]","issue":"","kind":"text","me":false,"more":false}"#.utf8)
        let record = try JSONDecoder().decode(ChatRecord.self, from: sample)
        for (language, name, action, account) in [(InterfaceLanguage.english,"WeChatExport","Start Export","Account "),
                                                  (.traditional,"微信聊天匯出","開始匯出","帳號 "),
                                                  (.simplified,"微信聊天导出","开始导出","账号 ")] {
            settings.selection = language
            model.refreshLanguage()
            expect(AppIdentity.name == name && tr("开始导出") == action, "localized application name and export action")
            expect(model.accounts.allSatisfy { $0.hasPrefix(account) } &&
                   model.visible.map(\.id) == shown && model.selected == selected &&
                   model.sessions.map(\.name) == names, "localized generated accounts preserve identity")
            expect(peer.displayName == "我" && record.displaySender == "我" && record.displayText == "[图片]" &&
                   tr("选择{0}，{1}", literal, "x").contains(literal), "never translate names, typed text or nested format tokens")
            if language == .english {
                expect(tr("{0} 条消息", 1) == "1 message" && tr("{0} 条消息", 12) == "12 messages", "English plurals")
                expect(statusText("正在导出 1/2 · 已完成 1,234 条消息、3 个媒体或附件") ==
                       "Exporting 1/2 · 1,234 messages · 3 media items", "progress counters")
                expect(statusText("来源可能不完整，1 个聊天数据库未读取、2 张聊天表已跳过。").contains("2 chat tables skipped") &&
                       statusText("文件校验通过。共 2 个会话，1,013 条消息。").contains("1,013 messages"),
                       "combined diagnostics and verification notices")
                expect(statusText("来源可能不完整，1 份数据库日志（WAL）未完整读入，可能缺少最近的消息。").contains("Recent messages may be missing"),
                       "a partially read log should warn about missing messages")
            }
        }
        print("PASS native language selection, counters, statuses, accounts and literal user content")
    }

    static func main() async throws {
        func result(_ warning: String = "", unreadable: Int = 0) -> ExportResult {
            ExportResult(output: "", chats: 1, messages: 100, unreadable: unreadable,
                         media: 23, missing: 1, excluded: 1, requestedChats: 1, thumbnails: 20,
                         posterOnly: 1, unsupported: 1, matchedStickers: 0, stickerMissing: 14,
                         avatarMissing: 1, dictionaryNeeded: 0, html: true, txt: true,
                         warnings: [], assetNote: nil, sourceWarning: warning)
        }
        let withThumbnails = result()
        expect(!withThumbnails.needsAttention && withThumbnails.completionTitle == "导出成功",
               "thumbnails and missing originals are not read failures")
        expect(withThumbnails.mediaSummary.contains("20 张图片") && withThumbnails.mediaSummary.contains("14 条表情包"),
               "retain accurate media information")
        expect(result("来源可能不完整").needsAttention && result(unreadable: 1).needsAttention,
               "source and body failures remain visible")
        let fm = FileManager.default
        let stage = URL(fileURLWithPath: fm.currentDirectoryPath, isDirectory: true)
        let fixture = stage.appendingPathComponent("MediaDemo", isDirectory: true)
        let output = stage.appendingPathComponent("NativeOutput", isDirectory: true)
        let marker = try Data(contentsOf: fixture.appendingPathComponent("Info.plist"))
        let info = try PropertyListSerialization.propertyList(from: marker, format: nil) as? [String: Any]
        expect(info?["Unique Identifier"] as? String == "SyntheticMediaDemo-v2", "fixture")
        try fm.createDirectory(at: output, withIntermediateDirectories: false)
        let model = Model()
        let guardrail = BackupFolderOnly(fixture)
        expect(guardrail.accepts(fixture) && !guardrail.accepts(stage) &&
               !guardrail.accepts(fixture.appendingPathComponent("child")), "folder access scope")
        let denied = BackupList(items: [], needsAccess: true, issue: nil)
        expect(denied.shouldRequestAccess(afterPanel: false) && !denied.shouldRequestAccess(afterPanel: true),
               "only request access once")
        let choices = try OfflineTool.backups(in: fixture)
        guard let single = choices.initialSelection else { print("FAIL no synthetic backup"); exit(1) }
        expect(single.available && !single.encrypted && !single.raw, "backup status")
        let duplicate = BackupChoice(folder: "copy", name: single.name, version: single.version, date: single.date,
                                     encrypted: false, raw: false, unfinished: false, unknownStatus: false)
        let copies = BackupList(items: [duplicate, single], needsAccess: false, issue: nil)
        let search = BackupSearch(root: fixture, list: copies)
        expect(copies.initialSelection == nil && search.numbers[single.folder] == 2, "distinguish duplicate labels")
        let blocked = BackupChoice(folder: "test", name: "Test", version: "", date: nil, encrypted: false,
                                   raw: false, unfinished: true, unknownStatus: false)
        expect(BackupList(items: [blocked], needsAccess: false, issue: nil).initialSelection == nil, "unfinished backup")
        model.load(fixture)
        model.stopTask()
        try await wait(model, "cancel reading")
        expect(model.source == nil && model.notice == nil, "no stale selection")
        model.useBackup(single, from: search)
        try await wait(model, "load")
        expect(model.sessions.count == 4 && model.accounts.count == 2 && model.sourceToken != nil, "session index")
        if ProcessInfo.processInfo.environment["WX_PUBLIC_DICTIONARY_DIR"] != nil {
            expect(model.dictionary?.isBundled == true && model.dictionary?.title.contains("已内置") == true,
                   "fresh user sees an automatic dictionary, not an installation prompt")
        }
        expect(model.accounts == ["账号 1", "账号 2"], "plain account labels")
        expect(matchingChats(model.sessions, query: "账号 2").count == 1, "search for a displayed account")
        expect(model.sourceLabel.contains(single.name) && model.sourceLabel.contains("第 2 份"), "readable device label")
        model.output = output
        // This synthetic chat has one thumbnail and two missing originals.
        let first = model.sessions.first { $0.count == 6 }!
        model.browse(first)
        try await checkSessionClose(model.browser!)
        model.browser = nil
        try await checkBrowsing(model,first:first)
        let contents = try fm.contentsOfDirectory(atPath: output.path)
        expect(contents.isEmpty, "no export folder after browsing")
        model.sortChats(by: .count)
        expect(model.visible.first?.count == 612 && !model.ascending, "sort by number of messages")
        model.sortChats(by: .count)
        expect(model.visible.last?.count == 612 && model.ascending, "reverse sort")
        model.sortChats(by: .latest)
        model.account = first.account
        model.toggle(first.id)
        model.account = model.accounts.first { $0 != first.account }!
        expect(model.hiddenCount == 1 && model.chosenMessages == first.count, "other account remains visible in review")
        model.toggleVisible()
        expect(model.selectedAccounts == 2 && model.hiddenCount == 1, "current results union")
        model.toggleVisible()
        expect(model.selected == [first.id], "deselect only visible results")
        // The visible account differs from the one containing first. An
        // explicit choice of scope must never fall back to reading everyone.
        let shown = Set(model.visible.map(\.id))
        expect(!shown.contains(first.id) && !shown.isEmpty, "separate account in filter")
        try checkLanguages(model)
        expect(model.checkScopes == [.selected, .filtered, .all], "separate check scopes")
        model.checkMessages(in: .filtered)
        try await wait(model, "check visible only")
        expect(model.messageCheck?.scope == .filtered && model.messageCheck?.selection == shown &&
               model.selected == [first.id] && model.selectedCheck == nil, "filter inspection leaves choices intact")
        model.messageCheck = nil
        model.checkMessages(in: .selected)
        try await wait(model, "check hidden selection")
        expect(model.selectedCheck?.report.total == first.count &&
               model.selectedCheck?.selection == [first.id], "inspection of selected, including hidden")
        model.messageCheck = nil
        model.query = "no_result_493661"
        expect(model.visible.isEmpty && !model.chosen.isEmpty, "empty search retains selected chat")
        model.checkMessages(in: .filtered)
        expect(!model.busy && model.messageCheck == nil && !model.checkScopes.contains(.filtered),
               "empty filter cannot trigger a full scan")
        model.toggle(first.id)
        model.checkMessages(in: .selected)
        expect(!model.busy && model.messageCheck == nil && model.checkScopes == [.all], "no implicit check all")
        model.resetFilters()
        model.kind = .group
        let groupIDs = Set(model.visible.map(\.id))
        expect(model.checkScopes == [.filtered, .all] && groupIDs.count == 1, "check only matching chats without ticking")
        model.checkMessages(in: .filtered)
        try await wait(model, "check group without selection")
        expect(model.messageCheck?.report.total == 612 && model.messageCheck?.selection == groupIDs &&
               model.selected.isEmpty && model.outcome == nil, "no selection or export from optional check")
        model.messageCheck = nil
        model.resetFilters()
        model.toggleVisible()
        expect(model.checkScopes == [.selected], "equivalent choices only appear once")
        let checkedContents = try fm.contentsOfDirectory(atPath: output.path)
        expect(checkedContents.isEmpty, "checks write no files")
        print("PASS explicit check scope, hidden selection, filtered results, no implicit scans")
        expect(model.chosenMessages == 628 && model.selected.count == 4, "all sessions")
        model.checkMessages(in: .selected)
        model.stopTask()
        try await wait(model, "cancel diagnose")
        expect(model.messageCheck == nil && model.selected.count == 4, "cancelled diagnosis")
        model.checkMessages(in: .selected)
        try await wait(model, "diagnose")
        expect(model.selectedCheck?.report.total == 628, "diagnostic counts")
        model.messageCheck = nil
        model.options.formats = [.html, .txt]
        model.openSettings()
        try await wait(model, "batch settings", checkSpace: true)
        model.export()
        try await wait(model, "batch export")
        guard case .saved(let batch) = model.outcome else { print("FAIL batch export"); exit(1) }
        expect(batch.batchLayout == true && batch.singleLayout == false && batch.chats == 4 &&
               batch.messages == 628 && batch.readingGuide.contains("打开全部聊天记录"), "batch result")
        expect(batch.page.lastPathComponent == ExportResult.batchEntry && fm.fileExists(atPath: batch.page.path),
               "open batch overview")
        let children = try fm.contentsOfDirectory(at: batch.folder, includingPropertiesForKeys: nil)
            .filter { fm.fileExists(atPath: $0.appendingPathComponent(ExportResult.singleEntry).path) }
        expect(children.count == 4, "standalone folders for all chats")
        model.verifyExport(batch.folder)
        try await wait(model, "batch verification")
        expect(model.notice?.title == "导出文件与原来一致", "verify batch")
        model.notice = nil
        model.goBack()
        expect(model.step == .chats && model.selected.count == 4, "return from batch keeps selection")
        print("PASS native batch overview, individual folders, verification and selection")
        model.applyReview([first.id])
        expect(model.selectedCheck == nil && model.selected.count == 1, "no stale diagnosis")
        model.openSettings()
        try await wait(model, "settings", checkSpace: true)
        expect(model.canExport && model.step == .settings, "settings enable export")
        model.options.formats.removeAll()
        expect(!model.canExport && model.options.selectionProblem != nil, "no format")
        model.options.formats = [.html]
        model.options.parts.removeAll()
        model.options.stickers = false
        expect(!model.canExport && model.options.selectionProblem != nil, "avatar only")
        model.options.selectAll()
        expect(model.canExport && model.options.allSelected, "include media")
        model.export()
        model.stopTask()
        model.stopTask()
        try await wait(model, "cancel export")
        guard case .stopped = model.outcome else { print("FAIL cancelled export"); exit(1) }
        expect(model.step == .outcome && model.selected == [first.id], "cancel preserves selection")
        model.openSettings()
        try await wait(model, "retry settings", checkSpace: true)
        model.options.formats = [.html, .txt]
        model.export()
        try await wait(model, "export")
        guard case .saved(let saved) = model.outcome else { print("FAIL export"); exit(1) }
        expect(saved.chats == 1 && saved.messages == first.count && saved.html && saved.txt, "saved counts")
        expect(saved.missing == 2 && saved.thumbnails == 1 && !saved.needsAttention, "media gaps are informational")
        expect(fm.fileExists(atPath: saved.page.path), "saved page")
        let moved = stage.appendingPathComponent("CopiedExport", isDirectory: true)
        try fm.copyItem(at: saved.folder, to: moved)
        model.verifyExport(moved)
        try await wait(model, "verify copied files")
        expect(model.notice?.title == "导出文件与原来一致", "copied result verification")
        model.notice = nil
        let page = moved.appendingPathComponent(saved.page.lastPathComponent)
        try fm.moveItem(at: page, to: stage.appendingPathComponent("HeldExamplePage.html"))
        model.verifyExport(moved)
        try await wait(model, "missing page in copy")
        expect(model.notice?.title == "未能确认导出文件完整" && !fm.fileExists(atPath: page.path),
               "verification reports missing files and never repairs in place")
        model.notice = nil
        expect(model.step == .outcome && model.selected == [first.id] && fm.fileExists(atPath: saved.page.path),
               "checking a copy preserves selection and the original export")
        print("PASS read-only verification of intact and incomplete copies")
        model.chooseOtherChats()
        expect(model.step == .chats && model.selected.isEmpty && !model.hasFilters, "start a separate selection")
        model.toggle(first.id)
        model.openSettings()
        try await wait(model, "second selection", checkSpace: true)
        model.showLastOutcome()
        expect(model.previousStep == .settings, "last outcome is read only")
        model.chooseOtherChats()
        expect(model.selected == [first.id], "last outcome cannot discard current choices")
        model.goBack()
        try await wait(model, "return to new selection", checkSpace: true)
        expect(model.step == .settings && model.canExport, "return to exactly the previous step")
        model.load(output)
        try await wait(model, "failed source change")
        expect(model.source == fixture && model.selected == [first.id] && model.notice != nil, "keep previous source")
        if case .saved = model.outcome {} else { print("FAIL last export was lost"); exit(1) }
        model.notice = nil
        model.output = saved.folder
        model.openSettings()
        try await wait(model, "invalid destination", checkSpace: true)
        expect(!model.canExport && model.destinationStatus?.problem.isEmpty == false, "no nested exports")
        model.applyReview([])
        expect(model.step == .chats && !model.canExport, "return to chat list after clearing selection")
        let second = stage.appendingPathComponent("SecondDevice")
        try fm.copyItem(at: fixture, to: second)
        try prepareSecondDevice(in: second, tone: stage.appendingPathComponent("silk/tone-2.silk"))
        model.toggle(first.id)
        model.load(second)
        try await wait(model, "switch backup")
        expect(model.selected.isEmpty && model.output == Model.defaultOutput && model.outcome == nil, "no stale output or chats")
        model.browse(model.sessions.first { $0.count == 612 }!, photos: true)
        let damaged = ChatBrowser(target: model.browser!)
        damaged.start()
        try await settle(damaged)
        let smallFallback = try await damaged.session.image(602, large: false)
        expect(smallFallback.pixels?.width == 112 && smallFallback.thumbnail,
               "grid labels the actual fallback when ImageIO cannot decode the originals")
        let fallback = try await damaged.session.image(602, large: true)
        expect(fallback.pixels != nil && fallback.thumbnail, "unreadable originals fall back to a working thumbnail")
        damaged.search(kind: .audio)
        try await settle(damaged)
        let silk = damaged.current!.result.messages[0]
        damaged.play(silk)
        try await started(damaged,"SILK")
        expect(abs(damaged.playback.clock.duration - 1) < 0.1, "audio duration comes from the decoder")
        for _ in 0..<150 {
            if damaged.playback.state == .ended { break }
            try await Task.sleep(nanoseconds: 20_000_000)
        }
        expect(damaged.playback.state == .ended, "natural completion")
        damaged.play(silk)
        try await started(damaged,"replayed SILK")
        damaged.close()
        expect(damaged.playback.player == nil && damaged.playback.active == nil, "close cancels all playback")
        await damaged.session.finish()
        model.browser = nil
        model.toggle(first.id)
        model.output = output
        let data = second.appendingPathComponent("Info.plist")
        try marker.write(to: data, options: .atomic)
        model.browse(first)
        let changed = ChatBrowser(target: model.browser!)
        changed.start()
        try await settle(changed, stale: true)
        model.browserSourceChanged(changed.target)
        changed.close()
        model.browser = nil
        expect(changed.current == nil && model.sourceChanged && model.selected == [first.id], "stale preview blocked")
        model.openSettings()
        expect(model.step == .chats, "cannot export stale selection")
        model.load(second)
        try await wait(model, "reload replaced source")
        expect(!model.sourceChanged && model.selected.isEmpty && model.output == Model.defaultOutput, "new source reset")
        let boundary = DestinationStatus(freeBytes: 1024, reserveBytes: 1024, problem: "")
        expect(!boundary.canSave && boundary.lowSpace, "disk reserve applies before writing")
        let reserve: Int64 = 10 * 1_073_741_824 + 128 * 1_048_576
        let ample = DestinationStatus(freeBytes: 54_300_000_000, reserveBytes: reserve, problem: "")
        let low = DestinationStatus(freeBytes: reserve, reserveBytes: reserve, problem: "")
        expect(ample.detail.contains("54.3 GB") && !ample.detail.contains("10.9"), "only display free space normally")
        expect(low.detail.contains("10.9 GB") && !low.canSave, "explain reserve when blocked")
        model.returnHome()
        expect(model.source == nil && model.sessions.isEmpty && model.chosen.isEmpty &&
               model.outcome == nil && model.lastCheck == nil && model.browser == nil, "private state cleared")
        print("PASS native source, selection, cancellation, options, verification and return home")
        try await checkChatPosition(stage)
    }
}
