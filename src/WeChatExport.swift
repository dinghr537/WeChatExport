import AppKit
import SwiftUI

enum AppIdentity {
    static var name: String { tr("微信聊天导出") }
    static var windowTitle: String {
        [name, Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String]
            .compactMap { $0 }.joined(separator: " ")
    }
}

// Decoded and prepared for display on the worker thread.
enum ChatKind: String, CaseIterable {
    case all, person, group, official, unknown

    var label: String {
        switch self {
        case .all: return tr("全部")
        case .person: return tr("联系人")
        case .group: return tr("群聊")
        case .official: return tr("公众号")
        case .unknown: return tr("未识别")
        }
    }

    var rowLabel: String {
        guard InterfaceSettings.shared.current == .english else { return label }
        switch self {
        case .person: return tr("单聊")
        case .group: return tr("群组")
        default: return label
        }
    }

    var symbol: String {
        switch self {
        case .group: return "person.2.fill"
        case .official: return "megaphone.fill"
        case .person: return "person.fill"
        default: return "questionmark"
        }
    }
}

private func folded(_ text: String) -> String {
    text.folding(options: [.caseInsensitive, .widthInsensitive, .diacriticInsensitive],
                 locale: Locale(identifier: "zh_Hans_CN"))
}

struct Chat: Decodable, Identifiable {
    let id, user: String
    private(set) var account: String
    private let sourceAccount: String
    private let autoAccount: Bool
    private let sourceName: String
    private(set) var name: String
    let aliases: String?
    let kind: ChatKind
    let count, latest: Int
    private(set) var searchText: String
    let time: String

    private enum Key: String, CodingKey { case id, name, user, kind, account, count, latest, aliases, autoAccount, autoName }
    private static let format: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "zh_CN")
        f.dateFormat = "yyyy-MM-dd HH:mm"
        return f
    }()

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: Key.self)
        id = try c.decode(String.self, forKey: .id)
        user = try c.decode(String.self, forKey: .user)
        let title = try c.decode(String.self, forKey: .name)
        let autoName = try c.decodeIfPresent(Bool.self, forKey: .autoName) ?? false
        sourceName = autoName ? "" : title
        name = title.isEmpty ? (user.isEmpty ? tr("未命名会话") : user) : title
        aliases = try c.decodeIfPresent(String.self, forKey: .aliases)
        sourceAccount = try c.decode(String.self, forKey: .account)
        autoAccount = try c.decodeIfPresent(Bool.self, forKey: .autoAccount) ?? false
        account = sourceAccount
        kind = ChatKind(rawValue: try c.decode(String.self, forKey: .kind)) ?? .unknown
        count = try c.decode(Int.self, forKey: .count)
        latest = try c.decode(Int.self, forKey: .latest)
        time = latest > 0 ? Self.format.string(from: Date(timeIntervalSince1970: Double(latest))) : "—"
        searchText = folded([name, user, account, aliases ?? ""].joined(separator: "\n"))
    }

    // Simplify generated labels only when the suffix agrees with the chat ID.
    // Retain distinct account names even if two users have the same nickname.
    static func labelAccounts(_ items: inout [Chat]) {
        var labels = [String: String]()
        for item in items {
            let id = String(item.id.prefix(12))
            guard labels[id] == nil else { continue }
            let suffix = " · " + id.prefix(6)
            guard item.sourceAccount.hasSuffix(suffix) else { labels[id] = item.sourceAccount; continue }
            let name = String(item.sourceAccount.dropLast(suffix.count))
            if item.autoAccount, name.hasPrefix("账户 "), let number = Int(name.dropFirst(3)) {
                labels[id] = tr("账号 {0}", number)
            } else { labels[id] = name }
        }
        let grouped = Dictionary(grouping: labels.keys, by: { labels[$0] ?? "" })
        for group in grouped.values where group.count > 1 {
            for (index, key) in group.sorted().enumerated() {
                labels[key] = tr("{0}（第 {1} 个账号）", labels[key] ?? "", index + 1)
            }
        }
        var used = Set<String>()
        for id in labels.keys.sorted() {
            if let label = labels[id], !used.insert(label).inserted {
                var n = 2
                while !used.insert(tr("{0}（{1}）", label, n)).inserted { n += 1 }
                labels[id] = tr("{0}（{1}）", label, n)
            }
        }
        for i in items.indices {
            let id = String(items[i].id.prefix(12))
            if let label = labels[id] {
                items[i].account = label
                if items[i].sourceName.isEmpty && items[i].kind == .unknown {
                    items[i].name = tr("未识别的聊天 {0}", String(items[i].user.prefix(10)))
                }
                let chat = items[i]
                items[i].searchText = folded([chat.name, chat.user, chat.sourceAccount, chat.aliases ?? "", label].joined(separator: "\n"))
            }
        }
    }
}

func matchingChats(_ chats: [Chat], query: String, kind: ChatKind = .all, account: String = "") -> [Chat] {
    let terms = folded(query).split(whereSeparator: { $0.isWhitespace }).map(String.init)
    if terms.isEmpty && kind == .all && account.isEmpty { return chats }
    return chats.filter { item in
        (kind == .all || kind == item.kind) &&
        (account.isEmpty || item.account == account) &&
        terms.allSatisfy { item.searchText.contains($0) }
    }
}

struct IndexResult: Decodable {
    var sessions: [Chat]
    let warnings: [String]
    let sourceToken: String
    let device: BackupChoice?
    let databaseOnly: Bool
    let dictionary: DictionaryStatus
}

struct BackupChoice: Decodable, Identifiable {
    let folder, name, version: String
    let date: TimeInterval?
    let encrypted, raw, unfinished, unknownStatus: Bool
    var autoName: Bool? = nil
    var displayName: String {
        if raw { return tr("微信数据库") }
        return autoName == true ? tr("iPhone 备份") : name
    }
    var id: String { folder }
    var available: Bool { !encrypted && !unfinished }

    var shortDate: String {
        guard let date else { return tr("备份时间未知") }
        return Date(timeIntervalSince1970: date).formatted(.dateTime.year().month(.twoDigits).day(.twoDigits).locale(InterfaceSettings.shared.current.locale))
    }

    var detail: String {
        if raw { return tr("手动选择的微信数据库文件夹") }
        let time = date.map { Date(timeIntervalSince1970: $0).formatted(
            .dateTime.year().month(.abbreviated).day().hour().minute().locale(InterfaceSettings.shared.current.locale)) } ?? tr("备份时间未知")
        return version.isEmpty ? time : "\(time)  ·  iOS \(version)"
    }

    func location(in root: URL) -> URL {
        folder.isEmpty ? root : root.appendingPathComponent(folder, isDirectory: true)
    }
}

struct BackupList: Decodable {
    enum Issue: String, Decodable { case link, unreadable, partial, archive, partialArchive }
    let items: [BackupChoice]
    let needsAccess: Bool
    let issue: Issue?

    var initialSelection: BackupChoice? {
        let available = items.filter(\.available)
        return available.count == 1 ? available.first : nil
    }

    func shouldRequestAccess(afterPanel: Bool) -> Bool {
        needsAccess && items.isEmpty && !afterPanel
    }
}

struct BackupSearch: Identifiable {
    let id = UUID()
    let root: URL
    let list: BackupList
    let numbers: [String: Int]

    init(root: URL, list: BackupList) {
        self.root = root
        self.list = list
        // Distinguish identical displayed labels without exposing device IDs.
        let groups = Dictionary(grouping: list.items, by: { folded($0.displayName + "\n" + $0.detail) })
        var labels = [String: Int]()
        for copies in groups.values where copies.count > 1 {
            for (offset, copy) in copies.enumerated() { labels[copy.folder] = offset + 1 }
        }
        numbers = labels
    }
}

struct ExportResult: Decodable {
    static let singleEntry = "01 打开聊天记录.html"
    static let batchEntry = "01 打开全部聊天记录.html"
    let output: String
    let chats, messages, unreadable, media, missing, excluded: Int
    let requestedChats, thumbnails, posterOnly, unsupported: Int
    let matchedStickers, stickerMissing, avatarMissing, dictionaryNeeded: Int
    let html, txt: Bool
    let warnings: [String]
    let assetNote: String?
    let sourceWarning: String
    var singleLayout: Bool? = nil
    var batchLayout: Bool? = nil

    var folder: URL { URL(fileURLWithPath: output, isDirectory: true) }
    var page: URL {
        let entry = batchLayout == true ? Self.batchEntry : (singleLayout == true ? Self.singleEntry : "index.html")
        return folder.appendingPathComponent(entry)
    }

    var readingGuide: String {
        if batchLayout == true {
            let start = html ? tr("双击「01 打开全部聊天记录」可查看和搜索所有聊天。") : tr("打开对应的聊天文件夹，双击「文字记录」TXT 文件即可阅读。")
            return start + tr("每个聊天都有独立文件夹。只想带走其中一个，复制对应的整个文件夹即可。请保留原来的子文件夹名称。")
        }
        if singleLayout == true {
            let start = html ? tr("双击「01 打开聊天记录」即可阅读。") : tr("双击「文字记录」TXT 文件即可阅读。")
            let files = media > 0 || matchedStickers > 0 ? tr("附件和媒体在「聊天文件」里。") : ""
            return start + files + tr("请保留「归档资料」和文件原名。")
        }
        return (html ? tr("以后双击 index.html 就能阅读。") : "") + (txt ? tr("每个聊天都有独立的 TXT 文件。") : "")
    }
    var summaryText: String {
        var parts = [tr("已保存 {0} 个聊天", chats.formatted()), tr("{0} 条消息", messages.formatted())]
        if media > 0 { parts.append(tr("{0} 个媒体或附件", media.formatted())) }
        if matchedStickers > 0 { parts.append(tr("{0} 条表情包", matchedStickers.formatted())) }
        return parts.joined(separator: tr("，")) + tr("。")
    }
    var skippedChats: Int { max(0, requestedChats - chats) }
    // A sealed export can contain thumbnails or placeholders. Only failure
    // to read the source or message bodies changes the completion status.
    var needsAttention: Bool { !sourceWarning.isEmpty || unreadable > 0 }
    var completionTitle: String {
        if !sourceWarning.isEmpty { return tr("已导出，部分备份数据未读入") }
        if unreadable > 0 { return tr("已导出，部分消息正文无法读取") }
        return tr("导出成功")
    }
    var mediaSummary: String {
        var notes = [String]()
        if thumbnails > 0 { notes.append(tr("{0} 张图片只有缩略图", thumbnails.formatted())) }
        if stickerMissing > 0 { notes.append(tr("{0} 条表情包只保留了文字说明", stickerMissing.formatted())) }
        if missing > 0 { notes.append(tr("{0} 条媒体或附件没找到对应文件", missing.formatted())) }
        if unsupported > 0 { notes.append(tr("{0} 个文件仅保存原件", unsupported.formatted())) }
        if avatarMissing > 0 { notes.append(tr("{0} 个聊天未找到头像", avatarMissing.formatted())) }
        if excluded > 0 { notes.append(tr("{0} 条未勾选的媒体只保留说明", excluded.formatted())) }
        return notes.isEmpty ? "" : notes.joined(separator: tr("，")) + tr("。")
    }
    var exportDetails: [String] {
        var details = [String]()
        if let assetNote, !assetNote.isEmpty { details.append(statusText(assetNote)) }
        if avatarMissing > 0 { details.append(tr("{0} 个聊天没有匹配到头像。", avatarMissing.formatted())) }
        details += warnings.filter { $0 != sourceWarning }.map(statusText)
        return details
    }
}

struct StoppedTask: Decodable, Error {
    let cancelled: Bool
    let output: String?
}

enum ExportOutcome {
    case saved(ExportResult)
    case stopped(String?)
    case failed(ToolError)
}

struct DestinationStatus: Decodable {
    let freeBytes: Int64?
    let reserveBytes: Int64
    let problem: String

    var lowSpace: Bool { freeBytes.map { $0 <= reserveBytes } ?? false }
    var canSave: Bool { problem.isEmpty && !lowSpace && freeBytes != nil }
    private func gigabytes(_ bytes: Int64) -> String { String(format: "%.1f GB", Double(bytes) / 1e9) }
    var detail: String {
        if !problem.isEmpty { return statusText(problem) }
        guard let freeBytes else { return tr("无法确认可用空间，请重新选择保存位置。") }
        if lowSpace { return tr("磁盘只剩 {0}。为避免写满，需保留约 {1}。请换个位置或释放空间。", gigabytes(freeBytes), gigabytes(reserveBytes)) }
        return tr("磁盘可用空间 {0}。", gigabytes(freeBytes))
    }
    var spaceHelp: String {
        tr("为避免写满磁盘，如果下一次写入会让剩余空间低于约 {0}，导出会自动停止。这部分空间不会被提前占用。", gigabytes(reserveBytes))
    }
}

// Close the selection pipe only after the entire JSON line has been sent.
// A stop requested during process launch is remembered until then.
@MainActor
final class TaskControl {
    private var input: FileHandle?
    private(set) var stopping = false

    func connect(_ writer: FileHandle) {
        if stopping { try? writer.close() }
        else { input = writer }
    }

    func stop() {
        stopping = true
        try? input?.close()
        input = nil
    }
}

enum ArchiveFormat: String, CaseIterable {
    case html, txt
}

enum Part: String, CaseIterable {
    case text, image, audio, video, file
    var label: String {
        switch self {
        case .text: return tr("文字与消息说明")
        case .image: return tr("图片")
        case .audio: return tr("语音")
        case .video: return tr("视频")
        case .file: return tr("文件附件")
        }
    }
}

struct ArchiveOptions {
    var formats = Set(ArchiveFormat.allCases)
    var parts: Set<Part> = [.text]
    private var avatarPreference = true
    private var stickerPreference: Bool?

    var chosenFormats: [ArchiveFormat] { ArchiveFormat.allCases.filter(formats.contains) }
    var chosenParts: [Part] { Part.allCases.filter(parts.contains) }
    // Remember explicit selections across format changes. Avatars are HTML-only.
    var avatars: Bool {
        get { formats.contains(.html) && avatarPreference }
        set { avatarPreference = newValue }
    }
    var stickers: Bool {
        get { stickerPreference ?? formats.contains(.html) }
        set { stickerPreference = newValue }
    }
    var hasMessages: Bool { !parts.isEmpty || stickers }
    var valid: Bool { !formats.isEmpty && hasMessages }
    var allSelected: Bool {
        parts.count == Part.allCases.count && stickers && (avatars || !formats.contains(.html))
    }
    mutating func selectAll() {
        parts = Set(Part.allCases)
        if formats.contains(.html) { avatars = true }
        stickers = true
    }
    mutating func textOnly() {
        parts = [.text]
        avatars = false
        stickers = false
    }
    mutating func restoreDefaultContent() {
        parts = [.text]
        avatarPreference = true
        stickerPreference = nil
    }

    var selectionProblem: String? {
        if formats.isEmpty { return tr("请先选择离线网页或 TXT 文本。") }
        if !hasMessages { return avatars ? tr("头像不能单独导出，请再选择文字或媒体。") : tr("请至少选择一种要保存的内容。") }
        return nil
    }
    // Always use CLI order, independent of selection order or Set iteration.
    var arguments: [String] {
        var args = ["--formats", chosenFormats.map(\.rawValue).joined(separator: ","),
                    "--include", chosenParts.map(\.rawValue).joined(separator: ",")]
        if avatars { args.append("--avatars") }
        if stickers { args.append("--stickers") }
        return args
    }
}

struct ToolError: Decodable, LocalizedError {
    let error: String
    var partialOutput: String? = nil
    var sourceChanged: Bool? = nil
    var userMessage: String { statusText(error) }
    var errorDescription: String? { userMessage }
}

struct DictionaryStatus: Decodable {
    let ready: Bool
    let message: String
    var source: String? = nil

    var isBundled: Bool { ready && source == "bundled" }
    var title: String {
        if isBundled { return tr("已内置微信 5 号消息字典") }
        return ready ? tr("正在使用已导入的微信消息字典") : tr("导入微信消息字典")
    }
}

struct ExportFileCheck: Decodable {
    let message, mode: String
}

enum OfflineTool {
    // All GUI operations use this exact worker, including the long-running
    // browser session. Neither PATH nor the selected backup can choose code.
    static func worker(arguments: [String]) throws -> Process {
        let root: URL
        #if WORKFLOW_TESTS
        guard let directory = ProcessInfo.processInfo.environment["WX_TEST_APP"] else {
            throw ToolError(error: tr("缺少测试应用。"))
        }
        root = URL(fileURLWithPath: directory, isDirectory: true)
        #else
        root = Bundle.main.bundleURL
        #endif
        let contents = root.appendingPathComponent("Contents", isDirectory: true)
        let engine = contents.appendingPathComponent("MacOS/WeChatEngine")
        let required = ["MacOS/WeChatEngine", "MacOS/WeChatSilk", "MacOS/WeChatMedia",
                        "Resources/stdlib.zip", "Resources/wechat_txt.py", "Frameworks/libzstd.dylib"]
        for relative in required {
            let url = contents.appendingPathComponent(relative)
            let values = try? url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey])
            guard values?.isRegularFile == true, values?.isSymbolicLink == false,
                  (values?.fileSize ?? 0) > 0,
                  !relative.hasPrefix("MacOS/") || FileManager.default.isExecutableFile(atPath: url.path) else {
                throw ToolError(error: tr("应用内的读取组件不完整。请重新下载并复制整个「{0}」应用。", AppIdentity.name))
            }
        }
        let process = Process()
        process.executableURL = engine
        process.arguments = arguments
        process.currentDirectoryURL = contents.appendingPathComponent("Resources", isDirectory: true)
        let allowed = ["HOME", "TMPDIR", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TZ",
                       "__CF_USER_TEXT_ENCODING"]
        var environment = ProcessInfo.processInfo.environment.filter { allowed.contains($0.key) }
        environment["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
        process.environment = environment
        return process
    }

    // Register before launch so even a worker that exits immediately signals
    // completion. waitUntilExit spins a per-thread run loop, which can miss
    // the exit when an actor resumes on a different thread.
    static func launch(_ process: Process) throws -> DispatchGroup {
        let exit = DispatchGroup()
        exit.enter()
        process.terminationHandler = { _ in exit.leave() }
        do {
            try process.run()
        } catch {
            process.terminationHandler = nil
            exit.leave()
            throw ToolError(error: tr("无法启动应用内的读取组件。请确认应用完整，重新打开后再试。"))
        }
        return exit
    }

    // stdout is a single JSON value. Drain stderr independently, preserving
    // UTF-8 across pipe boundaries and limiting the rate of UI updates.
    private static func drain(_ stream: FileHandle, notify: (String) -> Void) {
        var pending = Data()
        var previous = 0.0
        var last = ""
        while true {
            let chunk = stream.availableData
            if chunk.isEmpty { break }
            pending.append(chunk)
            if let end = pending.lastIndex(of: 10) {
                let complete = pending[...end]
                if let line = complete.split(separator: 10).last {
                    last = String(decoding: line, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
                }
                pending = Data(pending[pending.index(after: end)...])
                let now = ProcessInfo.processInfo.systemUptime
                if !last.isEmpty && now - previous >= 0.12 {
                    notify(last)
                    previous = now
                }
            }
        }
        if !pending.isEmpty { last = String(decoding: pending, as: UTF8.self) }
        if !last.isEmpty { notify(last) }
    }

    static func backups(in root: URL, control: TaskControl? = nil) throws -> BackupList {
        try invoke(BackupList.self, args: ["backups", "--source", root.path], payload: nil,
                   control: control, notify: { _ in })
    }

    static func destination(_ folder: URL, source: URL) throws -> DestinationStatus {
        try invoke(DestinationStatus.self, args: ["destination", "--source", source.path, "--output", folder.path],
                   payload: nil, notify: { _ in })
    }

    static func run(_ type: DictionaryStatus.Type, dictionary: URL? = nil,
                    notify: @escaping @Sendable (String) -> Void = { _ in }) throws -> DictionaryStatus {
        var args = ["dictionary"]
        if let dictionary { args += ["--dictionary", dictionary.path] }
        return try invoke(type, args: args, payload: nil, notify: notify)
    }

    static func verifyExport(_ folder: URL, control: TaskControl,
                             notify: @escaping @Sendable (String) -> Void) throws -> ExportFileCheck {
        guard folder.isFileURL else { throw ToolError(error: tr("请选择一个本机导出文件夹。")) }
        return try invoke(ExportFileCheck.self, args: ["verify", "--folder", folder.path],
                          payload: nil, control: control, notify: notify)
    }

    static func run<T: Decodable>(_ type: T.Type, source: URL, output: URL? = nil, options: ArchiveOptions? = nil,
                                  ids: [String] = [], diagnosing: Bool = false, sourceToken: String? = nil,
                                  control: TaskControl? = nil,
                                  notify: @escaping @Sendable (String) -> Void) throws -> T {
        var args = [diagnosing ? "diagnose" : (output == nil ? "index" : "export"), "--source", source.path]
        var payload: Data?
        if let sourceToken { args += ["--source-token", sourceToken] }
        if diagnosing {
            guard !ids.isEmpty else { throw ToolError(error: tr("没有可以检查的聊天。")) }
            payload = try JSONEncoder().encode(ids)
        } else if let output {
            guard !ids.isEmpty else { throw ToolError(error: tr("请先选择要导出的会话。")) }
            guard let options, options.valid else { throw ToolError(error: tr("请至少选择一种格式和一种内容。")) }
            args += ["--output", output.path] + options.arguments
            payload = try JSONEncoder().encode(ids)
        }
        return try invoke(type, args: args, payload: payload, control: control, notify: notify)
    }

    private static func invoke<T: Decodable>(_ type: T.Type, args: [String], payload: Data?,
                                              control: TaskControl? = nil,
                                              notify: @escaping @Sendable (String) -> Void) throws -> T {
        let process = try worker(arguments: args + (control == nil ? [] : ["--cancel-on-eof"]))
        let stdout = Pipe(), stderr = Pipe(), stdin = Pipe()
        if payload != nil || control != nil { process.standardInput = stdin }
        else { process.standardInput = FileHandle.nullDevice }
        process.standardOutput = stdout
        process.standardError = stderr
        let exited = try launch(process)

        let group = DispatchGroup()
        DispatchQueue.global(qos: .utility).async(group: group) {
            drain(stderr.fileHandleForReading, notify: notify)
        }
        if payload != nil || control != nil {
            DispatchQueue.global(qos: .utility).async(group: group) {
                let input = stdin.fileHandleForWriting
                do {
                    if var data = payload {
                        if control != nil { data.append(10) }
                        try input.write(contentsOf: data)
                    }
                    if let control {
                        DispatchQueue.main.async { control.connect(input) }
                        return
                    }
                } catch { /* The backend may already have returned an error. */ }
                try? input.close()
            }
        }
        let data = stdout.fileHandleForReading.readDataToEndOfFile()
        exited.wait()
        group.wait()
        let decoder = JSONDecoder()
        if let failure = try? decoder.decode(ToolError.self, from: data) { throw failure }
        guard process.terminationStatus == 0 else {
            throw ToolError(error: tr("本机处理程序意外退出（{0}）。请确认应用完整，所选文件夹仍可读取。", process.terminationStatus))
        }
        if control != nil, let stopped = try? decoder.decode(StoppedTask.self, from: data),
           stopped.cancelled { throw stopped }
        do { return try decoder.decode(T.self, from: data) }
        catch { throw ToolError(error: tr("无法读取处理结果。请检查应用是否完整，并重新选择备份。")) }
    }
}

let backupPath = "~/Library/Application Support/MobileSync/Backup"
private let backupRoot = URL(fileURLWithPath: (backupPath as NSString).expandingTildeInPath, isDirectory: true)
let green = Color(red: 0.04, green: 0.53, blue: 0.37)
// Foreground green for text and symbols on light and dark window surfaces.
let greenText = Color(nsColor: NSColor(name: nil) { appearance in
    if appearance.bestMatch(from: [.aqua,.darkAqua]) == .darkAqua {
        return NSColor(srgbRed: 0.40, green: 0.87, blue: 0.66, alpha: 1)
    }
    return NSColor(srgbRed: 0.025, green: 0.43, blue: 0.29, alpha: 1)
})

// Confirm the open Backup folder itself. Neither its parent nor a numbered
// device folder is a valid selection for this request.
@MainActor
final class BackupFolderOnly: NSObject, NSOpenSavePanelDelegate {
    let folder: URL
    init(_ folder: URL) { self.folder = folder.standardizedFileURL }

    func accepts(_ url: URL) -> Bool {
        url.isFileURL && url.standardizedFileURL.path == folder.path
    }

    func panel(_ sender: Any, shouldEnable url: URL) -> Bool { accepts(url) }

    func panel(_ sender: Any, validate url: URL) throws {
        guard accepts(url) else {
            throw ToolError(error: tr("此窗口只能允许读取「Backup」。要使用其他位置，请取消后点「手动选择文件夹…」。"))
        }
    }
}

final class ApplicationDelegate: NSObject, NSApplicationDelegate {
    static var processing = false
    static weak var activeControl: TaskControl?
    static var exporting = false
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if Self.processing {
            let alert = NSAlert()
            alert.messageText = tr("正在处理本机文件")
            if Self.exporting {
                alert.informativeText = tr("退出将停止本次导出。已完成的文件会保留，下次导出将从头开始。")
            } else {
                alert.informativeText = tr("如果现在退出，将无法查看本次处理结果。")
            }
            alert.addButton(withTitle: tr("继续等待"))
            alert.addButton(withTitle: Self.activeControl == nil ? tr("退出") : tr("停止并退出"))
            if alert.runModal() == .alertFirstButtonReturn {
                sender.windows.first { $0.identifier?.rawValue == "wechat" }?.makeKeyAndOrderFront(nil)
                return .terminateCancel
            }
            Self.activeControl?.stop()
        }
        return .terminateNow
    }
}

enum WorkspaceStep { case chats, settings, outcome }
enum ChatOrder { case latest, name, count }

enum Activity {
    case find, load, diagnose, export, verify, dictionary

    var stopLabel: String {
        switch self {
        case .export: return tr("停止导出")
        case .find: return tr("停止查找")
        case .load: return tr("停止读取")
        default: return tr("停止检查")
        }
    }
    var title: String {
        switch self {
        case .find: return tr("正在查找备份")
        case .load: return tr("正在读取聊天列表")
        case .diagnose: return tr("正在检查消息能否读取")
        case .export: return tr("正在导出聊天记录")
        case .verify: return tr("正在检查导出文件是否有变化")
        case .dictionary: return tr("正在检查本机字典")
        }
    }
}

enum MessageScope: String, Identifiable {
    case selected, filtered, all
    var title: String {
        switch self {
        case .selected: return tr("已勾选")
        case .filtered: return tr("筛选结果")
        case .all: return tr("全部聊天")
        }
    }
    var id: String { rawValue }

    func buttonTitle(_ count: Int) -> String {
        switch self {
        case .selected: return tr("检查已勾选的 {0} 个聊天", count)
        case .filtered: return tr("检查筛选出的 {0} 个聊天", count)
        case .all: return tr("检查全部 {0} 个聊天", count)
        }
    }
}

struct MessageCheck: Identifiable {
    let id = UUID()
    let report: DiagnosticReport
    let selection: Set<String>
    let scope: MessageScope
}

struct Notice: Identifiable {
    let id = UUID()
    let title: String
    let message: String
    var canChooseBackup = false
}

@MainActor
final class Model: ObservableObject {
    @Published private(set) var source: URL?
    private var sourceDevice: BackupChoice?
    var sourceLabel: String {
        guard let source else { return "" }
        if let device = sourceDevice {
            let copy = sourceNumber.map { tr("（第 {0} 份）", $0) } ?? ""
            return "\(device.displayName)\(copy)  ·  \(device.detail)"
        }
        return tr("微信数据库  ·  ") + (source.path as NSString).abbreviatingWithTildeInPath
    }
    var briefSource: String {
        guard let device = sourceDevice else { return sourceLabel }
        let copy = sourceNumber.map { tr("（第 {0} 份）", $0) } ?? ""
        return "\(device.displayName)\(copy) · \(device.shortDate)"
    }
    private var sourceNumber: Int?
    private(set) var sourceToken: String?
    private(set) var databaseOnly = false
    @Published private(set) var sourceChanged = false
    @Published var backupSearch: BackupSearch?
    @Published var step: WorkspaceStep = .chats
    @Published private(set) var previousStep: WorkspaceStep?
    @Published var output = Model.defaultOutput
    static var defaultOutput: URL {
        FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first
            ?? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Downloads")
    }
    @Published private(set) var sessions = [Chat]()
    @Published private(set) var visible = [Chat]()
    @Published private(set) var accounts = [String]()
    @Published private(set) var order: ChatOrder = .latest
    @Published private(set) var ascending = false
    @Published var browser: ChatTarget?
    @Published var query = "" { didSet { filter() } }
    @Published var kind: ChatKind = .all { didSet { filter() } }
    @Published var account = "" { didSet { filter() } }
    @Published private(set) var selected = Set<String>() {
        didSet {
            chosen = sessions.filter { selected.contains($0.id) }
            chosenMessages = chosen.reduce(0) { $0 + $1.count }
            selectedAccounts = Set(chosen.map(\.account)).count
        }
    }
    private(set) var chosen = [Chat]()
    private(set) var chosenMessages = 0
    private(set) var selectedAccounts = 0
    @Published private(set) var activity: Activity? {
        didSet {
            ApplicationDelegate.processing = busy
            ApplicationDelegate.exporting = activity == .export
        }
    }
    var busy: Bool { activity != nil }
    @Published private(set) var progress = ""
    @Published private(set) var control: TaskControl? {
        didSet { ApplicationDelegate.activeControl = control }
    }
    @Published var notice: Notice?
    @Published private(set) var outcome: ExportOutcome?
    @Published private(set) var warnings = [String]()
    @Published var options = ArchiveOptions()
    @Published private(set) var destinationStatus: DestinationStatus?
    @Published var reviewSelection = false
    @Published var messageCheck: MessageCheck?
    @Published private(set) var lastCheck: MessageCheck?
    @Published private(set) var dictionary: DictionaryStatus?
    @Published private(set) var checkingDictionary = false
    private var job: UUID?
    private var destinationRequest: UUID?

    var canExport: Bool {
        !busy && source != nil && !sourceChanged && !selected.isEmpty && options.valid && destinationStatus?.canSave == true
    }

    var hiddenCount: Int { selected.count - visible.lazy.filter { self.selected.contains($0.id) }.count }
    var allVisibleSelected: Bool { !visible.isEmpty && visible.allSatisfy { selected.contains($0.id) } }
    var hasFilters: Bool { !query.isEmpty || kind != .all || !account.isEmpty }

    var sourceNotice: String? {
        if sourceChanged { return tr("备份已变化或无法读取。请重新读取，并核对要导出的聊天。") }
        return warnings.first.map(statusText)
    }

    var selectedCheck: MessageCheck? {
        guard let lastCheck, lastCheck.selection == selected else { return nil }
        return lastCheck
    }

    func showMessage(_ title: String, _ message: String, canChooseBackup: Bool = false) {
        notice = Notice(title: title, message: message, canChooseBackup: canChooseBackup)
    }

    func openSettings() {
        guard !busy, source != nil, !selected.isEmpty, !sourceChanged else { return }
        previousStep = nil
        step = .settings
        refreshCapacity()
    }

    func showLastOutcome() {
        guard !busy, outcome != nil, step != .outcome else { return }
        previousStep = step
        step = .outcome
    }

    func goBack() {
        guard !busy else { return }
        if previousStep == .settings && !sourceChanged && !selected.isEmpty {
            openSettings()
        } else {
            previousStep = nil
            step = .chats
        }
    }

    func chooseOtherChats() {
        guard !busy, step == .outcome, previousStep == nil, case .saved = outcome else { return }
        selected = []
        resetFilters()
        step = .chats
    }

    func returnHome() {
        guard !busy else { return }
        clearSource()
        output = Self.defaultOutput
        options = ArchiveOptions()
    }

    private func clearSource() {
        destinationRequest = nil
        destinationStatus = nil
        step = .chats
        previousStep = nil
        source = nil
        sourceToken = nil
        sourceChanged = false
        sourceDevice = nil
        sourceNumber = nil
        databaseOnly = false
        sessions = []
        order = .latest
        ascending = false
        browser = nil
        accounts = []
        selected = []
        resetFilters()
        outcome = nil
        warnings = []
        lastCheck = nil
        messageCheck = nil
        reviewSelection = false
    }

    func chooseExportForVerification() {
        guard !busy else { return }
        chooseFolder(title: tr("检查复制后的导出文件"), prompt: tr("检查文件"),
                     hint: tr("请选择复制后的整个导出文件夹。只检查文件有没有缺失或改动，不会修改文件。"),
                     start: output, create: false, picked: verifyExport)
    }

    func verifyExport(_ folder: URL) {
        guard !busy else { return }
        let control = TaskControl()
        perform(.verify, message: tr("正在核对导出文件，文件较多时可能需要几分钟…"), control: control,
                task: { notify in
            try OfflineTool.verifyExport(folder, control: control, notify: notify)
        }, onFailure: { [weak self] error in
            self?.showMessage(tr("未能确认导出文件完整"), error.userMessage)
        }) { [weak self] result in
            let title = result.mode == "checksum" ? tr("导出文件与原来一致") : tr("仅检查了文件结构")
            self?.showMessage(title, statusText(result.message))
        }
    }

    func refreshDictionary() async {
        guard !checkingDictionary, !busy else { return }
        checkingDictionary = true
        defer { checkingDictionary = false }
        do {
            dictionary = try await Task.detached(priority: .utility) {
                try OfflineTool.run(DictionaryStatus.self)
            }.value
        } catch {
            dictionary = DictionaryStatus(ready: false, message: error.localizedDescription)
        }
    }

    func chooseDictionary() {
        guard !busy, !checkingDictionary else { return }
        let panel = NSOpenPanel()
        panel.title = tr("选择微信消息字典或 iPhone 微信安装包")
        panel.prompt = tr("核对并导入")
        panel.message = tr("仅在消息提示需要微信 5 号字典时使用。可选择已有的字典文件或 iPhone 微信安装包（.ipa），只保存字典，不会安装微信。")
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.canCreateDirectories = false
        panel.allowsMultipleSelection = false
        panel.canDownloadUbiquitousContents = false
        // Leave content types unrestricted so dictionaries without an extension can be selected.
        if let window = NSApp.keyWindow {
            panel.beginSheetModal(for: window) { response in
                if response == .OK, let url = panel.url { self.loadDictionary(url) }
            }
        } else if panel.runModal() == .OK, let url = panel.url {
            loadDictionary(url)
        }
    }

    private func loadDictionary(_ url: URL) {
        guard url.isFileURL else { return }
        perform(.dictionary, message: tr("正在核对微信消息字典…"), task: { notify in
            try OfflineTool.run(DictionaryStatus.self, dictionary: url, notify: notify)
        }, onFailure: { [weak self] error in
            // A rejected replacement may leave a previous, valid dictionary in the cache.
            self?.showMessage(tr("字典未导入"), error.userMessage)
            Task { await self?.refreshDictionary() }
        }) { [self] status in
            dictionary = status
            lastCheck = nil
            showMessage(status.ready ? tr("消息字典已导入") : tr("字典未导入"), status.ready
                        ? tr("下次查看、检查和导出消息时会自动使用。已导出的文件不会变化，如需更新，请重新导出。")
                        : statusText(status.message))
        }
    }

    // Scope is an explicit user choice. Filtering must never expand an
    // empty selection into an unsolicited scan of every account.
    func checkTargets(in scope: MessageScope) -> Set<String> {
        switch scope {
        case .selected: return selected
        case .filtered: return hasFilters ? Set(visible.map(\.id)) : []
        case .all: return Set(sessions.map(\.id))
        }
    }

    var checkScopes: [MessageScope] {
        guard source != nil, !sessions.isEmpty, !sourceChanged else { return [] }
        var scopes: [MessageScope] = []
        if !selected.isEmpty { scopes.append(.selected) }
        if hasFilters, !visible.isEmpty, visible.count < sessions.count,
           checkTargets(in: .filtered) != selected {
            scopes.append(.filtered)
        }
        if selected.count < sessions.count { scopes.append(.all) }
        return scopes
    }

    func checkMessages(in scope: MessageScope) {
        guard let source, !busy, !sourceChanged, !sessions.isEmpty else { return }
        let targets = checkTargets(in: scope)
        guard !targets.isEmpty else { return }
        let version = sourceToken
        let control = TaskControl()
        perform(.diagnose, message: tr("准备检查 {0} 个聊天的消息…", targets.count), control: control, task: { notify in
            try OfflineTool.run(DiagnosticReport.self, source: source, ids: Array(targets), diagnosing: true,
                                sourceToken: version, control: control, notify: notify)
        }) { [self] summary in
            let check = MessageCheck(report: summary, selection: targets, scope: scope)
            lastCheck = check
            messageCheck = check
        }
    }

    func browse(_ chat: Chat, photos: Bool = false) {
        guard !busy, !sourceChanged, let source, let version = sourceToken, browser == nil else { return }
        browser = ChatTarget(chat: chat, source: source, version: version, photos: photos, databaseOnly: databaseOnly)
    }

    func browserSourceChanged(_ target: ChatTarget) {
        if target.source == source && target.version == sourceToken { sourceChanged = true }
    }

    func refreshCapacity() {
        guard let source, step == .settings, !busy else { return }
        let folder = output
        let request = UUID()
        destinationRequest = request
        destinationStatus = nil
        Task {
            let status = await Task.detached(priority: .utility) {
                try? OfflineTool.destination(folder, source: source)
            }.value
            guard request == destinationRequest, folder == output else { return }
            destinationStatus = status ?? DestinationStatus(freeBytes: nil, reserveBytes: 0,
                                                           problem: tr("无法检查保存位置。请重新选择文件夹。"))
        }
    }

    // Keep the active account by identity, never by a translated label.
    func refreshLanguage() {
        guard !sessions.isEmpty else { return }
        let active = sessions.firstIndex { $0.account == account }
        var updated = sessions
        Chat.labelAccounts(&updated)
        sessions = updated
        accounts = Array(Set(updated.map(\.account))).sorted()
        chosen = updated.filter { selected.contains($0.id) }
        account = active.map { updated[$0].account } ?? ""
    }

    func filter() {
        visible = matchingChats(sessions, query: query, kind: kind, account: account)
    }

    func resetFilters() {
        query = ""
        kind = .all
        account = ""
    }

    func toggle(_ id: String) {
        guard !busy else { return }
        if selected.contains(id) { selected.remove(id) } else { selected.insert(id) }
    }

    func toggleVisible() {
        guard !busy else { return }
        if allVisibleSelected { selected.subtract(visible.map(\.id)) }
        else { selected.formUnion(visible.map(\.id)) }
    }

    func sortChats(by column: ChatOrder) {
        ascending = column == order ? !ascending : column == .name
        order = column
        sessions.sort { left, right in
            switch column {
            case .name:
                let result = left.name.localizedStandardCompare(right.name)
                if result != .orderedSame { return result == (ascending ? .orderedAscending : .orderedDescending) }
            case .count:
                if left.count != right.count { return ascending ? left.count < right.count : left.count > right.count }
            case .latest:
                if left.latest != right.latest { return ascending ? left.latest < right.latest : left.latest > right.latest }
            }
            return left.id < right.id
        }
        chosen = sessions.filter { selected.contains($0.id) }
        filter()
    }

    func applyReview(_ ids: Set<String>) {
        guard !busy else { return }
        selected.formIntersection(ids)
        if selected.isEmpty { step = .chats }
    }

    func chooseSource() {
        findBackups(in: backupRoot)
    }

    func findBackups(in folder: URL, afterPanel: Bool = false) {
        let control = TaskControl()
        perform(.find, message: tr("正在查找本机备份…"), control: control, task: { _ in
            try OfflineTool.backups(in: folder, control: control)
        }) { [self] list in
            if folder == backupRoot && list.shouldRequestAccess(afterPanel: afterPanel) {
                requestBackupAccess()
                return
            }
            backupSearch = BackupSearch(root: folder, list: list)
        }
    }

    private func requestBackupAccess() {
        guard !busy else { return }
        chooseFolder(title: tr("允许读取 iPhone 备份"), prompt: tr("允许"),
                     hint: tr("直接点「允许」即可查看「Backup」中的备份列表。无需选择下方的文件夹。"),
                     start: backupRoot, create: false, restrictToStart: true) { folder in
            self.findBackups(in: folder, afterPanel: true)
        }
    }

    func browseForBackup() {
        guard !busy else { return }
        chooseFolder(title: tr("选择备份位置"), prompt: tr("选择此文件夹"),
                     hint: tr("选中「Backup」即可，无需打开。也可以选择其他位置的备份或微信数据库文件夹。"),
                     start: backupRoot.deletingLastPathComponent(), create: false) { folder in
            self.findBackups(in: folder, afterPanel: true)
        }
    }

    func useBackup(_ choice: BackupChoice, from search: BackupSearch) {
        guard !busy, choice.available else { return }
        let path = choice.location(in: search.root)
        load(path, number: search.numbers[choice.folder])
    }

    func chooseOutput() {
        chooseFolder(title: tr("选择导出位置"), prompt: tr("选择文件夹"),
                     hint: tr("每次导出都会在这里新建一个文件夹。"),
                     start: output, create: true) {
            self.output = $0
            self.destinationStatus = nil
            self.refreshCapacity()
        }
    }

    private func chooseFolder(title: String, prompt: String, hint: String,
                              start: URL, create: Bool, restrictToStart: Bool = false,
                              picked: @escaping (URL) -> Void) {
        let restriction = restrictToStart ? BackupFolderOnly(start) : nil
        let panel = NSOpenPanel()
        if restrictToStart { panel.identifier = NSUserInterfaceItemIdentifier("BackupFolderAccess") }
        panel.title = title
        panel.prompt = prompt
        panel.message = hint
        panel.directoryURL = start
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.canCreateDirectories = create
        panel.canDownloadUbiquitousContents = false
        panel.delegate = restriction
        // NSOpenPanel holds its delegate weakly. Keep it alive through completion.
        let complete: (NSApplication.ModalResponse) -> Void = { response in
            guard response == .OK, let url = panel.url, restriction?.accepts(url) != false else { return }
            picked(url)
        }
        if let window = NSApp.keyWindow {
            panel.beginSheetModal(for: window, completionHandler: complete)
        } else {
            complete(panel.runModal())
        }
    }

    private func perform<T>(_ activity: Activity, message: String, control: TaskControl? = nil,
                            task: @escaping (@escaping @Sendable (String) -> Void) throws -> T,
                            onFailure: ((ToolError) -> Void)? = nil,
                            success: @escaping (T) -> Void) {
        guard !busy else { return }
        let token = UUID()
        job = token
        self.activity = activity
        self.control = control
        progress = message
        notice = nil
        let notify: @Sendable (String) -> Void = { [weak self] line in
            // Ignore diagnostics from the interpreter and system tools.
            guard line.hasPrefix("正在") || line.hasPrefix("已扫描") || line.hasPrefix("已核对") else { return }
            DispatchQueue.main.async { [weak self] in
                guard let self, job == token, control?.stopping != true else { return }
                progress = line
            }
        }
        Task {
            let response = await Task.detached(priority: .userInitiated) { try task(notify) }.result
            guard job == token else { return }
            job = nil
            self.control = nil
            self.activity = nil
            progress = ""
            switch response {
            case .success(let value):
                if activity == .export || control?.stopping != true { success(value) }
            case .failure(let stopped as StoppedTask):
                if activity == .export {
                    outcome = .stopped(stopped.output)
                    step = .outcome
                }
            case .failure(let error):
                let failure = error as? ToolError ?? ToolError(error: tr("操作未完成。请检查所选文件和磁盘状态后再试。"))
                if failure.sourceChanged == true && [.export, .diagnose].contains(activity) {
                    sourceChanged = true
                }
                if activity == .export {
                    outcome = .failed(failure)
                    step = .outcome
                } else if let onFailure {
                    onFailure(failure)
                } else {
                    showMessage(tr("操作未完成"), failure.userMessage)
                }
            }
            refreshCapacity()
        }
    }

    func load(_ path: URL, number: Int? = nil) {
        guard !busy else { return }
        let control = TaskControl()
        perform(.load, message: tr("正在读取微信聊天列表…"), control: control, task: { notify in
            var index = try OfflineTool.run(IndexResult.self, source: path, control: control, notify: notify)
            Chat.labelAccounts(&index.sessions)
            return index
        }, onFailure: { [self] failure in
            let backupChanged = source != nil && source != path
            if source == path { sourceChanged = true }
            let detail = backupChanged ? tr("\n\n当前仍是上一次读取的备份，原来的勾选已保留。") : ""
            showMessage(tr("无法读取这份备份"), failure.userMessage + detail, canChooseBackup: true)
        }) { [self] index in
            let sameSource = source == path && sourceToken == index.sourceToken
            let previous = sameSource ? selected : []
            let changed = source == path && !sameSource && !selected.isEmpty
            if !sameSource {
                if source != nil { output = Self.defaultOutput }
                clearSource()
                options = ArchiveOptions()
                if index.databaseOnly { options.textOnly() }
            }
            source = path
            sourceToken = index.sourceToken
            sourceChanged = false
            sourceDevice = index.device
            if index.device != nil { sourceNumber = number ?? sourceNumber }
            databaseOnly = index.databaseOnly
            dictionary = index.dictionary
            warnings = index.warnings
            order = .latest
            ascending = false
            sessions = index.sessions
            accounts = Array(Set(sessions.map(\.account))).sorted()
            selected = previous.intersection(sessions.map(\.id))
            resetFilters()
            step = .chats
            previousStep = nil
            if changed { showMessage(tr("备份已更新"), tr("已清除之前的勾选，保存位置恢复为「下载」。请从新列表中重新选择聊天。")) }
        }
    }

    func export() {
        guard let source, step == .settings, canExport else { return }
        let ids = chosen.map(\.id)
        let destination = output
        let settings = options
        let version = sourceToken
        let control = TaskControl()
        perform(.export, message: tr("正在准备导出 {0} 个聊天…", ids.count), control: control, task: { notify in
            try OfflineTool.run(ExportResult.self, source: source, output: destination, options: settings,
                                ids: ids, sourceToken: version, control: control, notify: notify)
        }) { [self] in
            outcome = .saved($0)
            step = .outcome
        }
    }

    func stopTask() {
        guard let control, !control.stopping, activity != nil else { return }
        control.stop()
        progress = tr("正在停止…")
    }

    func showInFinder(_ folders: [String]) {
        let urls = folders.map { URL(fileURLWithPath: $0, isDirectory: true) }
            .filter { FileManager.default.fileExists(atPath: $0.path) }
        guard !urls.isEmpty else {
            showMessage(tr("没有找到文件夹"), tr("文件夹可能已经被移动或改名。请在访达中查看原来的保存位置。"))
            return
        }
        NSWorkspace.shared.activateFileViewerSelecting(urls)
    }

    func openFolder(_ folder: URL) {
        let attrs = try? folder.resourceValues(forKeys: [.isDirectoryKey, .isSymbolicLinkKey])
        guard folder.isFileURL, attrs?.isDirectory == true, attrs?.isSymbolicLink == false,
              NSWorkspace.shared.open(folder) else {
            showMessage(tr("无法打开文件夹"), tr("请在访达中确认文件夹仍在原来的位置。"))
            return
        }
    }

    func showArchive(_ archive: ExportResult) {
        guard archive.html else { return }
        openReader(archive.page)
    }

    private func openReader(_ page: URL) {
        let folder = page.deletingLastPathComponent()
        let help = tr("请在访达里打开导出文件夹中的「{0}」。", page.lastPathComponent)
        let attrs = try? page.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey])
        guard page.isFileURL, attrs?.isRegularFile == true, attrs?.isSymbolicLink == false,
              !FileManager.default.fileExists(atPath: folder.appendingPathComponent("未完成.partial").path),
              FileManager.default.isReadableFile(atPath: page.path) else {
            showMessage(tr("未找到离线网页"), tr("请确认导出文件夹内是否有「{0}」。", page.lastPathComponent))
            return
        }
        // Resolve the user's browser locally. The only file opened is the exported index.
        let workspace = NSWorkspace.shared
        let browser = URL(string: "https:").flatMap { workspace.urlForApplication(toOpen: $0) }
            ?? workspace.urlForApplication(withBundleIdentifier: "com.apple.Safari")
        guard let browser else {
            showMessage(tr("找不到浏览器"), help)
            return
        }
        workspace.open([page], withApplicationAt: browser, configuration: NSWorkspace.OpenConfiguration()) { _, e in
            if e != nil {
                DispatchQueue.main.async {
                    self.showMessage(tr("无法打开离线网页"), help)
                }
            }
        }
    }
}

struct DiagnosticReport: Decodable {
    let note: String
    let sourceWarning: String
    let total: Int
    let skipped: Int
    let counts: [String: Int]
    let fixed: Int
    let dictReady: Bool
    let candidates: Int
    let recovered: Int
    let textCandidates: Int
    let textRecovered: Int
    let previousSkipped: Int
}

#if !WORKFLOW_TESTS
@main
struct WeChatExportApp: App {
    @NSApplicationDelegateAdaptor(ApplicationDelegate.self) private var delegate
    var body: some Scene {
        Window(AppIdentity.windowTitle, id: "wechat") { ExportView() }
            .defaultSize(width: 940, height: 700)
            .windowResizability(.contentMinSize)
            .commands { ArchiveHelpCommands() }
    }
}
#endif
