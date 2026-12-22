import Foundation
import SwiftUI
import ImageIO

enum RecordKind: String, Codable, CaseIterable {
    case all, image, video, file, link, audio, sticker, text, reply, applet, payment, system, other

    var visual: Bool { self == .image || self == .sticker }
    var audiovisual: Bool { self == .audio || self == .video }

    var label: String {
        switch self {
        case .all: return tr("全部")
        case .image: return tr("图片")
        case .video: return tr("视频")
        case .file: return tr("文件")
        case .link: return tr("链接")
        case .audio: return tr("语音")
        case .sticker: return tr("表情包")
        case .text: return tr("文字")
        case .reply: return tr("引用")
        case .applet: return tr("小程序")
        case .payment: return tr("转账与红包")
        case .system: return tr("系统消息")
        case .other: return tr("其他消息")
        }
    }
}

struct ChatTarget: Identifiable {
    let id = UUID()
    let chat: Chat
    let source: URL
    let version: String
    let photos: Bool
    let databaseOnly: Bool
}

struct RecordFilter: Equatable {
    var kind = RecordKind.all
    var keyword = ""
    var start: Date?
    var end: Date?
    var senders = Set<String>()

    var active: Bool { kind != .all || !keyword.isEmpty || start != nil || !senders.isEmpty }
    var terms: [String] { keyword.split(whereSeparator: \.isWhitespace).map(String.init) }
    var request: BrowseRequest {
        var req = BrowseRequest(op: "page")
        req.kind = kind
        req.q = keyword
        req.senders = senders.sorted()
        if let start, let end {
            let calendar = Calendar(identifier: .gregorian)
            req.start = Int(calendar.startOfDay(for: start).timeIntervalSince1970)
            // A calendar day need not have 24 hours.
            let after = calendar.date(byAdding: .day, value: 1, to: calendar.startOfDay(for: end))
            req.end = after.map { Int($0.timeIntervalSince1970) }
        }
        return req
    }
}

struct BrowseRequest: Encodable {
    let op: String
    var page: Int?
    var kind: RecordKind?
    var q: String?
    var start: Int?
    var end: Int?
    var senders: [String]?
    var anchor: Int?
    var id: Int?
    var large: Bool?
    var offset: Int?
    var stream: Int?
    var length: Int?
}

struct PhotoSequence: Decodable {
    struct Target: Decodable { let id, page: Int }
    let position, total: Int
    let previous, next: Target?
}

struct ChatRecord: Identifiable, Decodable {
    let sequence: PhotoSequence?
    let duration: Double?
    let id, stamp, part: Int
    let who, text, issue: String
    let kind: RecordKind
    let me, more: Bool
    let senderRole: String?

    var displaySender: String {
        if me { return tr("我") }
        if kind == .system { return tr("系统") }
        if senderRole == "unknown" { return tr("方向未知") }
        if senderRole == "unidentified" { return tr("无法识别的发言人") }
        return who
    }

    var displayText: String {
        if !issue.isEmpty {
            if issue == "需要 Zstd 字典（编号 5）" { return tr("这条消息需要微信 5 号字典才能读出") }
            return tr("无法读取正文") + " · " + statusText(issue)
        }
        // Translate only generated type labels, never a user's text or file name.
        switch kind {
        case .image, .video, .audio, .file, .sticker, .link, .applet, .payment:
            guard text.first == "[", let end = text.firstIndex(of: "]"), text.distance(from: text.startIndex, to: end) < 12 else { return text }
            return tr(String(text[...end])) + String(text[text.index(after: end)...])
        default: return text
        }
    }
    var time: String {
        guard stamp > 0 else { return tr("时间未知") }
        return Date(timeIntervalSince1970: Double(stamp)).formatted(
            .dateTime.year().month(.twoDigits).day(.twoDigits).hour().minute().second()
                .locale(InterfaceSettings.shared.current.locale))
    }
}

struct RecordPage: Decodable {
    let messages: [ChatRecord]
    let total, pages, page, first, last, unreadable: Int
    let needsDictionary: Bool?
    let sourceWarning: String
}

struct ChatMember: Identifiable, Decodable {
    let id, name, handle: String
    let count: Int
    var displayName: String {
        switch id {
        case "system": return tr("系统")
        case "unknown": return tr("方向未知")
        case "me": return tr("我")
        case "unidentified": return tr("无法识别的发言人")
        default: return name
        }
    }
}

struct MessagePart: Decodable {
    let text: String
    let page, pages: Int
}

struct DisplayPhoto {
    let pixels: CGImage?
    let thumbnail: Bool
    let reason: String?

    static func unavailable(_ text: String) -> Self {
        DisplayPhoto(pixels: nil, thumbnail: false, reason: text)
    }
}

private struct ImageReply: Decodable {
    let data: Data?
    let thumbnail: Bool
    let reason: String?
    let nextOffset: Int?
    let playable: Bool?

    // Downsample before decoding full-size pixels. Neither the backup's
    // filename nor a message-provided URL reaches an image loader.
    func decode(large: Bool) -> DisplayPhoto {
        guard let data, !data.isEmpty, data.count <= 16 * 1024 * 1024 else {
            return .unavailable(reason.map(statusText) ?? tr("备份中没有找到这张图片"))
        }
        let settings: [CFString: Any] = [kCGImageSourceShouldCache: false]
        guard let source = CGImageSourceCreateWithData(data as CFData, settings as CFDictionary),
              let props = CGImageSourceCopyPropertiesAtIndex(source, 0, settings as CFDictionary) as? [CFString: Any],
              let width = props[kCGImagePropertyPixelWidth] as? Int,
              let height = props[kCGImagePropertyPixelHeight] as? Int,
              (1...16384).contains(width), (1...16384).contains(height), width * height <= 40_000_000 else {
            return .unavailable(tr("图片尺寸过大或格式不支持"))
        }
        let options: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceShouldCacheImmediately: true,
            // Leave enough resolution for a Retina tile cropped to fill.
            kCGImageSourceThumbnailMaxPixelSize: min(max(width,height), large ? 4096 : 640)
        ]
        guard let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary) else {
            return .unavailable(tr("图片格式不支持或文件不完整"))
        }
        return DisplayPhoto(pixels: image, thumbnail: thumbnail, reason: nil)
    }
}

// The worker handles one request at a time. Closing its input is the only
// out-of-band operation, so an active SQLite scan can stop without waiting
// for a turn on the worker actor.
private final class BrowserInput: @unchecked Sendable {
    private let lock = NSLock()
    private var writer: FileHandle?
    private var closed = false

    func attach(_ handle: FileHandle) throws {
        lock.lock()
        defer { lock.unlock() }
        guard !closed else {
            try? handle.close()
            throw CancellationError()
        }
        _ = fcntl(handle.fileDescriptor, F_SETNOSIGPIPE, 1)
        writer = handle
    }

    func send(_ data: Data) throws {
        lock.lock()
        defer { lock.unlock() }
        guard let writer, !closed else { throw CancellationError() }
        guard data.count < 256 * 1024 else { throw ToolError(error: tr("筛选条件太长，请减少关键词或发言人。")) }
        var line = data
        line.append(10)
        try writer.write(contentsOf: line)
    }

    func close() {
        lock.lock()
        defer { lock.unlock() }
        closed = true
        try? writer?.close()
        writer = nil
    }
}

// A session belongs to one chat and one version of the selected source.
// The Python process holds read-only handles and any private WAL copy for
// the lifetime of the view. No HTTP server, web view, or exported archive.
actor BrowserSession {
    private struct Ready: Decodable { let ready: Bool }
    private struct Members: Decodable { let members: [ChatMember] }
    private final class SmallPhoto {
        let value: DisplayPhoto
        init(_ value: DisplayPhoto) { self.value = value }
    }

    private let target: ChatTarget
    private let input = BrowserInput()
    private var process: Process?
    private var exited: DispatchGroup?
    private var output: FileHandle?
    private var pending = Data()
    private let decoder = JSONDecoder()
    private let cache = NSCache<NSNumber, SmallPhoto>()
    private var ended = false

    init(target: ChatTarget) {
        self.target = target
        cache.totalCostLimit = 36 * 1024 * 1024
        cache.countLimit = 120
    }

    nonisolated func close() {
        input.close()
        Task { await self.finish() }
    }

    func finish() async {
        if !ended {
            ended = true
            input.close()
            cache.removeAllObjects()
            if let output {
                while !output.availableData.isEmpty {}
                try? output.close()
            }
            output = nil
            pending = Data()
        }
        // close(), window dismissal and the final consumer can all arrive
        // together. They wait on the same completion without spinning a run loop.
        if let exited {
            await withCheckedContinuation { (continuation: CheckedContinuation<Void, Never>) in
                exited.notify(queue: .global(qos: .utility)) { continuation.resume() }
            }
            self.exited = nil
        }
        process = nil
    }

    private func line() throws -> Data {
        guard let output else { throw CancellationError() }
        var result = Data()
        while true {
            if pending.isEmpty { pending = output.availableData }
            guard !pending.isEmpty, result.count + pending.count < 26 * 1024 * 1024 else {
                throw ToolError(error: tr("读取中断。请确认备份仍可访问，然后重新打开聊天。"))
            }
            if let end = pending.firstIndex(of: 10) {
                result.append(pending[..<end])
                pending.removeSubrange(...end)
                if result.first == 44 { result.removeFirst() }
                return result
            }
            result.append(pending)
            pending.removeAll(keepingCapacity: true)
        }
    }

    private func decode<T: Decodable>(_ data: Data) throws -> T {
        do { return try decoder.decode(T.self, from: data) }
        catch {
            if let failure = try? decoder.decode(ToolError.self, from: data) { throw failure }
            if let stop = try? decoder.decode(StoppedTask.self, from: data), stop.cancelled {
                throw CancellationError()
            }
            throw error
        }
    }

    private func open() throws {
        guard !ended else { throw CancellationError() }
        if process != nil { return }
        let worker = try OfflineTool.worker(arguments: ["browse", "--source", target.source.path,
                                                        "--source-token", target.version, "--cancel-on-eof"])
        let incoming = Pipe(), outgoing = Pipe()
        worker.standardInput = incoming
        worker.standardOutput = outgoing
        worker.standardError = FileHandle.nullDevice
        exited = try OfflineTool.launch(worker)
        process = worker
        output = outgoing.fileHandleForReading
        try input.attach(incoming.fileHandleForWriting)
        try input.send(JSONEncoder().encode([target.chat.id]))
        let header = try line()
        if header != Data("{\"responses\":[".utf8) {
            let _: Ready = try decode(header)
            throw ToolError(error: tr("聊天读取组件返回了无法识别的结果。"))
        }
        let response: Ready = try decode(line())
        guard response.ready else { throw ToolError(error: tr("无法读取这个聊天。")) }
    }

    private func ask<T: Decodable>(_ request: BrowseRequest) throws -> T {
        try Task.checkCancellation()
        do {
            try open()
            try input.send(JSONEncoder().encode(request))
            let data = try line()
            // A cancelled open still needs its stream number so it can be released.
            if request.op != "media" { try Task.checkCancellation() }
            return try decode(data)
        } catch is CancellationError {
            throw CancellationError()
        } catch let error as ToolError {
            if error.sourceChanged == true || process?.isRunning != true { close() }
            throw error
        } catch {
            close()
            throw ToolError(error: tr("无法加载聊天内容。请检查备份是否仍可读取。"))
        }
    }

    func page(filter: RecordFilter, number: Int? = nil, anchor: Int? = nil) throws -> RecordPage {
        var query = filter.request
        query.page = number
        query.anchor = anchor
        return try ask(query)
    }

    func members() throws -> [ChatMember] {
        let response: Members = try ask(BrowseRequest(op: "members"))
        return response.members.sorted { a,b in
            if a.count != b.count { return a.count > b.count }
            return a.name.localizedStandardCompare(b.name) == .orderedAscending
        }
    }

    func fullText(_ id: Int, part: Int = 0) throws -> MessagePart {
        try ask(BrowseRequest(op: "text", page: part, id: id))
    }

    func poster(_ id: Int) throws -> VideoPoster {
        var request = BrowseRequest(op: "poster", id: id)
        while true {
            let response: ImageReply = try ask(request)
            let pixels = response.decode(large: false).pixels
            if pixels == nil, let next = response.nextOffset, next > (request.offset ?? 0) {
                request.offset = next
                continue
            }
            return VideoPoster(pixels: pixels, reason: response.playable == true ? nil : response.reason.map(statusText) ?? tr("视频不可用"))
        }
    }

    func openMedia(_ id: Int, offset: Int) throws -> PlaybackSource {
        try ask(BrowseRequest(op: "media", id: id, offset: offset))
    }

    func mediaBytes(_ stream: Int, offset: Int, length: Int) throws -> Data {
        struct Response: Decodable { let data: Data }
        let response: Response = try ask(BrowseRequest(op: "range", offset: offset, stream: stream, length: length))
        guard response.data.count == length else { throw ToolError(error: tr("媒体文件读取中断。")) }
        return response.data
    }

    func releaseMedia(_ stream: Int) {
        struct Response: Decodable { let released: Bool }
        guard !ended, process != nil else { return }
        let _: Response? = try? ask(BrowseRequest(op: "release", stream: stream))
    }

    func image(_ id: Int, large: Bool) throws -> DisplayPhoto {
        try Task.checkCancellation()
        let key = NSNumber(value: id)
        if !large, let saved = cache.object(forKey: key) { return saved.value }
        var request = BrowseRequest(op: "image", id: id, large: large)
        while true {
            let response: ImageReply = try ask(request)
            let photo = response.decode(large: large)
            if let pixels = photo.pixels {
                if !large {
                    cache.setObject(SmallPhoto(photo), forKey: key, cost: pixels.height * pixels.bytesPerRow)
                }
                return photo
            }
            guard let next = response.nextOffset, next > (request.offset ?? 0) else { return photo }
            request.offset = next
        }
    }

    deinit { input.close() }
}

// Number zero in the reader is always the newest page. On screen, a chat
// runs oldest to newest, while search results and photos run newest first.
struct BrowserPage: Identifiable {
    let id = UUID()
    let filter: RecordFilter
    let focus: Int?
    let startAtBottom: Bool
    private(set) var result: RecordPage
    private(set) var sections: [RecordPage]

    init(filter: RecordFilter, result: RecordPage, focus: Int?, startAtBottom: Bool? = nil) {
        self.filter = filter
        self.result = result
        self.sections = [result]
        self.focus = focus
        self.startAtBottom = startAtBottom ?? !filter.active
    }

    var step: Int { filter.active ? 1 : -1 }
    var displayNumber: Int { filter.active ? result.page + 1 : result.pages - result.page }
    func number(at position: Int) -> Int { filter.active ? position - 1 : result.pages - position }
    var pictures: [ChatRecord] { result.messages.filter { $0.kind.visual } }

    func section(containing id: Int) -> RecordPage? {
        sections.first { section in section.messages.contains { $0.id == id } }
    }

    mutating func use(_ number: Int) {
        if let section = sections.first(where: { $0.page == number }) { result = section }
    }

    func canExtend(to number: Int) -> Bool {
        guard (0..<result.pages).contains(number), let first = sections.first, let last = sections.last else {
            return false
        }
        // Never remove the visible page when trimming the far edge.
        if number == first.page - step { return sections.count < 3 || result.page != last.page }
        if number == last.page + step { return sections.count < 3 || result.page != first.page }
        return false
    }

    mutating func extend(_ section: RecordPage) {
        guard canExtend(to: section.page), let first = sections.first else { return }
        if section.page == first.page - step {
            sections.insert(section, at: 0)
            if sections.count > 3 { sections.removeLast() }
        } else {
            sections.append(section)
            if sections.count > 3 { sections.removeFirst() }
        }
    }
}

@MainActor
final class ChatBrowser: ObservableObject {
    let target: ChatTarget
    let playback = ChatPlayback()
    private(set) var session: BrowserSession
    @Published private(set) var current: BrowserPage?
    @Published private(set) var previous: BrowserPage?
    @Published private(set) var loading: String?
    @Published private(set) var members: [ChatMember]?
    @Published private(set) var failure: String?
    @Published private(set) var stale = false
    @Published private(set) var pendingFilter: RecordFilter?
    @Published var keyword = ""
    @Published var memberPicker = false
    @Published private(set) var picture: ChatRecord?
    @Published private(set) var fullMessage: ChatRecord?
    @Published private(set) var video: ChatRecord?
    @Published private(set) var selectedPhoto: Int?
    @Published private(set) var extending: Int?
    private var visibleTiles: [Int] = []
    private var extraPage: Task<Void, Never>?
    private var job: Task<Void, Never>?
    private var typing: Task<Void, Never>?
    private var closed = false

    init(target: ChatTarget) {
        self.target = target
        self.session = BrowserSession(target: target)
    }

    var filter: RecordFilter {
        pendingFilter ?? current?.filter ?? RecordFilter(kind: target.photos ? .image : .all)
    }
    var inContext: Bool { previous != nil }
    var covered: Bool { picture != nil || fullMessage != nil || video != nil }
    var backLabel: String {
        guard let previous else { return tr("返回聊天列表") }
        switch previous.filter.kind {
        case .image: return tr("返回图片列表")
        case .sticker: return tr("返回表情包")
        default: return previous.filter.keyword.isEmpty ? tr("返回筛选结果") : tr("返回搜索结果")
        }
    }
    var picturePosition: String? {
        guard let sequence = picture?.sequence else { return nil }
        return "\(sequence.position) / \(sequence.total)"
    }
    var showingPhotos: Bool { filter.kind.visual }
    var currentPhoto: ChatRecord? {
        guard let current, current.filter.kind.visual, !covered else { return nil }
        let id = selectedPhoto.flatMap { visibleTiles.contains($0) ? $0 : nil } ?? visibleTiles.first
        if let id, let section = current.section(containing: id) {
            return section.messages.first { $0.id == id }
        }
        return current.pictures.first
    }
    var canType: Bool { !stale && (loading == nil || (current != nil && pendingFilter != nil)) }

    func start() {
        guard current == nil, job == nil else { return }
        show(filter)
    }

    func close() {
        guard !closed else { return }
        closed = true
        playback.stop()
        video = nil
        cancelExtension()
        selectedPhoto = nil
        typing?.cancel()
        job?.cancel()
        job = nil
        session.close()
        current = nil
        pendingFilter = nil
        previous = nil
        members = nil
        fullMessage = nil
        picture = nil
        keyword = ""
    }

    func stop() {
        guard !closed, job != nil else { return }
        playback.stop()
        typing?.cancel()
        pendingFilter = nil
        job?.cancel()
        job = nil
        session.close()
        session = BrowserSession(target: target)
        loading = nil
        keyword = filter.keyword
        if current == nil { failure = tr("已停止读取。") }
    }

    func handle(_ error: Error) {
        guard !closed, !stale, !(error is CancellationError) else { return }
        pendingFilter = nil
        playback.stop()
        video = nil
        picture = nil
        fullMessage = nil
        let problem = error as? ToolError
        failure = problem?.userMessage ?? tr("聊天读取中断，请重试。")
        cancelExtension()
        if problem?.sourceChanged == true {
            stale = true
            typing?.cancel()
            job?.cancel()
            job = nil
            loading = nil
            current = nil
            previous = nil
            members = nil
            memberPicker = false
            session.close()
        }
    }

    private func load<T>(_ label: String, operation: @escaping (BrowserSession) async throws -> T,
                         success: @escaping (T) -> Void) {
        guard !closed, !stale else { return }
        playback.stop()
        cancelExtension()
        job?.cancel()
        loading = label
        failure = nil
        let owner = session
        job = Task { [weak self] in
            do {
                let result = try await operation(owner)
                guard let self, !Task.isCancelled, owner === session, !closed else { return }
                job = nil
                loading = nil
                success(result)
            } catch {
                guard let self, !Task.isCancelled, owner === session, !closed else { return }
                job = nil
                loading = nil
                handle(error)
            }
        }
    }

    private func show(_ request: RecordFilter, page: Int? = nil, anchor: Int? = nil,
                      returningTo: BrowserPage? = nil, photoID: Int? = nil, startAtBottom: Bool? = nil) {
        typing?.cancel()
        typing = nil
        playback.stop()
        guard request.keyword.unicodeScalars.count <= 256, request.terms.count <= 24 else {
            job?.cancel()
            job = nil
            pendingFilter = nil
            loading = nil
            failure = tr("请把搜索内容缩短到 256 个字、24 个词以内。")
            return
        }
        let originalInput = keyword
        pendingFilter = request
        let label = current == nil ? tr("正在打开聊天记录…") : (request.active ? tr("正在查找消息…") : tr("正在读取消息…"))
        load(label, operation: { engine in
            try await engine.page(filter: request, number: page, anchor: anchor)
        }) { [weak self] result in
            guard let self else { return }
            pendingFilter = nil
            previous = returningTo
            selectedPhoto = nil
            visibleTiles = []
            // Keep the original hit for pagination, but center it only for an
            // explicit lookup. A jump to "latest" must reach the last bubble.
            current = BrowserPage(filter: request, result: result, focus: page == nil ? anchor : nil,
                                  startAtBottom: startAtBottom)
            // Keep a trailing space while the user is entering a second term.
            if keyword == originalInput && originalInput.trimmingCharacters(in: .whitespacesAndNewlines) != request.keyword {
                keyword = request.keyword
            }
            if let photoID {
                picture = result.messages.first { $0.id == photoID && $0.kind.visual }
                selectedPhoto = picture?.id
            }
        }
    }

    func editKeyword(_ value: String) {
        // macOS may commit the existing value again when a field loses focus
        // to a popover. A repeat search would dismiss the popover and lose the page.
        guard value != keyword, !closed, !stale else { return }
        keyword = value
        typing?.cancel()
        guard !value.isEmpty else { search(); return }
        typing = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 360_000_000)
            guard !Task.isCancelled, let self, !closed, !stale, !inContext,
                  value == keyword, !memberPicker, !covered else { return }
            search()
        }
    }

    func search(kind: RecordKind? = nil, dates: (Date, Date)? = nil,
                clearDate: Bool = false, senders: Set<String>? = nil) {
        var request = filter
        request.keyword = keyword.trimmingCharacters(in: .whitespacesAndNewlines)
        if let kind { request.kind = kind }
        if let dates { request.start = dates.0; request.end = dates.1 }
        if clearDate { request.start = nil; request.end = nil }
        if let senders { request.senders = senders }
        show(request)
    }

    func reset() {
        keyword = ""
        show(RecordFilter())
    }

    func retry() {
        guard !stale, !closed else { return }
        session.close()
        session = BrowserSession(target: target)
        show(filter, page: current?.result.page, anchor: previous?.focus, returningTo: previous)
    }

    func pickMembers() {
        typing?.cancel()
        if members != nil {
            memberPicker = true
            return
        }
        load(tr("正在整理发言人…"), operation: { try await $0.members() }) { [weak self] result in
            self?.members = result
            self?.memberPicker = true
        }
    }

    private func cancelExtension() {
        extraPage?.cancel()
        extraPage = nil
        extending = nil
    }

    // The adjacent page is read without covering the page being viewed with
    // a spinner. Keep at most three consecutive sections in the scroll view.
    func extend(to number: Int) {
        guard let current, current.canExtend(to: number), extending == nil, loading == nil,
              !covered, failure == nil, !closed, !stale else { return }
        let owner = session
        let anchor = previous?.focus
        let id = current.id
        let request = current.filter
        extending = number
        extraPage = Task { [weak self] in
            do {
                let section = try await owner.page(filter: request, number: number, anchor: anchor)
                guard let self, !Task.isCancelled, owner === session, !closed else { return }
                extraPage = nil
                extending = nil
                if self.current?.id == id { self.current?.extend(section) }
            } catch {
                guard let self, !Task.isCancelled, owner === session, !closed else { return }
                handle(error)
            }
        }
    }

    func visiblePhotos(_ ids: [Int], in id: UUID) {
        if current?.id == id { visibleTiles = ids }
    }

    func visiblePage(_ number: Int, in id: UUID) {
        guard let page = current, page.id == id, number != page.result.page, !covered, loading == nil else { return }
        current?.use(number)
    }

    func goToPage(_ number: Int) {
        guard let page = current, loading == nil, !covered,
              (0..<page.result.pages).contains(number) else { return }
        // Keep the selected hit's partition, even after paging away from it.
        show(page.filter, page: number, anchor: previous?.focus, returningTo: previous,
             startAtBottom: number == 0 && !page.filter.active)
    }

    func turnPage(_ step: Int) {
        guard let current else { return }
        goToPage(current.result.page + current.step * step)
    }

    func openPhoto(_ item: ChatRecord) {
        guard !closed, loading == nil, !stale, item.kind.visual,
              let section = current?.section(containing: item.id) else { return }
        typing?.cancel()
        cancelExtension()
        current?.use(section.page)
        playback.stop()
        selectedPhoto = item.id
        picture = item
    }

    func openText(_ item: ChatRecord) {
        guard !closed, loading == nil, !stale, let section = current?.section(containing: item.id) else { return }
        typing?.cancel()
        cancelExtension()
        current?.use(section.page)
        playback.stop()
        fullMessage = item
    }

    func play(_ item: ChatRecord) {
        guard !closed, loading == nil, !stale, !target.databaseOnly,
              item.kind.audiovisual,
              !covered || video?.id == item.id,
              let section = current?.section(containing: item.id) else { return }
        typing?.cancel()
        if playback.active?.id == item.id && playback.state != .failed {
            if playback.state == .loading {
                if item.kind == .video { dismissPreview() } else { playback.stop() }
            } else { playback.toggle() }
            return
        }
        if item.kind == .video {
            cancelExtension()
            current?.use(section.page)
            video = item
        }
        playback.start(item, session: session) { [weak self] error in self?.handle(error) }
    }

    func dismissPreview() {
        // A pending cross-page read must not reopen the preview after Space.
        if covered && job != nil { stop() }
        if video != nil { playback.stop(); video = nil }
        picture = nil
        fullMessage = nil
    }

    /// Returns false only at the top level, where the host closes the sheet.
    @discardableResult
    func back() -> Bool {
        if covered { dismissPreview(); return true }
        if inContext { returnToResults(); return true }
        return false
    }

    func context(_ item: ChatRecord) {
        playback.stop()
        video = nil
        picture = nil
        fullMessage = nil
        guard let current, let section = current.section(containing: item.id) else { return }
        if !current.filter.active {
            self.current = BrowserPage(filter: current.filter, result: section, focus: item.id)
            return
        }
        let back = BrowserPage(filter: current.filter, result: section, focus: item.id)
        show(RecordFilter(), anchor: item.id, returningTo: back)
    }

    func refocus() {
        if let previous, let anchor = previous.focus {
            show(RecordFilter(), anchor: anchor, returningTo: previous)
        }
    }

    func returnToResults() {
        guard let previous else { return }
        playback.stop()
        cancelExtension()
        if job != nil { stop() }
        visibleTiles = []
        selectedPhoto = previous.filter.kind.visual ? previous.focus : nil
        current = previous
        keyword = previous.filter.keyword
        self.previous = nil
        failure = nil
    }

    private func nearbyPhoto(_ direction: Int) -> PhotoSequence.Target? {
        guard loading == nil, let sequence = picture?.sequence else { return nil }
        return direction < 0 ? sequence.previous : sequence.next
    }

    func canMovePhoto(_ direction: Int) -> Bool {
        nearbyPhoto(direction) != nil
    }

    func movePhoto(_ direction: Int) {
        guard let next = nearbyPhoto(direction), let current else { return }
        if let section = current.section(containing: next.id),
           let item = section.messages.first(where: { $0.id == next.id }) {
            openPhoto(item)
        } else {
            show(current.filter, page: next.page, anchor: previous?.focus,
                 returningTo: previous, photoID: next.id)
        }
    }
}
