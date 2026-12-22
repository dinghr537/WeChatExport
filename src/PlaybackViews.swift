import AppKit
import AVFoundation
import SwiftUI

/// Chat and search results share the same controls. The surrounding row never
/// interprets a play/pause click as a request to jump to another view.
struct PlayableMessage: View {
    let browser: ChatBrowser
    let message: ChatRecord
    let viewportHeight: CGFloat
    let result: Bool

    var body: some View {
        if browser.target.databaseOnly {
            Label(tr("仅有数据库，无法播放{0}", message.kind.label), systemImage: "info.circle")
                .font(.callout).foregroundStyle(.secondary)
        } else if message.kind == .audio {
            VoiceBubble(browser: browser, message: message, playback: browser.playback,
                        outgoing: message.me && !result)
        } else {
            GeometryReader { area in
                let frame = area.frame(in: .named("messageViewport"))
                if frame.maxY >= -150 && frame.minY <= viewportHeight + 150 {
                    VideoTile(browser: browser, message: message)
                }
            }
            .frame(width: 218, height: 138)
        }
    }
}

private struct VoiceBubble: View {
    let browser: ChatBrowser
    let message: ChatRecord
    @ObservedObject var playback: ChatPlayback
    let outgoing: Bool
    @Environment(\.colorScheme) private var scheme

    private var phase: ChatPlayback.State {
        playback.active?.id == message.id ? playback.state : .idle
    }
    private var seconds: String {
        let time = (phase != .idle && playback.clock.duration > 0) ? playback.clock.duration : (message.duration ?? 0)
        return time > 0 && time < 1e9 ? "\(max(1,Int(time.rounded())))″" : tr("语音")
    }
    private var instruction: String {
        switch phase {
        case .playing: return tr("暂停语音")
        case .paused: return tr("继续播放语音")
        case .loading: return tr("取消加载语音")
        case .ended: return tr("重播语音")
        case .failed: return tr("重试播放语音")
        case .idle: return tr("播放语音")
        }
    }
    private var fill: Color {
        if outgoing { return scheme == .light ? Color(red: 0.61,green: 0.91,blue: 0.49) : Color(red: 0.12,green: 0.36,blue: 0.26) }
        return Color(nsColor: .quaternaryLabelColor).opacity(0.55)
    }

    var body: some View {
        Button { browser.play(message) } label: {
            HStack(spacing: 9) {
                if outgoing { Text(seconds).font(.callout).monospacedDigit().foregroundStyle(.secondary) }
                HStack(spacing: 10) {
                    if phase == .loading {
                        ProgressView().controlSize(.small).frame(width: 16)
                    } else {
                        Image(systemName: phase == .playing ? "pause.fill" :
                                (phase == .failed || phase == .ended ? "arrow.clockwise" : "play.fill"))
                            .font(.system(size: 14, weight: .semibold)).frame(width: 16)
                    }
                    if phase == .failed {
                        Text(playback.problem ?? tr("无法播放，请重试")).font(.callout).lineLimit(2)
                    } else {
                        let width = 46.0 + min(132, (message.duration ?? 0) * 3)
                        if phase == .playing || phase == .paused {
                            VoiceProgress(clock: playback.clock).frame(width: width, height: 21)
                        } else {
                            VoiceWave(fraction: 0).frame(width: width, height: 21)
                        }
                    }
                }
                .padding(.horizontal,14).frame(minHeight: 42)
                .background(fill,in: RoundedRectangle(cornerRadius: 11))
                if !outgoing { Text(seconds).font(.callout).monospacedDigit().foregroundStyle(.secondary) }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel("\(instruction)，\(seconds)")
        .help(phase == .failed ? (playback.problem ?? "") + tr("，点击重试") : instruction)
    }
}

private struct VoiceProgress: View {
    @ObservedObject var clock: PlaybackClock
    var body: some View {
        VoiceWave(fraction: clock.duration > 0 ? clock.elapsed / clock.duration : 0)
    }
}

private struct VoiceWave: View {
    let fraction: Double
    var body: some View {
        Canvas { context, size in
            let pattern: [CGFloat] = [6,11,17,9,5,14,20,12,8,14,7,11,17,8,5,10,15,9,18,13,6]
            let n = max(1,Int(size.width/4))
            for i in 0..<n {
                let height = pattern[i % pattern.count]
                let x = CGFloat(i)*size.width/CGFloat(n)
                let rect = CGRect(x: x, y: (size.height-height)/2, width: 2.3, height: height)
                let completed = Double(i)/Double(n) < fraction
                context.fill(Path(roundedRect: rect,cornerRadius: 1.15),
                             with: .color(.primary.opacity(completed ? 1 : 0.5)))
            }
        }
        .accessibilityHidden(true)
    }
}

private struct VideoTile: View {
    let browser: ChatBrowser
    let message: ChatRecord
    @State private var cover: VideoPoster?

    var body: some View {
        Button { browser.play(message) } label: {
            ZStack {
                Color(white: 0.13)
                if let pixels = cover?.pixels {
                    Image(decorative: pixels, scale: 1).resizable().interpolation(.high)
                        .scaledToFill().frame(width: 218,height: 138).clipped()
                }
                if let cover {
                    if let reason = cover.reason {
                        VStack(spacing: 7) {
                            Image(systemName: "video.slash").font(.title3)
                            Text(reason).font(.callout).multilineTextAlignment(.center)
                        }.padding(10).frame(maxWidth: .infinity,maxHeight: .infinity)
                            .background(.black.opacity(0.53))
                    } else {
                        Image(systemName: "play.fill")
                            .font(.system(size: 19)).padding(.leading,3)
                            .frame(width: 45,height: 45).background(.black.opacity(0.53),in: Circle())
                            .overlay(Circle().strokeBorder(.white.opacity(0.9),lineWidth: 1.5))
                        Text(message.duration.map(PlaybackClock.time) ?? tr("视频"))
                            .font(.caption.bold()).monospacedDigit()
                            .padding(.horizontal,6).padding(.vertical,3)
                            .background(.black.opacity(0.65),in: RoundedRectangle(cornerRadius: 5))
                            .frame(maxWidth: .infinity,maxHeight: .infinity,alignment: .bottomTrailing)
                            .padding(8)
                    }
                } else {
                    ProgressView().controlSize(.small).colorScheme(.dark)
                }
            }
            .foregroundStyle(.white).frame(width: 218,height: 138)
            .clipShape(RoundedRectangle(cornerRadius: 10))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(cover == nil || cover?.reason != nil)
        .accessibilityLabel(cover?.reason ?? tr("播放视频"))
        .help(cover?.reason ?? tr("点击播放视频"))
        .task(id: message.id,priority: .utility) {
            do {
                let poster = try await browser.session.poster(message.id)
                if !Task.isCancelled { cover = poster }
            } catch {
                if !Task.isCancelled { browser.handle(error) }
            }
        }
    }
}

struct VoiceControls<Idle: View>: View {
    @ObservedObject var playback: ChatPlayback
    @ViewBuilder let idle: () -> Idle

    var body: some View {
        if let voice = playback.active, voice.kind == .audio,
           [.loading,.playing,.paused].contains(playback.state) {
            HStack(spacing: 12) {
                if playback.state == .loading {
                    ProgressView().controlSize(.small)
                    Text(tr("正在读取语音…"))
                } else {
                    PlayButton(playback: playback)
                    Text(verbatim: voice.displaySender).fontWeight(.medium).lineLimit(1)
                        .frame(maxWidth: 130,alignment: .leading)
                    PlaybackScrubber(playback: playback,clock: playback.clock)
                }
                Spacer(minLength: 0)
                Button(tr("停止播放")) { playback.stop() }.buttonStyle(.link)
            }
            .font(.callout).padding(.horizontal,18).frame(height: 36)
        } else {
            idle()
        }
    }
}

private struct PlayButton: View {
    @ObservedObject var playback: ChatPlayback
    var body: some View {
        let playing = playback.state == .playing
        let label = playing ? tr("暂停") : (playback.state == .ended ? tr("重播") : tr("继续播放"))
        Button(action: playback.toggle) {
            Image(systemName: playing ? "pause.fill" : (playback.state == .ended ? "arrow.clockwise" : "play.fill"))
                .frame(width: 25,height: 25)
        }
        .buttonStyle(.plain).accessibilityLabel(label).help(label)
    }
}

private struct PlaybackScrubber: View {
    let playback: ChatPlayback
    @ObservedObject var clock: PlaybackClock
    @State private var dragging: Double?

    private func time(at x: CGFloat, width: CGFloat) -> Double {
        clock.duration * min(1,max(0,(x - 8) / max(1,width - 16)))
    }

    var body: some View {
        HStack(spacing: 12) {
            Text(PlaybackClock.time(dragging ?? clock.elapsed))
            GeometryReader { area in
                let track = max(1, area.size.width - 16)
                let fraction = min(1,max(0,(dragging ?? clock.elapsed) / max(0.01,clock.duration)))
                ZStack(alignment: .leading) {
                    Capsule().fill(.secondary.opacity(0.24)).frame(width: track,height: 4).offset(x: 8)
                    Capsule().fill(green).frame(width: track*fraction,height: 4).offset(x: 8)
                    Circle().fill(.white).frame(width: 16,height: 16)
                        .overlay(Circle().strokeBorder(.black.opacity(0.14)))
                        .shadow(color: .black.opacity(0.15),radius: 1,y: 1)
                        .offset(x: track*fraction)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
                .contentShape(Rectangle())
                .gesture(DragGesture(minimumDistance: 0)
                    .onChanged { drag in dragging = time(at: drag.location.x, width: area.size.width) }
                    .onEnded { drag in
                        // Commit the pointer's final position. A playback time
                        // notification can arrive in the same frame as mouse-up.
                        playback.seek(to: time(at: drag.location.x,width: area.size.width))
                        dragging = nil
                    })
            }
            .frame(minWidth: 80).frame(height: 28)
            .accessibilityRepresentation {
                Slider(value: Binding(get: { min(clock.duration,clock.elapsed) },set: playback.seek),
                       in: 0...max(0.01,clock.duration)) { Text(tr("播放进度")) }
            }
            .disabled(clock.duration <= 0)
            Text(PlaybackClock.time(clock.duration))
        }
        .monospacedDigit()
    }
}

private final class MovieCanvas: NSView {
    override func makeBackingLayer() -> CALayer { AVPlayerLayer() }
}

private struct MoviePixels: NSViewRepresentable {
    let player: AVPlayer
    func makeNSView(context: Context) -> MovieCanvas {
        let canvas = MovieCanvas(frame: .zero)
        canvas.wantsLayer = true
        (canvas.layer as? AVPlayerLayer)?.videoGravity = .resizeAspect
        return canvas
    }
    func updateNSView(_ view: MovieCanvas, context: Context) {
        (view.layer as? AVPlayerLayer)?.player = player
    }
    static func dismantleNSView(_ view: MovieCanvas, coordinator: ()) {
        (view.layer as? AVPlayerLayer)?.player = nil
    }
}

struct ChatVideoViewer: View {
    let browser: ChatBrowser
    let message: ChatRecord
    @ObservedObject var playback: ChatPlayback

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                Button(action: browser.dismissPreview) {
                    Label(tr("收起视频"),systemImage: "xmark")
                }
                .keyboardShortcut(.cancelAction).help(tr("关闭视频（Esc）"))
                Text(verbatim: message.displaySender).fontWeight(.medium).lineLimit(1)
                Text(message.time).foregroundStyle(.secondary)
                Spacer()
                Button(tr("查看前后消息")) { browser.context(message) }
            }.padding(.horizontal,18).frame(height: 52)
            ZStack {
                Color.black
                if let reason = playback.problem {
                    VStack(spacing: 14) {
                        Image(systemName: "video.slash").font(.largeTitle)
                        Text(reason)
                        Button(tr("重新播放")) { browser.play(message) }
                    }.colorScheme(.dark).foregroundStyle(.white)
                } else if let player = playback.player, playback.state != .loading {
                    MoviePixels(player: player)
                    Color.clear.contentShape(Rectangle()).onTapGesture { playback.toggle() }
                    if playback.state == .paused || playback.state == .ended {
                        Image(systemName: playback.state == .ended ? "arrow.clockwise" : "play.fill")
                            .font(.title).frame(width: 62,height: 62)
                            .background(.black.opacity(0.55),in: Circle()).foregroundStyle(.white)
                            .allowsHitTesting(false)
                    }
                } else {
                    VStack(spacing: 12) {
                        ProgressView()
                        Text(tr("正在打开视频…"))
                    }.colorScheme(.dark).foregroundStyle(.white)
                }
            }
            HStack(spacing: 14) {
                if playback.player != nil && playback.state != .loading {
                    PlayButton(playback: playback)
                    PlaybackScrubber(playback: playback,clock: playback.clock)
                    Button { playback.toggleMute() } label: {
                        Image(systemName: playback.muted ? "speaker.slash.fill" : "speaker.wave.2.fill")
                            .frame(width: 25,height: 25)
                    }
                    .buttonStyle(.plain).accessibilityLabel(playback.muted ? tr("取消视频静音") : tr("视频静音"))
                    .help(playback.muted ? tr("打开视频声音") : tr("将视频静音"))
                    Divider().frame(height: 14)
                }
                Spacer(minLength: 0)
                Text(playback.state == .loading || playback.state == .failed
                     ? tr("Esc 收起") : tr("空格播放或暂停　← → 跳转 5 秒　Esc 收起"))
                    .font(.callout).foregroundStyle(.secondary).fixedSize()
            }
            .padding(.horizontal, 18).frame(height: 48)
        }
        .background(Color(nsColor: .windowBackgroundColor))
    }
}
