import AppKit
import AVFoundation
import UniformTypeIdentifiers

struct VideoPoster {
    let pixels: CGImage?
    let reason: String?
}

struct PlaybackSource: Decodable {
    let stream: Int
    let format: String
    let length: Int
    let nextOffset: Int?
}

// AVFoundation can ask for the end of a movie before it needs the first frame.
// Supply those ranges on demand, from the existing chat worker. No file URL,
// listening socket or input supplied by a message is given to the player.
@MainActor
private final class ChatMediaLoader: NSObject, AVAssetResourceLoaderDelegate {
    private let session: BrowserSession
    private let source: PlaybackSource
    private let url: URL
    private let type: String
    private var requests: [ObjectIdentifier: Task<Void, Never>] = [:]
    private var closed = false
    let asset: AVURLAsset
    var onSourceChange: ((ToolError) -> Void)?

    init(source: PlaybackSource, session: BrowserSession, video: Bool) throws {
        let allowed = video ? ["mp4", "mov", "3gp"] : ["wav", "mp3", "m4a", "aac", "flac", "caf"]
        guard allowed.contains(source.format), source.stream > 0, source.length > 0,
              let type = UTType(filenameExtension: source.format),
              let url = URL(string: "wx-local-media://stream/\(UUID().uuidString).\(source.format)") else {
            throw ToolError(error: tr("暂不支持这个媒体格式。"))
        }
        self.type = type.identifier
        self.session = session
        self.source = source
        self.url = url
        asset = AVURLAsset(url: url, options: [
            AVURLAssetReferenceRestrictionsKey: AVAssetReferenceRestrictions.forbidAll.rawValue,
            AVURLAssetShouldSupportAliasDataReferencesKey: false,
            AVURLAssetAllowsCellularAccessKey: false,
            AVURLAssetAllowsExpensiveNetworkAccessKey: false,
            AVURLAssetAllowsConstrainedNetworkAccessKey: false
        ])
        super.init()
        asset.resourceLoader.setDelegate(self, queue: .main)
    }

    nonisolated func resourceLoader(_ loader: AVAssetResourceLoader,
                                    shouldWaitForLoadingOfRequestedResource request: AVAssetResourceLoadingRequest) -> Bool {
        MainActor.assumeIsolated { begin(request) }
    }

    private func begin(_ request: AVAssetResourceLoadingRequest) -> Bool {
        guard !closed, request.request.url == url else { return false }
        if let info = request.contentInformationRequest {
            info.contentType = type
            info.contentLength = Int64(source.length)
            info.isByteRangeAccessSupported = true
        }
        guard let bytes = request.dataRequest else {
            request.finishLoading()
            return true
        }
        let id = ObjectIdentifier(request)
        requests[id] = Task { [weak self] in
            guard let self else { return }
            defer { requests[id] = nil }
            do {
                let base = Int(bytes.requestedOffset)
                var offset = max(base, Int(bytes.currentOffset))
                guard base >= 0, bytes.requestedLength >= 0, offset <= source.length else {
                    throw URLError(.badServerResponse)
                }
                let end = bytes.requestsAllDataToEndOfResource ? source.length :
                    base + min(bytes.requestedLength, source.length - base)
                while offset < end {
                    let length = min(end - offset, 512 * 1024)
                    let part = try await session.mediaBytes(source.stream, offset: offset, length: length)
                    guard !closed, !Task.isCancelled, !request.isCancelled else { return }
                    bytes.respond(with: part)
                    offset += length
                }
                if !closed && !request.isCancelled { request.finishLoading() }
            } catch {
                guard !closed, !request.isCancelled, !Task.isCancelled else { return }
                request.finishLoading(with: URLError(.cannotDecodeContentData))
                if let problem = error as? ToolError, problem.sourceChanged == true { onSourceChange?(problem) }
            }
        }
        return true
    }

    nonisolated func resourceLoader(_ loader: AVAssetResourceLoader, didCancel request: AVAssetResourceLoadingRequest) {
        MainActor.assumeIsolated { requests.removeValue(forKey: ObjectIdentifier(request))?.cancel() }
    }

    func close() {
        guard !closed else { return }
        closed = true
        onSourceChange = nil
        asset.resourceLoader.setDelegate(nil, queue: nil)
        for task in requests.values { task.cancel() }
        requests.removeAll()
        asset.cancelLoading()
        Task { [session, source] in await session.releaseMedia(source.stream) }
    }
}

// The clock is observed only by the active controls, not by every message row.
@MainActor
final class PlaybackClock: ObservableObject {
    @Published var elapsed = 0.0
    @Published var duration = 0.0

    static func time(_ seconds: Double) -> String {
        guard seconds.isFinite, seconds >= 0, seconds < 1e9 else { return "0:00" }
        let n = Int(seconds)
        if n >= 3600 { return String(format: "%d:%02d:%02d",n/3600,n/60%60,n%60) }
        return String(format: "%d:%02d",n/60,n%60)
    }
}

@MainActor
final class ChatPlayback: ObservableObject {
    enum State: Equatable { case idle, loading, playing, paused, ended, failed }
    @Published private(set) var state: State = .idle
    @Published private(set) var active: ChatRecord?
    @Published private(set) var problem: String?
    @Published private(set) var muted = false
    private(set) var player: AVPlayer?
    let clock = PlaybackClock()

    private var pending: Task<Void,Never>?
    private var resource: ChatMediaLoader?
    private var status: NSKeyValueObservation?
    private var completion: NSObjectProtocol?
    private var failure: NSObjectProtocol?
    private var timeObserver: Any?
    private var generation = UUID()
    private var stale: ((ToolError) -> Void)?

    func start(_ message: ChatRecord, session: BrowserSession, offset: Int = 0,
               onSourceChange: @escaping (ToolError) -> Void) {
        stop()
        guard message.kind == .audio || message.kind == .video else { return }
        let ticket = generation
        let video = message.kind == .video
        active = message
        state = .loading
        clock.duration = message.duration ?? 0
        stale = onSourceChange
        pending = Task { [weak self] in
            var next: Int?
            do {
                let source = try await session.openMedia(message.id, offset: offset)
                guard let self, generation == ticket, !Task.isCancelled else {
                    Task { await session.releaseMedia(source.stream) }
                    return
                }
                next = source.nextOffset
                let loader: ChatMediaLoader
                do { loader = try ChatMediaLoader(source: source, session: session, video: video) }
                catch {
                    Task { await session.releaseMedia(source.stream) }
                    throw error
                }
                resource = loader
                loader.onSourceChange = { [weak self] error in
                    guard let self, generation == ticket else { return }
                    stale?(error)
                }
                let tracks = try await loader.asset.loadTracks(withMediaType: video ? .video : .audio)
                guard !tracks.isEmpty, try await loader.asset.load(.isPlayable) else {
                    throw ToolError(error: video ? tr("视频文件无法播放。") : tr("语音文件无法播放。"))
                }
                let duration = try await loader.asset.load(.duration).seconds
                guard generation == ticket, !Task.isCancelled else { return }
                if duration.isFinite && duration > 0 { clock.duration = duration }
                let item = AVPlayerItem(asset: loader.asset)
                let player = AVPlayer(playerItem: item)
                player.allowsExternalPlayback = false
                player.preventsDisplaySleepDuringVideoPlayback = video
                #if WORKFLOW_TESTS
                // Automated tests must never play the test tones over the user's speakers.
                player.isMuted = true
                #endif
                self.player = player
                observe(player, item: item, ticket: ticket, next: next, session: session)
                pending = nil
            } catch {
                guard let self, generation == ticket, !Task.isCancelled else { return }
                fail(error, session: session, next: next)
            }
        }
    }

    private func observe(_ player: AVPlayer, item: AVPlayerItem, ticket: UUID,
                         next: Int?, session: BrowserSession) {
        let notices = NotificationCenter.default
        completion = notices.addObserver(forName: .AVPlayerItemDidPlayToEndTime, object: item, queue: .main) {
            [weak self] _ in
            Task { @MainActor in
                guard let self, self.generation == ticket else { return }
                self.clock.elapsed = self.clock.duration
                self.state = .ended
            }
        }
        failure = notices.addObserver(forName: .AVPlayerItemFailedToPlayToEndTime, object: item, queue: .main) {
            [weak self] _ in
            Task { @MainActor in
                guard let self, self.generation == ticket else { return }
                self.fail(nil, session: session, next: next)
            }
        }
        timeObserver = player.addPeriodicTimeObserver(forInterval: CMTime(seconds: 0.15,preferredTimescale: 600),
                                                       queue: .main) { [weak self] time in
            Task { @MainActor in
                guard let self, self.generation == ticket, time.seconds.isFinite else { return }
                if self.state == .playing { self.clock.elapsed = max(0,time.seconds) }
            }
        }
        status = item.observe(\.status, options: [.initial,.new]) { [weak self] item,_ in
            Task { @MainActor in
                guard let self, self.generation == ticket else { return }
                switch item.status {
                case .readyToPlay:
                    guard self.state == .loading else { return }
                    self.state = .playing
                    self.player?.play()
                case .failed: self.fail(nil, session: session, next: next)
                default: break
                }
            }
        }
    }

    private func fail(_ error: Error?, session: BrowserSession, next: Int?) {
        guard let active, let stale else { return }
        if let issue = error as? ToolError, issue.sourceChanged == true {
            stop()
            stale(issue)
            return
        }
        if let next {
            start(active,session: session,offset: next,onSourceChange: stale)
            return
        }
        teardown()
        problem = (error as? ToolError)?.userMessage ?? (active.kind == .video
            ? tr("暂时无法播放，视频可能不完整或格式不受支持。") : tr("暂时无法播放，语音可能不完整或格式不受支持。"))
        state = .failed
    }

    func toggle() {
        guard let player else { return }
        switch state {
        case .playing:
            player.pause()
            state = .paused
        case .ended, .paused:
            if state == .ended { seek(to: 0) }
            state = .playing
            player.play()
        default: break
        }
    }

    func seek(to seconds: Double) {
        guard seconds.isFinite, let player, clock.duration > 0 else { return }
        let to = max(0,min(clock.duration,seconds))
        if state == .ended { state = .paused }
        clock.elapsed = to
        player.seek(to: CMTime(seconds: to,preferredTimescale: 600),
                    toleranceBefore: .zero,toleranceAfter: .zero)
    }

    func toggleMute() {
        guard let player else { return }
        muted.toggle()
        #if !WORKFLOW_TESTS
        player.isMuted = muted
        #endif
    }

    func stop() {
        guard state != .idle || active != nil else { return }
        teardown()
        active = nil
        problem = nil
        state = .idle
        muted = false
        clock.duration = 0
        clock.elapsed = 0
    }

    private func teardown() {
        generation = UUID()
        pending?.cancel()
        pending = nil
        status = nil
        if let completion { NotificationCenter.default.removeObserver(completion) }
        if let failure { NotificationCenter.default.removeObserver(failure) }
        if let timeObserver { player?.removeTimeObserver(timeObserver) }
        completion = nil
        failure = nil
        timeObserver = nil
        player?.pause()
        player?.replaceCurrentItem(with: nil)
        player = nil
        resource?.close()
        resource = nil
        stale = nil
    }
}
