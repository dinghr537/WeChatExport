import AppKit
import SwiftUI

/// Reads one selected conversation; no web views, remote assets or export destination.
struct ChatBrowseView: View {
    @ObservedObject var owner: Model
    @StateObject private var browser: ChatBrowser
    @Environment(\.dismiss) private var dismiss
    @State private var choosingDate = false
    @State private var explainingDictionary = false
    @State private var searchTarget = SearchTarget()
    @State private var editingSearch = false
    private enum Focus { case reading, preview }
    @FocusState private var focus: Focus?

    init(target: ChatTarget, owner: Model) {
        self.owner = owner
        _browser = StateObject(wrappedValue: ChatBrowser(target: target))
    }

    private var chat: Chat { browser.target.chat }
    private func goBack() {
        if !browser.covered && editingSearch && !browser.keyword.isEmpty {
            browser.editKeyword("")
            return
        }
        if !browser.back() {
            browser.close()
            dismiss()
        }
    }

    var body: some View {
        let screen = NSScreen.main?.visibleFrame.size ?? CGSize(width: 1200, height: 850)
        ZStack {
            VStack(spacing: 0) {
                titleBar
                Divider()
                if browser.inContext {
                    contextBar
                } else {
                    searchBar
                    categories
                }
                Divider()
                if let current = browser.current, !current.result.sourceWarning.isEmpty {
                    Label(statusText(current.result.sourceWarning), systemImage: "exclamationmark.triangle")
                        .font(.callout).frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, 20).padding(.vertical, 6).background(Color.orange.opacity(0.13))
                }
                if let page = browser.current, browser.loading == nil,
                   page.result.unreadable > 0 || page.result.needsDictionary == true {
                    HStack(spacing: 12) {
                        Label(page.result.unreadable > 0
                              ? tr("{0} 条消息的正文读不出，无法参与关键词搜索。", page.result.unreadable)
                              : tr("部分消息需要微信 5 号字典才能读出。"), systemImage: "info.circle")
                        if page.result.needsDictionary == true {
                            Button(tr("如何导入微信消息字典？")) { explainingDictionary = true }
                                .buttonStyle(.link)
                                .popover(isPresented: $explainingDictionary) {
                                    VStack(alignment: .leading, spacing: 10) {
                                        Text(tr("微信消息字典有什么用？")).font(.headline)
                                        Text(tr("有些消息经过微信特殊压缩，需要这个文件才能还原。没有字典，其他消息仍然可以查看和导出。"))
                                        Text(tr("先回到聊天列表，在 Mac 菜单栏打开「帮助」里的「微信消息字典」，选择「手动导入本机字典」，即可选择你已有的 5 号字典或 iPhone 微信安装包（.ipa）。导入后重新打开聊天即可。"))
                                        Text(tr("只在本机保存字典，不会安装微信。")).foregroundStyle(.secondary)
                                    }
                                    .padding(16).frame(width: 328).fixedSize(horizontal: false, vertical: true)
                                }
                        }
                        Spacer(minLength: 0)
                    }
                    .font(.callout).padding(.horizontal, 20).padding(.vertical, 6)
                }
                if browser.target.databaseOnly && (browser.showingPhotos || browser.filter.kind.audiovisual) {
                    Label(tr("当前只读取数据库。要查看图片或播放语音和视频，请改选包含媒体的完整备份。"), systemImage: "info.circle")
                        .font(.callout).frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, 20).padding(.vertical, 6)
                }
                browserBody
                    .focusable().focusEffectDisabled().focused($focus, equals: .reading)
                if let page = browser.current, browser.loading == nil, browser.failure == nil {
                    Divider()
                    VoiceControls(playback: browser.playback) { footer(page) }
                }
            }
            .disabled(browser.covered)
            .accessibilityHidden(browser.covered)
            if browser.covered {
                ZStack {
                    if let video = browser.video {
                        ChatVideoViewer(browser: browser, message: video, playback: browser.playback)
                    } else if let photo = browser.picture {
                        PhotoViewer(browser: browser, message: photo).id(photo.id)
                    } else if let message = browser.fullMessage {
                        MessageReader(browser: browser, message: message).id(message.id)
                    }
                }
                .focusable().focusEffectDisabled().focused($focus, equals: .preview)
            }
        }
        .frame(minWidth: min(940,screen.width - 80), idealWidth: min(960,screen.width - 80), maxWidth: .infinity,
               minHeight: min(660,screen.height - 112), idealHeight: min(730,screen.height - 112), maxHeight: .infinity)
        // Keep a single key handler as the preview replaces the content.
        // A search field or popover owns its own spaces and cursor keys.
        .defaultFocus($focus, .reading)
        .onKeyPress(keys: [.leftArrow, .rightArrow, .space], phases: .down) { key in
            guard key.modifiers.intersection([.command,.option,.control,.shift]).isEmpty else { return .ignored }
            if browser.video != nil {
                let player = browser.playback
                if key.key == .space { player.toggle() }
                else { player.seek(to: player.clock.elapsed + (key.key == .rightArrow ? 5 : -5)) }
                return .handled
            }
            if browser.covered {
                guard key.key == .space else { return .ignored }
                browser.dismissPreview()
                return .handled
            }
            guard !editingSearch, !browser.memberPicker, !choosingDate, !explainingDictionary, browser.loading == nil else { return .ignored }
            if key.key == .space {
                guard let photo = browser.currentPhoto else { return .ignored }
                browser.openPhoto(photo)
            } else {
                browser.turnPage(key.key == .leftArrow ? -1 : 1)
            }
            return .handled
        }
        .onChange(of: browser.covered) { _, _ in
            DispatchQueue.main.async { focus = browser.covered ? .preview : .reading }
        }
        .onChange(of: browser.inContext) { _, _ in focus = .reading }
        .background(Color(nsColor: .windowBackgroundColor))
        .tint(green)
        .onAppear { browser.start() }
        .onDisappear { browser.close() }
        .onChange(of: browser.stale) { _, stale in
            if stale { owner.browserSourceChanged(browser.target) }
        }
    }

    private var titleBar: some View {
        HStack(spacing: 14) {
            Button(action: goBack) {
                Label(browser.backLabel, systemImage: "chevron.left")
            }
            .fixedSize()
            .keyboardShortcut(.cancelAction)
            .help("\(browser.backLabel)（Esc）")
            VStack(alignment: .leading, spacing: 4) {
                Text(chat.name).font(.title3.bold()).lineLimit(1).help(chat.name)
                Text(tr("{0}  ·  {1}  ·  共 {2} 条消息", chat.account, chat.kind.rowLabel, chat.count))
                    .foregroundStyle(.secondary).font(.callout).lineLimit(1)
            }
            Spacer(minLength: 0)
            if let page = browser.current, page.result.pages > 1, browser.failure == nil {
                pagination(page)
                    .disabled(browser.loading != nil)
                Spacer(minLength: 0)
            }
            Toggle(tr("勾选此聊天用于导出"), isOn: Binding(
                get: { owner.selected.contains(chat.id) },
                set: { _ in owner.toggle(chat.id) }
            )).toggleStyle(.checkbox).fixedSize().disabled(browser.stale)
                .help(tr("只改变列表里的勾选。浏览不会导出文件。"))
        }
        .padding(.horizontal, 20).padding(.vertical, 13)
    }

    private var contextBar: some View {
        HStack(spacing: 14) {
            Label(tr("原聊天"), systemImage: "text.bubble").fontWeight(.medium)
            Text(tr("刚才选中的消息有绿色边框。")).foregroundStyle(.secondary).font(.callout)
            Spacer()
            Button(tr("回到高亮消息"), action: browser.refocus).buttonStyle(.link)
            Divider().frame(height: 14)
            Button(tr("查看最新消息")) { browser.goToPage(0) }.buttonStyle(.link)
        }
        .padding(.horizontal, 20).padding(.vertical, 12)
        .disabled(browser.loading != nil)
    }

    private var searchBar: some View {
        HStack(spacing: 10) {
            HStack(spacing: 7) {
                Button { searchTarget.activate() } label: {
                    Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
                }
                .buttonStyle(.plain).keyboardShortcut("f", modifiers: .command)
                .accessibilityLabel(tr("搜索此聊天")).help(tr("搜索此聊天（⌘F）"))
                MessageSearchField(target: searchTarget,
                                   text: Binding(get: { browser.keyword }, set: browser.editKeyword),
                                   editing: $editingSearch,
                                   submit: { focus = .reading; browser.search() }, escape: goBack)
                    .frame(height: 17)
                if !browser.keyword.isEmpty {
                    Button { browser.editKeyword(""); searchTarget.activate() } label: {
                        Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary)
                    }
                    .buttonStyle(.plain).accessibilityLabel(tr("清除关键词")).help(tr("只清除关键词，保留其他筛选条件"))
                }
            }
            .padding(.horizontal, 10).padding(.vertical, 8)
            .background {
                RoundedRectangle(cornerRadius: 8).fill(.background)
                    .contentShape(Rectangle())
                    .onTapGesture { searchTarget.activate() }
            }
            .overlay(RoundedRectangle(cornerRadius: 8)
                .strokeBorder(editingSearch ? green : .secondary.opacity(0.24), lineWidth: editingSearch ? 1.5 : 0.7)
                .allowsHitTesting(false))
            Button(tr("搜索")) { focus = .reading; browser.search() }
            Button {
                choosingDate = true
            } label: {
                Label(dateLabel, systemImage: "calendar").lineLimit(1)
                    .foregroundStyle(browser.filter.start == nil ? Color.primary : greenText)
            }
            .fixedSize()
            .popover(isPresented: $choosingDate) { DateSelector(browser: browser) }
            Button(action: browser.pickMembers) {
                Label(peopleLabel, systemImage: "person.2")
                    .foregroundStyle(browser.filter.senders.isEmpty ? Color.primary : greenText)
                    .lineLimit(1).truncationMode(.middle)
            }
            .disabled(browser.loading != nil)
            .popover(isPresented: $browser.memberPicker) { MemberSelector(browser: browser) }
            Button(tr("清空搜索条件"), action: browser.reset)
                .buttonStyle(.link).fixedSize()
                .disabled(!browser.filter.active && browser.keyword.isEmpty)
                .help(tr("清除关键词、日期、发言人和消息类型"))
        }
        .padding(.horizontal, 18).padding(.top, 12)
        .disabled(!browser.canType)
    }

    private var dateLabel: String {
        guard let start = browser.filter.start, let end = browser.filter.end else { return tr("日期") }
        return Calendar.current.isDate(start, inSameDayAs: end) ? dayLabel(start) : tr("{0} 至 {1}", dayLabel(start), dayLabel(end))
    }

    private var peopleLabel: String {
        let selected = browser.filter.senders
        if selected.count == 1,
           let one = browser.members?.first(where: { selected.contains($0.id) }) {
            let duplicate = browser.members?.contains { $0.id != one.id && $0.displayName == one.displayName } == true
            let suffix = duplicate && !one.handle.isEmpty ? " · " + one.handle.suffix(5) : ""
            return String(one.displayName.prefix(10)) + (one.displayName.count > 10 ? "…" : "") + suffix
        }
        if selected.count > 1 { return tr("{0} 位发言人", selected.count) }
        return chat.kind == .group ? tr("群成员") : tr("发言人")
    }

    private var categories: some View {
        let primary: [RecordKind] = [.all,.image,.video,.file,.link,.audio,.sticker,.text]
        let extra = RecordKind.allCases.filter { !primary.contains($0) }
        let more = extra.contains(browser.filter.kind)
        return HStack(spacing: 5) {
            ForEach(primary, id: \.self) { kind in
                let active = browser.filter.kind == kind
                Button {
                    focus = .reading
                    browser.search(kind: kind)
                } label: {
                    Text(kind.label).fontWeight(active ? .semibold : .regular)
                        .foregroundStyle(active ? greenText : Color.primary)
                        .padding(.horizontal, 12).frame(height: 29)
                        .background(active ? green.opacity(0.12) : .clear, in: RoundedRectangle(cornerRadius: 6))
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain).accessibilityAddTraits(active ? .isSelected : [])
            }
            Menu {
                ForEach(extra, id: \.self) { kind in
                    Button { browser.search(kind: kind) } label: {
                        if kind == browser.filter.kind { Label(kind.label, systemImage: "checkmark") }
                        else { Text(kind.label) }
                    }
                }
            } label: {
                Text(more ? browser.filter.kind.label : tr("更多类型"))
                    .foregroundStyle(more ? greenText : .primary)
            }
            .menuStyle(.borderlessButton).fixedSize().padding(.leading, 4)
            Spacer(minLength: 4)
            if let page = browser.current, page.filter.active, browser.loading == nil {
                Text(tr("找到 {0} 条", page.result.total)).foregroundStyle(.secondary).monospacedDigit()
            }
        }
        .padding(.horizontal, 16).padding(.vertical, 9)
        .disabled(browser.loading != nil || browser.stale)
    }

    private var browserBody: some View {
        ZStack {
            Color(nsColor: .controlBackgroundColor)
            if let loading = browser.loading {
                VStack(spacing: 14) {
                    ProgressView().controlSize(.regular)
                    Text(loading).foregroundStyle(.secondary)
                    Button(tr("停止读取"), action: browser.stop)
                }
            } else if let failure = browser.failure {
                VStack(spacing: 12) {
                    Image(systemName: "info.circle").font(.largeTitle).foregroundStyle(.secondary)
                    Text(failure).multilineTextAlignment(.center).frame(maxWidth: 460)
                    if !browser.stale {
                        Button(tr("重新读取聊天"), action: browser.retry)
                    }
                }
            } else if let page = browser.current {
                if page.result.total == 0 {
                    VStack(spacing: 10) {
                        Image(systemName: page.filter.kind == .image ? "photo.on.rectangle" : "magnifyingglass")
                            .font(.largeTitle).foregroundStyle(.secondary)
                        Text(tr("没有找到符合条件的消息")).font(.headline)
                        Text(page.filter.kind.visual && !page.filter.keyword.isEmpty
                             ? tr("关键词只匹配消息里的文字，不识别图片里的字。可以清除关键词再看图。")
                             : tr("试试更短的关键词，或放宽日期、发言人和消息类型。"))
                            .foregroundStyle(.secondary)
                        HStack {
                            if !page.filter.keyword.isEmpty && page.filter.kind != .all {
                                Button(tr("搜索所有类型")) { browser.search(kind: .all) }
                                Button(tr("只清除关键词")) { browser.editKeyword("") }
                            }
                            Button(tr("清空搜索条件"), action: browser.reset)
                        }
                    }
                } else {
                    RecordsView(browser: browser, page: page).id(page.id)
                }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private func footer(_ page: BrowserPage) -> some View {
        HStack(spacing: 12) {
            Label(page.filter.kind == .file
                  ? tr("这里显示文件名。要打开附件，请在导出设置里勾选「文件附件」。")
                  : tr("仅在本机查看，不会生成导出文件"), systemImage: "lock.fill")
            Spacer()
            if !browser.target.databaseOnly && page.filter.kind == .audio && page.result.total > 0 {
                Text(tr("点语音播放，再点暂停"))
            }
            if !browser.target.databaseOnly && page.filter.kind == .video && page.result.total > 0 {
                Text(tr("点封面播放视频"))
            }
            if page.filter.kind.visual && page.result.total > 0 {
                Text(tr("点图放大，空格预览或收起"))
            }
            if page.result.pages > 1 {
                Text(tr("滚动可连续浏览，← → 翻页"))
            }
        }
        .font(.callout).foregroundStyle(.secondary)
        .padding(.horizontal, 18).frame(height: 36)
    }

    private func pagination(_ page: BrowserPage) -> some View {
        HStack(spacing: 10) {
            Button {
                focus = .reading
                browser.turnPage(-1)
            } label: {
                Label(page.filter.active ? tr("上一页") : tr("更早的消息"), systemImage: "chevron.left")
            }
            .disabled(page.displayNumber == 1)
            .help(tr("上一页（←）"))
            PageNumber(current: page.displayNumber, total: page.result.pages, newestFirst: page.filter.active) { number in
                focus = .reading
                browser.goToPage(page.number(at: number))
            }
            Button {
                focus = .reading
                browser.turnPage(1)
            } label: {
                HStack(spacing: 5) {
                    Text(page.filter.active ? tr("下一页") : tr("更新的消息"))
                    Image(systemName: "chevron.right")
                }
            }
            .disabled(page.displayNumber == page.result.pages)
            .help(tr("下一页（→）"))
        }
        .fixedSize()
    }
}

// Focus the exact field in this sheet. This avoids the underlying chat
// list taking ⌘F, and keeps marked text in the input method until committed.
@MainActor
private final class SearchTarget {
    weak var field: NSTextField?

    func activate() {
        guard let field, field.isEnabled, let window = field.window else { return }
        window.makeFirstResponder(field)
        field.selectText(nil)
    }
}

private struct MessageSearchField: NSViewRepresentable {
    let target: SearchTarget
    @Binding var text: String
    @Binding var editing: Bool
    let submit: () -> Void
    let escape: () -> Void
    @Environment(\.isEnabled) private var enabled

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeNSView(context: Context) -> NSTextField {
        let field = NSTextField(string: text)
        field.placeholderString = tr("搜索消息或文件名，多个词用空格分开")
        field.setAccessibilityLabel(tr("搜索消息或文件名"))
        field.delegate = context.coordinator
        field.isBezeled = false
        field.drawsBackground = false
        field.focusRingType = .none
        field.cell?.usesSingleLineMode = true
        field.cell?.isScrollable = true
        field.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        field.setContentHuggingPriority(.defaultLow, for: .horizontal)
        target.field = field
        return field
    }

    func updateNSView(_ field: NSTextField, context: Context) {
        context.coordinator.owner = self
        field.isEnabled = enabled
        if (field.currentEditor() as? NSTextView)?.hasMarkedText() == true { return }
        if field.stringValue != text { field.stringValue = text }
    }

    @MainActor
    final class Coordinator: NSObject, NSTextFieldDelegate {
        var owner: MessageSearchField
        init(_ field: MessageSearchField) { owner = field }

        func controlTextDidBeginEditing(_ notification: Notification) { owner.editing = true }

        func controlTextDidChange(_ notification: Notification) {
            guard let field = notification.object as? NSTextField,
                  (field.currentEditor() as? NSTextView)?.hasMarkedText() != true else { return }
            owner.text = field.stringValue
        }

        func controlTextDidEndEditing(_ notification: Notification) { owner.editing = false }

        func control(_ control: NSControl, textView: NSTextView, doCommandBy selector: Selector) -> Bool {
            guard !textView.hasMarkedText() else { return false }
            if selector == #selector(NSResponder.insertNewline(_:)) {
                owner.submit()
                return true
            }
            if selector == #selector(NSResponder.cancelOperation(_:)) {
                owner.escape()
                return true
            }
            return false
        }
    }
}

private func dayLabel(_ date: Date) -> String {
    date.formatted(.dateTime.year().month(.twoDigits).day(.twoDigits).locale(InterfaceSettings.shared.current.locale))
}

private struct PageNumber: View {
    let current: Int
    let total: Int
    let newestFirst: Bool
    let go: (Int) -> Void
    @State private var editing = false
    @State private var input = ""

    private var valid: Int? {
        guard let page = Int(input.trimmingCharacters(in: .whitespacesAndNewlines)),
              (1...total).contains(page) else { return nil }
        return page
    }

    var body: some View {
        Button {
            input = ""
            editing = true
        } label: {
            HStack(spacing: 4) {
                Text(tr("{0} / {1} 页", current, total))
                Image(systemName: "chevron.down").imageScale(.small)
            }
        }
        .buttonStyle(.link).monospacedDigit().font(.callout).fixedSize()
        .help(tr("点此输入要跳转的页码"))
        .accessibilityLabel(tr("第 {0} 页，共 {1} 页。输入页码跳转", current, total))
        .popover(isPresented: $editing) {
            VStack(spacing: 12) {
                HStack {
                    TextField(tr("页码 1–{0}", total), text: $input).frame(width: 115)
                        .onSubmit { jump() }
                    Button(tr("跳转"), action: jump).disabled(valid == nil)
                }
                HStack {
                    Button(tr("最早一页")) { editing = false; go(newestFirst ? total : 1) }
                    Spacer()
                    Button(tr("最新一页")) { editing = false; go(newestFirst ? 1 : total) }
                }.buttonStyle(.link)
            }.padding(14).fixedSize()
        }
    }

    private func jump() {
        guard let valid else { return }
        editing = false
        go(valid)
    }
}

private struct DateSelector: View {
    @ObservedObject var browser: ChatBrowser
    @Environment(\.dismiss) private var dismiss
    @State private var range: Bool
    @State private var start: Date
    @State private var end: Date
    private let first: Date
    private let last: Date

    init(browser: ChatBrowser) {
        self.browser = browser
        let result = browser.current?.result
        let date = Date()
        let oldest = result?.first ?? 0
        let newest = result?.last ?? 0
        let first = oldest > 0 ? Date(timeIntervalSince1970: Double(oldest)) : date
        let last = newest > 0 ? Date(timeIntervalSince1970: Double(newest)) : date
        self.first = first
        self.last = last
        let from = browser.filter.start ?? last
        let through = browser.filter.end ?? last
        _start = State(initialValue: from)
        _end = State(initialValue: through)
        _range = State(initialValue: !Calendar.current.isDate(from, inSameDayAs: through))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 13) {
            Text(tr("按消息日期查找")).font(.headline)
            if browser.current?.result.last == 0 {
                Text(tr("这些消息缺少可识别的时间。")).foregroundStyle(.secondary)
            } else {
                Text(tr("消息范围  {0} 至 {1}", dayLabel(first), dayLabel(last)))
                    .foregroundStyle(.secondary).font(.callout)
                Picker(tr("时间"), selection: $range) {
                    Text(tr("某一天")).tag(false)
                    Text(tr("一段时间")).tag(true)
                }.pickerStyle(.segmented).labelsHidden()
                if range {
                    DatePicker(tr("开始日期"), selection: $start, displayedComponents: .date)
                    DatePicker(tr("结束日期"), selection: $end, displayedComponents: .date)
                    if Calendar.current.compare(start, to: end, toGranularity: .day) == .orderedDescending {
                        Text(tr("开始日期应早于或等于结束日期。")).foregroundStyle(.orange)
                    } else {
                        Text(tr("包含开始和结束当天，按这台 Mac 的本地时间计算。"))
                            .foregroundStyle(.secondary).font(.callout)
                    }
                } else {
                    DatePicker(tr("选择日期"), selection: $start, displayedComponents: .date)
                        .datePickerStyle(.graphical).labelsHidden()
                        .frame(maxWidth: .infinity)
                }
                Button(tr("选最后 7 天（截至 {0}）", dayLabel(last))) {
                    range = true
                    end = last
                    start = max(first,Calendar.current.date(byAdding: .day, value: -6, to: last) ?? last)
                }
                .buttonStyle(.link).help(tr("从最后一条消息往前数 7 天，点「按日期筛选」后生效"))
                HStack {
                    Button(tr("取消日期限制")) { dismiss(); browser.search(clearDate: true) }
                    Spacer()
                    Button(tr("按日期筛选")) {
                        dismiss()
                        browser.search(dates: (start,range ? end : start))
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(range && Calendar.current.compare(start, to: end, toGranularity: .day) == .orderedDescending)
                }
            }
        }
        .padding(16).frame(width: 320)
        .environment(\.locale, InterfaceSettings.shared.current.locale).tint(green)
    }
}

private struct MemberSelector: View {
    @ObservedObject var browser: ChatBrowser
    @Environment(\.dismiss) private var dismiss
    @State private var query = ""
    @State private var selected: Set<String>

    init(browser: ChatBrowser) {
        self.browser = browser
        _selected = State(initialValue: browser.filter.senders)
    }

    private var visible: [ChatMember] {
        let terms = query.split(whereSeparator: \.isWhitespace).map(String.init)
        return (browser.members ?? []).filter { member in
            terms.allSatisfy { member.displayName.localizedStandardContains($0) || member.handle.localizedStandardContains($0) }
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(tr("选择发言人")).font(.headline)
            Text(tr("只列出发过消息的人，可多选。不勾选时显示所有人的消息。")).font(.callout).foregroundStyle(.secondary)
            TextField(tr("搜索昵称或微信号"), text: $query)
            let matches = visible
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 4) {
                    if matches.isEmpty { Text(tr("没有匹配的发言人")).foregroundStyle(.secondary).padding(.vertical) }
                    ForEach(matches) { member in
                        let checked = selected.contains(member.id)
                        Button {
                            if checked { selected.remove(member.id) } else { selected.insert(member.id) }
                        } label: {
                            HStack(spacing: 10) {
                                Image(systemName: checked ? "checkmark.square.fill" : "square")
                                    .foregroundStyle(checked ? green : Color.secondary)
                                VStack(alignment: .leading, spacing: 3) {
                                    Text(verbatim: member.displayName).lineLimit(1)
                                    if !member.handle.isEmpty {
                                        Text(verbatim: member.handle).font(.caption).foregroundStyle(.secondary)
                                            .lineLimit(1).truncationMode(.middle)
                                    }
                                }
                                Spacer()
                                Text(tr("{0} 条", member.count)).font(.callout).foregroundStyle(.secondary)
                            }
                            .padding(.vertical, 5).frame(maxWidth: .infinity).contentShape(Rectangle())
                        }
                        .buttonStyle(.plain).accessibilityAddTraits(checked ? .isSelected : [])
                    }
                }
            }
            .frame(height: min(260, CGFloat(max(2,browser.members?.count ?? 0))*46))
            Divider()
            HStack {
                Button(tr("清空勾选")) { selected.removeAll() }.buttonStyle(.link)
                    .disabled(selected.isEmpty)
                Spacer()
                Button(tr("取消")) { dismiss() }
                Button(selected.isEmpty ? tr("不限发言人") : tr("只看选中的 {0} 人", selected.count)) {
                    dismiss()
                    browser.search(senders: selected)
                }.buttonStyle(.borderedProminent)
            }
        }
        .padding(16).frame(width: 364).tint(green)
    }
}

// A section is one bounded response from the reader. Observe the sections,
// not every bubble. The same SwiftUI scroll view stays mounted as we page.
private struct SectionFrames: PreferenceKey {
    static var defaultValue: [Int: CGRect] = [:]
    static func reduce(value: inout [Int: CGRect], nextValue: () -> [Int: CGRect]) {
        value.merge(nextValue(), uniquingKeysWith: { _, new in new })
    }
}

private struct VisiblePhotos: PreferenceKey {
    static var defaultValue: [Int] = []
    static func reduce(value: inout [Int], nextValue: () -> [Int]) { value += nextValue() }
}

@MainActor
private final class ReadingPosition {
    weak var scroll: NSScrollView?
    var frames: [Int: CGRect] = [:]
    var ready = false
    var movedPhoto = false
    private(set) var adjusting = false

    // Keep the same line under the pointer when inserting older messages above
    // it or discarding a distant section. Heights include wrapped text.
    func update(_ incoming: [Int: CGRect]) {
        let old = frames
        frames = incoming
        guard ready, !adjusting, old.keys != incoming.keys, let scroll,
              let shared = old.keys.first(where: { incoming[$0] != nil }),
              let before = old[shared], let after = incoming[shared] else { return }
        let change = after.minY - before.minY
        guard abs(change) > 1 else { return }
        // Geometry preferences arrive before AppKit updates the document
        // height. Constraining against the old bounds would lose this offset.
        adjusting = true
        let targetY = scroll.contentView.bounds.minY + change
        DispatchQueue.main.async { [weak self, weak scroll] in
            guard let self, let scroll, self.scroll === scroll else { return }
            defer { self.adjusting = false }
            scroll.layoutSubtreeIfNeeded()
            let clip = scroll.contentView
            let oldY = clip.bounds.minY
            var requested = clip.bounds
            requested.origin.y = targetY
            clip.scroll(to: clip.constrainBoundsRect(requested).origin)
            scroll.reflectScrolledClipView(clip)
            let applied = clip.bounds.minY - oldY
            if self.frames == incoming {
                self.frames = incoming.mapValues { $0.offsetBy(dx: 0, dy: -applied) }
            }
        }
    }
}

private struct ScrollLocator: NSViewRepresentable {
    let position: ReadingPosition
    func makeNSView(context: Context) -> NSView { NSView(frame: .zero) }
    func updateNSView(_ view: NSView, context: Context) {
        DispatchQueue.main.async { [weak view] in
            if let scroll = view?.enclosingScrollView { position.scroll = scroll }
        }
    }
}

private struct RecordsView: View {
    @ObservedObject var browser: ChatBrowser
    let page: BrowserPage
    @State private var position = ReadingPosition()

    var body: some View {
        GeometryReader { viewport in
            records(size: viewport.size)
        }
    }

    private func records(size: CGSize) -> some View {
        ScrollViewReader { proxy in
            ScrollView {
                VStack(spacing: 0) {
                    ForEach(page.sections, id: \.page) { section in
                        content(section, size: size)
                            .background {
                                GeometryReader { geometry in
                                    Color.clear.preference(key: SectionFrames.self,
                                        value: [section.page: geometry.frame(in: .named("messageViewport"))])
                                }
                            }
                    }
                    Color.clear.frame(height: 1).id("endOfChat")
                }
                .background(ScrollLocator(position: position))
            }
            .coordinateSpace(name: "messageViewport")
            .onPreferenceChange(VisiblePhotos.self) { ids in
                browser.visiblePhotos(ids, in: page.id)
            }
            .onPreferenceChange(SectionFrames.self) { frames in
                guard !frames.isEmpty, frames.count == page.sections.count else { return }
                position.update(frames)
                followScroll(height: size.height)
            }
            .onAppear {
                DispatchQueue.main.async {
                    guard browser.current?.id == page.id else { return }
                    if let id = browser.picture?.id ?? page.focus, page.section(containing: id) != nil {
                        proxy.scrollTo(id, anchor: .center)
                    } else if page.startAtBottom {
                        proxy.scrollTo("endOfChat", anchor: .bottom)
                    }
                    DispatchQueue.main.async {
                        position.ready = true
                        if !page.startAtBottom || (position.frames[page.result.page]?.height ?? 0) < size.height {
                            followScroll(height: size.height)
                        }
                    }
                }
            }
            .onChange(of: browser.picture?.id) { old, new in
                if old != nil && new != nil { position.movedPhoto = true }
                if new == nil {
                    if position.movedPhoto, let id = old, page.section(containing: id) != nil {
                        proxy.scrollTo(id, anchor: .center)
                    }
                    position.movedPhoto = false
                    DispatchQueue.main.async { followScroll(height: size.height) }
                }
            }
        }
    }

    // Preload just beyond the viewport. A page jump, a new filter, or a
    // different conversation invalidates pending scroll notifications.
    private func followScroll(height: CGFloat) {
        guard position.ready, !position.adjusting, height > 0, !browser.covered, browser.current?.id == page.id,
              let first = page.sections.first, let last = page.sections.last,
              let top = position.frames[first.page]?.minY,
              let bottom = position.frames[last.page]?.maxY else { return }
        if top >= -1 {
            browser.visiblePage(first.page, in: page.id)
        } else if bottom <= height + 1 {
            browser.visiblePage(last.page, in: page.id)
        } else if let visible = page.sections.first(where: {
            guard let frame = position.frames[$0.page] else { return false }
            return frame.minY <= height/2 && frame.maxY > height/2
        }) {
            browser.visiblePage(visible.page, in: page.id)
        }
        let margin = min(380, height * 0.72)
        if top >= -margin, page.canExtend(to: first.page - page.step) {
            browser.extend(to: first.page - page.step)
        } else if bottom <= height + margin, page.canExtend(to: last.page + page.step) {
            browser.extend(to: last.page + page.step)
        }
    }

    @ViewBuilder
    private func content(_ section: RecordPage, size: CGSize) -> some View {
        if page.filter.kind.visual {
            // Choose a column count that divides the reader's 48-item batch,
            // so adjacent batches look like one uninterrupted grid.
            let count = size.width >= 1140 ? 6 : (size.width >= 740 ? 4 : 3)
            let width = max(1,(size.width - 36 - 14 * CGFloat(count-1)) / CGFloat(count))
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(),spacing: 14),count: count), spacing: 18) {
                ForEach(section.messages) { message in
                    VStack(alignment: .leading, spacing: 6) {
                        GeometryReader { area in
                            let frame = area.frame(in: .named("messageViewport"))
                            if frame.maxY >= -160 && frame.minY <= size.height + 160 {
                                PictureTile(browser: browser, message: message)
                                    .preference(key: VisiblePhotos.self,
                                                value: (0...size.height).contains(frame.midY) ? [message.id] : [])
                            }
                        }
                        .frame(height: width / 1.28)
                        .overlay(RoundedRectangle(cornerRadius: 8)
                            .strokeBorder((browser.selectedPhoto ?? page.focus) == message.id ? green : .clear,lineWidth: 3))
                        Text(verbatim: message.displaySender).lineLimit(1).fontWeight(.medium)
                        Text(message.time).lineLimit(1).font(.caption).foregroundStyle(.secondary)
                    }
                    .id(message.id)
                }
            }
            .padding(.horizontal,18).padding(.vertical,9)
        } else {
            VStack(alignment: .leading, spacing: page.filter.active ? 0 : 14) {
                ForEach(section.messages) { message in
                    MessageRow(browser: browser, message: message, filter: page.filter,
                               highlighted: (browser.previous?.focus ?? browser.selectedPhoto ?? page.focus) == message.id,
                               viewportHeight: size.height)
                        .id(message.id)
                }
            }
            .padding(.horizontal, 22).padding(.vertical, 8)
        }
    }
}

// Use literal strings, never interpret message bodies as Markdown, links or HTML.
private func marked(_ text: String, terms: [String]) -> Text {
    guard !terms.isEmpty else { return Text(verbatim: text) }
    // Search the immutable UTF-16 string, not an attributed substring whose
    // run structure changes at every hit. Coalesce overlapping terms first.
    let source = text as NSString
    var hits = IndexSet()
    for term in Set(terms) where !term.isEmpty {
        var offset = 0
        while offset < source.length {
            let range = source.range(of: term, options: [.caseInsensitive, .widthInsensitive],
                                     range: NSRange(location: offset, length: source.length - offset))
            guard range.location != NSNotFound, range.length > 0 else { break }
            offset = NSMaxRange(range)
            hits.insert(integersIn: range.location..<offset)
        }
    }
    guard !hits.isEmpty else { return Text(verbatim: text) }
    let result = NSMutableAttributedString(string: text)
    let colors: [NSAttributedString.Key: Any] = [.backgroundColor: NSColor.systemYellow, .foregroundColor: NSColor.black]
    result.beginEditing()
    for range in hits.rangeView { result.addAttributes(colors, range: NSRange(range)) }
    result.endEditing()
    guard let highlights = try? AttributedString(result, including: \.appKit) else { return Text(verbatim: text) }
    return Text(highlights)
}

private struct MessageRow: View {
    let browser: ChatBrowser
    let message: ChatRecord
    let filter: RecordFilter
    let highlighted: Bool
    let viewportHeight: CGFloat

    var body: some View {
        if filter.active {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 10) {
                    Text(verbatim: message.displaySender).fontWeight(.semibold).lineLimit(1)
                    Text(message.time).foregroundStyle(.secondary).font(.callout)
                    Spacer()
                    Button(tr("查看前后消息")) { browser.context(message) }.buttonStyle(.link)
                }
                if message.kind.audiovisual {
                    PlayableMessage(browser: browser, message: message, viewportHeight: viewportHeight, result: true)
                } else {
                    marked(message.displayText, terms: filter.terms).lineLimit(6)
                        .fixedSize(horizontal: false, vertical: true)
                    if message.more || message.displayText.count > 200 || message.displayText.contains("\n") {
                        Button(tr("查看全文")) { browser.openText(message) }.buttonStyle(.link)
                    }
                }
                Divider().padding(.top, 5)
            }
            .padding(.top, 11).padding(.horizontal, 10)
            .background(highlighted ? green.opacity(0.1) : .clear)
            .contentShape(Rectangle()).onTapGesture {
                if !message.kind.audiovisual { browser.context(message) }
            }
        } else {
            HStack(alignment: .top, spacing: 0) {
                if message.me { Spacer(minLength: 100) }
                VStack(alignment: message.me ? .trailing : .leading, spacing: 6) {
                    HStack(spacing: 10) {
                        Text(verbatim: message.displaySender).fontWeight(.medium).lineLimit(1)
                        Text(message.time).foregroundStyle(.secondary)
                    }.font(.callout)
                    if message.kind.audiovisual {
                        PlayableMessage(browser: browser, message: message, viewportHeight: viewportHeight, result: false)
                    } else if message.kind.visual {
                        GeometryReader { geometry in
                            let box = geometry.frame(in: .named("messageViewport"))
                            if box.maxY >= -160 && box.minY <= viewportHeight + 160 {
                                PictureTile(browser: browser, message: message)
                            }
                        }
                        .frame(width: 196, height: 154)
                    } else {
                        VStack(alignment: .leading, spacing: 8) {
                            Text(verbatim: message.displayText)
                                .textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
                            if message.more {
                                Button(tr("查看全文")) { browser.openText(message) }.buttonStyle(.link)
                            }
                        }
                        .padding(.horizontal, 13).padding(.vertical, 10)
                        .background(message.me ? green.opacity(0.15) : Color(nsColor: .quaternaryLabelColor).opacity(0.42),
                                    in: RoundedRectangle(cornerRadius: 11))
                    }
                }
                .padding(5)
                .overlay(RoundedRectangle(cornerRadius: 13).strokeBorder(highlighted ? green : .clear, lineWidth: 2))
                if !message.me { Spacer(minLength: 100) }
            }
        }
    }
}

private struct PictureTile: View {
    let browser: ChatBrowser
    let message: ChatRecord
    @State private var content: DisplayPhoto?

    var body: some View {
        Button { browser.openPhoto(message) } label: {
            ZStack {
                RoundedRectangle(cornerRadius: 8).fill(Color.secondary.opacity(0.09))
                if let image = content?.pixels {
                    GeometryReader { area in
                        Image(decorative: image, scale: 1)
                            .resizable().interpolation(.high).aspectRatio(contentMode: message.kind == .sticker ? .fit : .fill)
                            .frame(width: area.size.width, height: area.size.height)
                            .clipped()
                    }
                    if content?.thumbnail == true {
                        Text(tr("仅缩略图")).font(.caption).padding(.horizontal, 6).padding(.vertical, 3)
                            .foregroundStyle(.white).background(.black.opacity(0.7), in: RoundedRectangle(cornerRadius: 5))
                            .frame(maxWidth: .infinity,maxHeight: .infinity,alignment: .bottomTrailing).padding(6)
                    }
                } else if let reason = content?.reason {
                    VStack(spacing: 5) {
                        Image(systemName: "photo").font(.title2)
                        Text(reason).font(.caption).multilineTextAlignment(.center)
                    }.foregroundStyle(.secondary).padding(8)
                } else {
                    ProgressView().controlSize(.small)
                }
            }
            .aspectRatio(1.28, contentMode: .fit)
            .clipShape(RoundedRectangle(cornerRadius: 8))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(tr("{0}，{1}，{2}", message.displaySender, message.time, content?.reason ?? tr("查看大图")))
        .help(content?.reason ?? tr("点击查看大图"))
        .task(id: message.id, priority: .utility) {
            do {
                let value = try await browser.session.image(message.id, large: false)
                if !Task.isCancelled { content = value }
            } catch {
                if !Task.isCancelled { browser.handle(error) }
            }
        }
    }
}

private struct PhotoViewer: View {
    @ObservedObject var browser: ChatBrowser
    let message: ChatRecord
    @State private var photo: DisplayPhoto?
    @State private var zoom: CGFloat = 1
    @GestureState private var pinch: CGFloat = 1

    private var effectiveZoom: CGFloat { min(5,max(1,zoom * pinch)) }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                Button(action: browser.dismissPreview) {
                    Label(tr("收起大图"), systemImage: "xmark")
                }
                .keyboardShortcut(.cancelAction)
                .help(tr("收起大图（空格或 Esc）"))
                Text(verbatim: message.displaySender).fontWeight(.medium).lineLimit(1)
                Text(message.time).foregroundStyle(.secondary).fixedSize()
                if photo?.thumbnail == true { Text(tr("仅缩略图")).foregroundStyle(.secondary).fixedSize() }
                Spacer()
                if let position = browser.picturePosition {
                    Text(position).monospacedDigit().foregroundStyle(.secondary)
                }
                Button(tr("查看前后消息")) { browser.context(message) }
                    .disabled(browser.loading != nil)
            }
            .padding(.horizontal, 18).frame(height: 52)
            ZStack {
                Color.black.opacity(0.94).onTapGesture { browser.dismissPreview() }
                if browser.loading != nil {
                    Button(tr("停止加载图片"), action: browser.stop)
                } else if let pixels = photo?.pixels {
                    picture(pixels)
                } else if let reason = photo?.reason {
                    VStack(spacing: 12) {
                        Image(systemName: "photo").font(.largeTitle)
                        Text(reason)
                    }.foregroundStyle(.white)
                } else {
                    ProgressView().tint(.white)
                }
                HStack {
                    if browser.canMovePhoto(-1) { photoArrow(-1) }
                    Spacer()
                    if browser.canMovePhoto(1) { photoArrow(1) }
                }
                .padding(.horizontal, 14)
            }
            HStack(spacing: 14) {
                Label(tr("空格或 Esc 收起"), systemImage: "space")
                if browser.canMovePhoto(-1) || browser.canMovePhoto(1) {
                    Text(tr("← → 切换"))
                }
                if photo?.pixels != nil { Text(tr("双击缩放")) }
                Spacer(minLength: 0)
                if photo?.pixels != nil {
                    Button { zoom = max(1, zoom-0.5) } label: { Image(systemName: "minus.magnifyingglass") }
                        .disabled(zoom <= 1).accessibilityLabel(tr("缩小")).help(tr("缩小图片"))
                    Slider(value: $zoom, in: 1...5).frame(width: 126).accessibilityLabel(tr("缩放"))
                    Button { zoom = min(5, zoom+0.5) } label: { Image(systemName: "plus.magnifyingglass") }
                        .disabled(zoom >= 5).accessibilityLabel(tr("放大")).help(tr("放大图片"))
                    Button(tr("整张显示")) { zoom = 1 }.help(tr("缩放到能看到整张图片"))
                }
            }
            .font(.callout)
            .padding(.horizontal, 20).frame(height: 48)
        }
        .background(Color(nsColor: .windowBackgroundColor))
        .task(id: message.id, priority: .userInitiated) {
            do {
                let value = try await browser.session.image(message.id, large: true)
                if !Task.isCancelled { photo = value }
            } catch {
                if !Task.isCancelled { browser.handle(error) }
            }
        }
    }

    private func photoArrow(_ step: Int) -> some View {
        let previous = step < 0
        return Button { browser.movePhoto(step) } label: {
            Image(systemName: previous ? "chevron.left" : "chevron.right")
                .font(.system(size: 19,weight: .semibold))
                .foregroundStyle(.white)
                .frame(width: 44,height: 44)
                .background(.black.opacity(0.50),in: Circle())
                .overlay(Circle().strokeBorder(.white.opacity(0.32)))
                .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(previous ? tr("上一张") : tr("下一张"))
        .help(previous ? tr("上一张（←）") : tr("下一张（→）"))
        .keyboardShortcut(previous ? .leftArrow : .rightArrow,modifiers: [])
    }

    private func picture(_ pixels: CGImage) -> some View {
        GeometryReader { canvas in
            let scale = min(canvas.size.width/CGFloat(pixels.width), canvas.size.height/CGFloat(pixels.height))
            ScrollView([.horizontal,.vertical]) {
                Image(decorative: pixels, scale: 1)
                    .resizable().interpolation(.high)
                    .frame(width: CGFloat(pixels.width)*scale*effectiveZoom,
                           height: CGFloat(pixels.height)*scale*effectiveZoom)
                    .contentShape(Rectangle())
                    .onTapGesture(count: 2) { zoom = zoom > 1 ? 1 : 2 }
                    .gesture(MagnificationGesture().updating($pinch) { value, state, _ in
                        state = value
                    }.onEnded { value in zoom = min(5,max(1,zoom*value)) })
                    .frame(minWidth: canvas.size.width, minHeight: canvas.size.height)
                    .background {
                        Color.clear.contentShape(Rectangle()).onTapGesture { browser.dismissPreview() }
                    }
            }
            .defaultScrollAnchor(.center)
        }
    }
}

private struct MessageReader: View {
    @ObservedObject var browser: ChatBrowser
    let message: ChatRecord
    @State private var part: MessagePart?
    @State private var number: Int

    init(browser: ChatBrowser, message: ChatRecord) {
        self.browser = browser
        self.message = message
        _number = State(initialValue: message.part)
    }

    var body: some View {
        VStack(spacing: 14) {
            HStack {
                Button(action: browser.dismissPreview) { Label(tr("收起全文"),systemImage: "xmark") }
                    .keyboardShortcut(.cancelAction)
                    .help(tr("收起全文（空格或 Esc）"))
                Text(verbatim: message.displaySender).fontWeight(.medium).lineLimit(1)
                Text(message.time).foregroundStyle(.secondary)
                Spacer()
                if browser.filter.active {
                    Button(tr("查看前后消息")) { browser.context(message) }
                }
            }
            Divider()
            if let part, part.page == number {
                ScrollView {
                    marked(part.text,terms: browser.filter.terms)
                        .frame(maxWidth: .infinity,alignment: .leading)
                        .textSelection(.enabled)
                        .fixedSize(horizontal: false,vertical: true).padding(14)
                }
                .frame(maxHeight: .infinity)
                .background(.background, in: RoundedRectangle(cornerRadius: 10))
                if part.pages > 1 {
                    HStack {
                        Button(tr("上一段")) { number -= 1 }.disabled(number == 0)
                        Text("\(number+1) / \(part.pages)").monospacedDigit()
                        Button(tr("下一段")) { number += 1 }.disabled(number == part.pages - 1)
                    }
                }
            } else {
                ProgressView().frame(maxWidth: .infinity,maxHeight: .infinity)
            }
        }
        .padding(20)
        .background(Color(nsColor: .windowBackgroundColor))
        .task(id: number) {
            do {
                let value = try await browser.session.fullText(message.id,part:number)
                if !Task.isCancelled { part = value }
            } catch {
                if !Task.isCancelled { browser.handle(error) }
            }
        }
    }
}
