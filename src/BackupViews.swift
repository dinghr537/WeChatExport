import AppKit
import SwiftUI

@preconcurrency import WebKit

// This view loads only the bundled fictional conversations and writes no history.
private struct ExamplePage: NSViewRepresentable {
    let page: URL
    final class LocalOnly: NSObject, WKNavigationDelegate {
        let page: URL
        init(_ page: URL) { self.page = page }
        func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            guard let link = navigationAction.request.url, link.isFileURL else {
                decisionHandler(.cancel)
                return
            }
            if link.standardizedFileURL.path == page.standardizedFileURL.path {
                decisionHandler(.allow)
                return
            }
            decisionHandler(.cancel)
            let root = page.deletingLastPathComponent().resolvingSymlinksInPath().pathComponents
            let file = link.resolvingSymlinksInPath().pathComponents
            guard navigationAction.navigationType == .linkActivated,
                  file.starts(with: root), file.count == root.count + 4,
                  file[root.count + 1] == "聊天文件",
                  let win = webView.window else { return }
            let dialog = NSSavePanel()
            dialog.nameFieldStringValue = link.lastPathComponent
            dialog.title = tr("保存示例文件")
            dialog.beginSheetModal(for: win) { reply in
                guard reply == .OK, let dst = dialog.url else { return }
                do { try Data(contentsOf: link).write(to: dst, options: [.atomic]) }
                catch { NSAlert(error: error).beginSheetModal(for: win) }
            }
        }
    }
    func makeCoordinator() -> LocalOnly { LocalOnly(page) }
    func makeNSView(context: Context) -> WKWebView {
        let options = WKWebViewConfiguration()
        options.websiteDataStore = .nonPersistent()
        // This enum has only built-in language tags. The fictional preview
        // starts in the app language. Standalone pages use the browser.
        let language = InterfaceSettings.shared.current.rawValue
        options.userContentController.addUserScript(WKUserScript(
            source: "window.WXPreviewLanguage='\(language)'",
            injectionTime: .atDocumentStart, forMainFrameOnly: true))
        let web = WKWebView(frame: .zero, configuration: options)
        web.navigationDelegate = context.coordinator
        web.loadFileURL(page, allowingReadAccessTo: page.deletingLastPathComponent())
        return web
    }
    func updateNSView(_ web: WKWebView, context: Context) {}
}
struct ExampleView: View {
    @Environment(\.dismiss) private var dismiss
    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Label(tr("网页版示例"), systemImage: "macwindow").font(.headline)
                Text(tr("以下都是示例聊天。试着搜索「蓝莓灯塔」。")).foregroundStyle(.secondary)
                Spacer()
                Button(tr("关闭示例")) { dismiss() }.keyboardShortcut(.cancelAction)
            }
            .padding(.horizontal, 16).padding(.vertical, 10)
            Divider()
            if let url = Bundle.main.url(forResource: ExportResult.batchEntry, withExtension: nil, subdirectory: "Example") {
                ExamplePage(page: url)
            } else { Text(tr("找不到示例文件")).padding() }
        }
        .frame(width: min(960,(NSScreen.main?.visibleFrame.width ?? 1100) - 80),
               height: min(700,(NSScreen.main?.visibleFrame.height ?? 800) - 130))
    }
}
enum BackupChoiceAction {
    case use(BackupChoice), browse, refresh, findLocal
}

struct BackupPicker: View {
    let search: BackupSearch
    let switching: Bool
    let choose: (BackupChoiceAction) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var selected: BackupChoice?
    @State private var copied = false
    @State private var showingPath = false
    @State private var guide = false

    init(search: BackupSearch, switching: Bool, choose: @escaping (BackupChoiceAction) -> Void) {
        self.search = search
        self.switching = switching
        self.choose = choose
        _selected = State(initialValue: search.list.initialSelection)
    }

    private func finish(_ action: BackupChoiceAction) {
        choose(action)
        dismiss()
    }

    var body: some View {
        if guide {
            BackupGuide(back: { guide = false }, retry: { finish(.findLocal) })
        } else {
            choices
        }
    }

    private var choices: some View {
        VStack(alignment: .leading, spacing: 16) {
            if search.list.items.isEmpty {
                emptyState
            } else {
                VStack(alignment: .leading, spacing: 6) {
                    HStack(alignment: .firstTextBaseline) {
                        Text(tr("选择要读取的备份")).font(.title2.bold())
                        Spacer()
                        if search.list.items.count > 3 {
                            Text(tr("共 {0} 份，向下滚动查看更多", search.list.items.count))
                                .font(.callout).foregroundStyle(.secondary)
                        }
                    }
                    Text(selectionHint)
                        .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                    if !search.numbers.isEmpty {
                        Text(tr("同名同时间的备份已按列表顺序编号。点右侧文件夹图标，可在访达中核对位置。"))
                            .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                    }
                }
                ScrollView {
                    LazyVStack(spacing: 6) {
                        ForEach(search.list.items) { item in row(item) }
                    }
                }
                .frame(height: min(CGFloat(search.list.items.count) * 70 - 6, search.numbers.isEmpty ? 236 : 212))
                if search.list.items.contains(where: \.encrypted) {
                    Label(tr("加密备份无法读取。无需提供密码，请保留原有的加密备份。"), systemImage: "lock.fill")
                        .foregroundStyle(.secondary).font(.callout)
                }
                if search.list.items.contains(where: \.unfinished) {
                    Label(tr("有备份尚未完成。请等访达备份结束后重新查找。"), systemImage: "clock")
                        .foregroundStyle(.secondary).font(.callout)
                }
                if search.list.issue == .partial {
                    Label(tr("部分文件夹无法读取。这里仅列出能识别的备份。"), systemImage: "info.circle")
                        .foregroundStyle(.secondary).font(.callout)
                }
            }
            HStack(spacing: 12) {
                Button(tr("怎么准备备份？")) { guide = true }.buttonStyle(.link)
                if search.list.items.contains(where: \.available) {
                    Button(tr("手动选择备份文件夹…")) { finish(.browse) }.buttonStyle(.link)
                }
                Spacer()
                Button(tr("取消")) { dismiss() }.keyboardShortcut(.cancelAction)
                if !search.list.items.contains(where: \.available) {
                    Button(tr("重新查找备份")) { finish(.refresh) }
                    Button(tr("选择其他备份位置…")) { finish(.browse) }
                        .buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
                } else {
                    Button(tr("查看聊天列表")) {
                        if let selected { finish(.use(selected)) }
                    }
                    .buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
                    .disabled(selected == nil)
                }
            }
        }
        .padding(24).frame(width: 610).tint(green)
    }

    private var selectionHint: String {
        if !search.list.items.contains(where: \.available) { return tr("这里暂时没有能读取的备份。可以选择其他位置。") }
        if switching { return tr("更换备份会重置勾选和保存位置。已导出的文件不会改变。") }
        if search.list.initialSelection?.raw == true { return tr("下一步读取你选定的文件夹里的微信聊天列表。") }
        if search.list.initialSelection != nil { return tr("已选中一份备份，请核对设备和日期。下一步只查看聊天列表。") }
        return tr("请点选一份备份，再点「查看聊天列表」。最近的备份排在前面。")
    }

    private func row(_ item: BackupChoice) -> some View {
        let isSelected = selected?.id == item.id
        return HStack(spacing: 10) {
            Button {
                selected = item
            } label: {
                HStack(spacing: 12) {
                    Image(systemName: item.raw ? "folder" : "iphone")
                        .font(.title2).frame(width: 24)
                        .foregroundStyle(isSelected ? green : Color.secondary)
                    VStack(alignment: .leading, spacing: 4) {
                        HStack(spacing: 6) {
                            Text(item.displayName).fontWeight(.medium).lineLimit(1).truncationMode(.middle)
                            if let number = search.numbers[item.folder] {
                                Text(tr("第 {0} 份", number)).font(.callout).foregroundStyle(.secondary).fixedSize()
                            }
                        }
                        Text(item.detail).font(.callout).foregroundStyle(.secondary).lineLimit(1)
                    }
                    Spacer(minLength: 0)
                    if item.encrypted {
                        Label(tr("已加密"), systemImage: "lock.fill").font(.callout)
                    } else if item.unfinished {
                        Label(tr("未完成"), systemImage: "clock").font(.callout)
                    } else {
                        if item.unknownStatus { Text(tr("加密状态未知")).foregroundStyle(.secondary).font(.caption) }
                        Image(systemName: isSelected ? "checkmark.circle.fill" : "circle")
                            .font(.title3).foregroundStyle(isSelected ? green : Color.secondary)
                    }
                }
                .frame(height: 64).contentShape(Rectangle())
            }
            .buttonStyle(.plain).disabled(!item.available)
            .accessibilityAddTraits(isSelected ? .isSelected : [])
            Button {
                NSWorkspace.shared.activateFileViewerSelecting([item.location(in: search.root)])
            } label: {
                Label(tr("在访达中显示"), systemImage: "folder").font(.callout).fixedSize()
            }
            .buttonStyle(.link).help(tr("在访达中选中这份备份，不会打开聊天或导出文件"))
            .accessibilityLabel(tr("在访达中显示这份备份"))
        }
        .padding(.horizontal, 12)
        .background(isSelected ? green.opacity(0.1) : Color(nsColor: .controlBackgroundColor),
                    in: RoundedRectangle(cornerRadius: 9))
        .overlay(RoundedRectangle(cornerRadius: 9).strokeBorder(isSelected ? green : .clear))
    }

    private var emptyState: some View {
        VStack(alignment: .leading, spacing: 12) {
            if search.list.needsAccess {
                Text(tr("仍没有读取这个文件夹的权限")).font(.title2.bold())
                Text(tr("应用无法列出这里的备份。可以选择另一份你有权读取的本机备份，或已单独保存的微信数据库。"))
            } else if search.list.issue == .archive {
                Text(tr("这是已导出的聊天文件夹")).font(.title2.bold())
                Text(tr("想看聊天，请打开「01 打开全部聊天记录」或「01 打开聊天记录」。只导出了文字时，请打开 TXT 文件。要重新导出，请选择访达的 iPhone 备份。"))
            } else if search.list.issue == .partialArchive {
                Text(tr("这是一份未完成的导出")).font(.title2.bold())
                Text(tr("请保留原备份。要重新导出，请选择当初使用的 iPhone 备份或微信数据库。"))
            } else if search.list.issue == .link {
                Text(tr("这个文件夹是链接")).font(.title2.bold())
                Text(tr("请直接选择存放备份的原始文件夹。"))
            } else if search.list.issue == .unreadable {
                Text(tr("无法读取这个位置")).font(.title2.bold())
                Text(tr("请在访达中确认磁盘和文件夹可以打开，或选择其他位置。"))
            } else {
                Text(tr("这里没有找到 iPhone 备份")).font(.title2.bold())
                Text(tr("还没在这台 Mac 上备份过？点下方「怎么准备备份？」查看步骤。只存在 iCloud 或手机上的记录无法直接读取。"))
                Text(tr("如果你把备份存在移动硬盘或其他文件夹，点「选择其他备份位置…」。"))
                    .foregroundStyle(.secondary)
            }
            Button { showingPath.toggle() } label: {
                HStack(spacing: 7) {
                    Image(systemName: showingPath ? "chevron.down" : "chevron.right").imageScale(.small)
                    Text(showingPath ? tr("收起备份路径") : tr("查看并复制默认备份路径"))
                    Spacer(minLength: 0)
                }
                .frame(minHeight: 26).contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityValue(showingPath ? tr("已展开") : tr("已收起"))
            if showingPath {
                VStack(alignment: .leading, spacing: 8) {
                    Text(tr("在文件选择窗口按 ⇧⌘G，粘贴下方路径并按回车。"))
                    HStack {
                        Text(backupPath).font(.system(size: 11, design: .monospaced)).textSelection(.enabled)
                        Spacer()
                        Button(copied ? tr("已复制") : tr("复制路径")) {
                            NSPasteboard.general.clearContents()
                            copied = NSPasteboard.general.setString(backupPath, forType: .string)
                        }.controlSize(.small)
                    }
                }
                .padding(.top, 6)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
    }
}

struct BackupGuide: View {
    let back: () -> Void
    let retry: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Label(tr("怎么准备 iPhone 备份？"), systemImage: "iphone")
                .font(.title2.bold())
            Text(tr("备份是保存在电脑上的一份手机数据副本。这里需要访达（Finder）制作的未加密备份。仅存在 iCloud、手机或电脑微信里的聊天无法直接读取。"))
                .fixedSize(horizontal: false, vertical: true)
            VStack(alignment: .leading, spacing: 15) {
                step("1", tr("先看看有没有现成的备份"),
                     tr("点「查找本机 iPhone 备份」，按设备和日期选择。要找最近的聊天，请选在那次聊天之后做的备份。"))
                step("2", tr("没有本机备份时，在访达里准备"),
                     tr("用连接线将 iPhone 接到你信任的 Mac。在访达左侧选 iPhone，点「通用」。如要保留旧备份，先在「管理备份」中右键点它，选「归档」。"))
                step("3", tr("等访达显示新的备份时间"),
                     tr("在「备份」中，确认备份位置是这台 Mac。如果使用未加密备份，点「立即备份」。等访达显示新的备份时间，再回到这里查找。"))
            }
            .padding(16).frame(maxWidth: .infinity, alignment: .leading)
            .background(.background, in: RoundedRectangle(cornerRadius: 10))
            Label(tr("如果已开启「加密本地备份」，请保留现有保护。此版本不能读取加密备份，也不会索要密码。"), systemImage: "lock.fill")
                .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            HStack {
                Spacer()
                Button(tr("关闭说明"), action: back).keyboardShortcut(.cancelAction)
                Button(tr("查找本机 iPhone 备份…"), action: retry)
                    .buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
            }
        }
        .padding(24).frame(width: 560).tint(green)
    }

    private func step(_ number: String, _ title: String, _ instruction: String) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Text(number).font(.callout.weight(.semibold)).foregroundStyle(green)
                .frame(width: 22, height: 22).background(green.opacity(0.12), in: Circle())
            VStack(alignment: .leading, spacing: 4) {
                Text(title).fontWeight(.semibold)
                Text(instruction).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}
