import SwiftUI

// Use one set of columns for the header, the chat list and the selection review.
// The checkbox and avatar aren't part of the name column.
private enum ChatColumns {
    static let spacing: CGFloat = 12
    static var actions: CGFloat { InterfaceSettings.shared.current == .english ? 100 : 78 }
}

private struct ChatFields<Name: View, Count: View, Latest: View>: View {
    let name: Name
    let account: String?
    let kind: Text
    let count: Count
    let latest: Latest

    var body: some View {
        HStack(spacing: ChatColumns.spacing) {
            name.frame(maxWidth: .infinity, alignment: .leading)
            if let account {
                Text(account).truncationMode(.middle).help(account)
                    .frame(width: 108, alignment: .leading)
            }
            kind.frame(width: InterfaceSettings.shared.current == .english ? 60 : 56, alignment: .leading)
            count.frame(width: InterfaceSettings.shared.current == .english ? 84 : 76, alignment: .trailing)
            latest.frame(width: 130, alignment: .trailing)
        }
        .lineLimit(1)
    }
}

// macOS may reserve a scrollbar gutter. Only horizontal changes affect the
// header, so scrolling through a long list doesn't trigger new layout work.
struct ChatFieldBounds: PreferenceKey {
    static let space = "chatFieldBounds"
    static var defaultValue: Range<CGFloat>? { nil }
    static func reduce(value: inout Range<CGFloat>?, nextValue: () -> Range<CGFloat>?) {
        value = value ?? nextValue()
    }
}

private struct ChatRow: View {
    let chat: Chat
    let showAccount: Bool
    let selected: Bool
    var browse: ((Bool) -> Void)? = nil
    let toggle: () -> Void

    var body: some View {
        HStack(spacing: ChatColumns.spacing) {
            Toggle("", isOn: Binding(get: { selected }, set: { _ in toggle() }))
                .toggleStyle(.checkbox)
                .labelsHidden()
                .accessibilityLabel(showAccount ? tr("选择{0}，{1}", chat.name, chat.account) : tr("选择{0}", chat.name))
            HStack(spacing: ChatColumns.spacing) {
                Image(systemName: chat.kind.symbol)
                    .font(.system(size: 15, weight: .medium))
                    .foregroundStyle(chat.kind == .group ? Color.blue : green)
                    .frame(width: 34, height: 34)
                    .background((chat.kind == .group ? Color.blue : green).opacity(0.10), in: Circle())
                    .accessibilityHidden(true)
                ChatFields(
                    name: VStack(alignment: .leading, spacing: 3) {
                        Text(chat.name).fontWeight(.medium)
                        Text(chat.kind == .unknown ? tr("缺少联系人信息") : chat.user)
                            .font(.callout).foregroundStyle(.secondary).truncationMode(.middle)
                    }
                    .help(browse == nil ? chat.name + "\n" + chat.user : tr("点击查看聊天记录，不会导出文件。")),
                    account: showAccount ? chat.account : nil,
                    kind: Text(chat.kind.rowLabel).foregroundStyle(.secondary),
                    count: Text(chat.count.formatted()).monospacedDigit(),
                    latest: Text(chat.time).foregroundStyle(.secondary).monospacedDigit().font(.callout)
                )
                .background {
                    if browse != nil {
                        GeometryReader { proxy in
                            let rect = proxy.frame(in: .named(ChatFieldBounds.space))
                            Color.clear.preference(key: ChatFieldBounds.self, value: rect.minX..<rect.maxX)
                        }
                    }
                }
            }
            .contentShape(Rectangle())
            .onTapGesture {
                if let browse { browse(false) } else { toggle() }
            }
            if let browse {
                HStack(spacing: 12) {
                    Button(tr("看记录")) { browse(false) }
                        .help(tr("直接阅读和搜索聊天记录"))
                        .accessibilityLabel(tr("查看{0}的聊天记录", chat.name))
                    Button(tr("看图")) { browse(true) }
                        .help(tr("直接查看这个聊天的图片"))
                        .accessibilityLabel(tr("查看{0}的图片", chat.name))
                }
                .buttonStyle(.link).fixedSize().frame(width: ChatColumns.actions)
            }
        }
        .accessibilityElement(children: .contain)
        .lineLimit(1)
        .padding(.vertical, 4)
    }
}

struct ChatSelection: View {
    @ObservedObject var model: Model
    @FocusState private var searching: Bool
    @State private var fieldBounds: Range<CGFloat>?

    var body: some View {
        VStack(spacing: 0) {
            if let notice = model.sourceNotice {
                HStack(spacing: 10) {
                    Label(notice, systemImage: "exclamationmark.triangle.fill").font(.callout)
                    Spacer()
                    if let source = model.source {
                        Button(tr("重新读取备份")) { model.load(source) }.controlSize(.small)
                    }
                }
                .padding(.horizontal, 20).padding(.vertical, 9)
                .background(Color.orange.opacity(0.12))
            }
            filters
            Divider()
            if !model.visible.isEmpty {
                columnLabels
                Divider()
            }
            List(model.visible) { item in
                ChatRow(chat: item, showAccount: model.accounts.count > 1,
                        selected: model.selected.contains(item.id),
                        browse: { model.browse(item, photos: $0) }) { model.toggle(item.id) }
                    .listRowInsets(EdgeInsets(top: 3, leading: 20, bottom: 3, trailing: 20))
                    .listRowBackground(model.selected.contains(item.id) ? green.opacity(0.08) : Color.clear)
            }
            .listStyle(.plain)
            .disabled(model.sourceChanged)
            .overlay {
                if model.visible.isEmpty {
                    VStack(spacing: 8) {
                        Text(tr("没有找到匹配的聊天")).font(.headline)
                        Text(tr("这里按名称和微信号查找。点开一个聊天后可以搜索消息正文。")).foregroundStyle(.secondary)
                        Button(tr("显示全部聊天"), action: model.resetFilters)
                    }
                }
            }
            Divider()
            selectionBar
        }
        .coordinateSpace(name: ChatFieldBounds.space)
        .onPreferenceChange(ChatFieldBounds.self) { bounds in
            if let bounds, !bounds.isEmpty, bounds != fieldBounds { fieldBounds = bounds }
        }
        .onChange(of: model.step) { _, step in
            if step != .chats { searching = false }
        }
    }

    private var filters: some View {
        VStack(spacing: 13) {
            HStack(spacing: 12) {
                HStack(spacing: 6) {
                    Button { searching = true } label: {
                        Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
                    }
                    .buttonStyle(.plain)
                    .keyboardShortcut(model.step == .chats && model.browser == nil
                                      ? KeyboardShortcut("f", modifiers: .command) : nil)
                    .help(tr("查找聊天（⌘F）")).accessibilityLabel(tr("查找聊天"))
                    TextField(tr("搜索群名、昵称、备注或微信号"), text: $model.query)
                        .focused($searching).textFieldStyle(.plain)
                        .onExitCommand {
                            if model.query.isEmpty { searching = false } else { model.query = "" }
                        }
                    if !model.query.isEmpty {
                        Button { model.query = "" } label: {
                            Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary)
                        }
                        .buttonStyle(.plain).help(tr("清除搜索")).accessibilityLabel(tr("清除搜索"))
                    }
                }
                .padding(.horizontal, 9).padding(.vertical, 7)
                .background(.background, in: RoundedRectangle(cornerRadius: 7))
                .overlay(RoundedRectangle(cornerRadius: 7)
                    .stroke(searching ? green : .secondary.opacity(0.27), lineWidth: searching ? 1.5 : 0.7))
                Picker(tr("聊天类型"), selection: $model.kind) {
                    ForEach(ChatKind.allCases, id: \.self) { Text($0.label).tag($0) }
                }
                .labelsHidden().pickerStyle(.segmented).frame(width: 306)
                if model.accounts.count > 1 {
                    Picker(tr("微信账号"), selection: $model.account) {
                        Text(tr("全部账号")).tag("")
                        ForEach(model.accounts, id: \.self) { Text($0).tag($0) }
                    }
                    .labelsHidden().frame(width: 136)
                }
            }
            HStack(spacing: 13) {
                Text(model.hasFilters ? tr("找到 {0} 个聊天", model.visible.count) : tr("共 {0} 个聊天", model.sessions.count))
                    .foregroundStyle(.secondary).monospacedDigit()
                if model.hasFilters {
                    Button(tr("显示全部聊天"), action: model.resetFilters).buttonStyle(.link)
                }
                Spacer()
                if model.accounts.count > 1 && model.account.isEmpty && !model.hasFilters {
                    Text(tr("这份备份有 {0} 个微信账号", model.accounts.count)).font(.callout).foregroundStyle(.secondary)
                }
                Button(model.allVisibleSelected ? tr("取消勾选列表中的 {0} 个聊天", model.visible.count) : tr("勾选列表中的 {0} 个聊天", model.visible.count),
                       action: model.toggleVisible)
                    .disabled(model.visible.isEmpty || model.sourceChanged)
                    .help(tr("只改变当前列表里显示的聊天。切换搜索或账号会保留之前的勾选。"))
            }
        }
        .padding(.horizontal, 20).padding(.vertical, 13)
    }

    private var columnLabels: some View {
        Color(nsColor: .controlBackgroundColor)
            .frame(height: 32)
            .overlay(alignment: .leading) {
                if let bounds = fieldBounds {
                    HStack(spacing: ChatColumns.spacing) {
                        ChatFields(
                            name: sortButton(tr("聊天"), .name),
                            account: model.accounts.count > 1 ? tr("所属账号") : nil,
                            kind: Text(tr("类型")),
                            count: sortButton(tr("消息数"), .count),
                            latest: sortButton(tr("最近消息"), .latest)
                        )
                        .frame(width: bounds.upperBound - bounds.lowerBound)
                        Text(tr("直接查看")).frame(width: ChatColumns.actions)
                    }
                    .font(.callout).foregroundStyle(.secondary)
                    .padding(.leading, bounds.lowerBound)
                }
            }
    }

    private func sortButton(_ label: String, _ column: ChatOrder) -> some View {
        let arrow = Image(systemName: model.order != column ? "chevron.up.chevron.down" :
                          model.ascending ? "arrow.up" : "arrow.down")
            .font(.caption2).accessibilityHidden(true)
        return Button { model.sortChats(by: column) } label: {
            HStack(spacing: 4) {
                if column != .name { arrow }
                Text(label)
                if column == .name { arrow }
            }
        }
        .buttonStyle(.plain).help(tr("按{0}排序，再点一次可反向排序", label))
        .accessibilityValue(model.order != column ? tr("未排序") : model.ascending ? tr("升序") : tr("降序"))
    }

    private var selectionBar: some View {
        HStack(spacing: 14) {
            if model.selected.isEmpty {
                VStack(alignment: .leading, spacing: 3) {
                    Text(tr("点聊天名看记录，点「看图」浏览图片")).fontWeight(.medium)
                    Text(tr("需要导出时，先勾选左侧的方框，再选要保存的内容和位置。")).font(.callout).foregroundStyle(.secondary)
                }
            } else {
                VStack(alignment: .leading, spacing: 4) {
                    Text(tr("已选 {0} 个聊天，{1} 条消息", model.selected.count, model.chosenMessages))
                        .fontWeight(.medium).monospacedDigit()
                    if model.hiddenCount > 0 {
                        Label(tr("有 {0} 个不在当前列表，仍会导出", model.hiddenCount), systemImage: "eye.slash")
                            .font(.callout).foregroundStyle(.orange)
                    } else if model.selectedAccounts > 1 {
                        Text(tr("涉及 {0} 个微信账号", model.selectedAccounts)).font(.callout).foregroundStyle(.secondary)
                    }
                }
                Button(tr("查看已选聊天…")) { model.reviewSelection = true }
                    .help(tr("核对所有勾选的聊天，也可以取消勾选"))
            }
            Spacer(minLength: 0)
            Button(action: model.openSettings) {
                HStack(spacing: 8) {
                    Text(tr("设置导出内容和位置"))
                    Image(systemName: "chevron.right").font(.callout.weight(.semibold))
                }.frame(minWidth: 90)
            }
            .controlSize(.large).buttonStyle(.borderedProminent)
            .disabled(model.selected.isEmpty || model.sourceChanged)
            .help(tr("先设置格式、内容和保存位置，点「开始导出」后才会保存文件"))
        }
        .padding(.horizontal, 20).frame(minHeight: 72)
    }
}

struct SelectionReview: View {
    @Environment(\.dismiss) private var dismiss
    let items: [Chat]
    let accounts: Bool
    let apply: (Set<String>) -> Void
    @State private var kept: Set<String>
    @State private var query = ""
    private var filtered: [Chat] {
        query.isEmpty ? items : matchingChats(items, query: query)
    }

    init(items: [Chat], accounts: Bool, apply: @escaping (Set<String>) -> Void) {
        self.items = items
        self.apply = apply
        self.accounts = accounts
        _kept = State(initialValue: Set(items.map(\.id)))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(tr("已选聊天")).font(.title2.bold())
            Text(tr("这里包含所有已勾选的聊天。取消勾选只会把它从本次导出中移除，原聊天不会删除。"))
                .foregroundStyle(.secondary)
            if items.count > 6 {
                HStack {
                    TextField(tr("在已选聊天中搜索"), text: $query)
                    if !query.isEmpty {
                        Button(tr("清除搜索")) { query = "" }.buttonStyle(.link)
                    }
                }
            }
            List(filtered) { item in
                ChatRow(chat: item, showAccount: accounts, selected: kept.contains(item.id)) {
                    if kept.contains(item.id) { kept.remove(item.id) } else { kept.insert(item.id) }
                }
            }
            .listStyle(.inset).frame(height: min(320, max(108, CGFloat(items.count) * 58 + 16)))
            .overlay {
                if filtered.isEmpty { Text(tr("已选聊天中没有匹配项。")).foregroundStyle(.secondary) }
            }
            HStack(spacing: 12) {
                if query.isEmpty {
                    Button(kept.isEmpty ? tr("恢复原来的勾选") : tr("取消所有勾选")) {
                        kept = kept.isEmpty ? Set(items.map(\.id)) : []
                    }.buttonStyle(.link)
                }
                Text(tr("共勾选 {0} 个", kept.count)).foregroundStyle(.secondary)
                Spacer()
                Button(tr("取消")) { dismiss() }.keyboardShortcut(.cancelAction)
                Button(kept.isEmpty ? tr("清空勾选并返回列表") : tr("保存勾选")) {
                    apply(kept)
                    dismiss()
                }
                .buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
            }
        }
        .padding(22).frame(width: 730).tint(green)
    }
}

struct DiagnosticSheet: View {
    let check: MessageCheck
    let chooseDictionary: () -> Void
    @Environment(\.dismiss) private var dismiss
    private var report: DiagnosticReport { check.report }
    private var canImprove: Bool { report.candidates > 0 && !report.dictReady }

    var body: some View {
        VStack(alignment: .leading, spacing: 15) {
            Label(report.skipped > 0 ? tr("有 {0} 条正文暂时无法读取", report.skipped) : tr("已检查的消息正文均可读取"),
                  systemImage: report.skipped > 0 ? "exclamationmark.triangle" : "checkmark.circle")
                .font(.title2.bold())
            Text(tr("{0} · {1} 个聊天，共检查 {2} 条消息。未导出文件。", check.scope.title, check.selection.count, report.total))
                .foregroundStyle(.secondary)
            if !report.sourceWarning.isEmpty {
                Label(statusText(report.sourceWarning), systemImage: "exclamationmark.triangle.fill").foregroundStyle(.orange)
            }
            if report.skipped > 0 {
                Text(tr("仍可导出。读不出的正文会留下类型和原因，其他消息照常保存。"))
                if canImprove {
                    VStack(alignment: .leading, spacing: 6) {
                        Text(tr("部分消息需要微信的专用字典")).fontWeight(.semibold)
                        Text(tr("其中 {0} 条需要微信 5 号字典才能读出。你可以选择自己的字典文件或 iPhone 微信安装包（.ipa）导入。不会安装微信。没有这个文件也可以继续导出。", report.candidates))
                            .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(14).background(.background, in: RoundedRectangle(cornerRadius: 10))
                }
                ScrollView {
                    VStack(spacing: 7) {
                        ForEach(report.counts.keys.sorted(), id: \.self) { reason in
                            HStack(alignment: .firstTextBaseline) {
                                Text(statusText(reason))
                                Spacer()
                                Text(tr("{0} 条", report.counts[reason, default: 0])).monospacedDigit()
                            }
                        }
                    }
                }
                .frame(height: min(100, CGFloat(report.counts.count) * 26))
            }
            if report.dictReady && report.candidates > 0 {
                Label(tr("微信字典已还原 {0} 条消息。", report.recovered), systemImage: "book.closed")
            }
            Text(tr("这项检查只看已读到的消息正文。它无法判断聊天是否齐全，也不检查图片、视频、语音或附件有没有原件。"))
                .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            HStack {
                if canImprove {
                    Button(tr("导入微信消息字典…")) {
                        chooseDictionary()
                        dismiss()
                    }
                }
                Spacer()
                Button(tr("关闭检查结果")) { dismiss() }.keyboardShortcut(.defaultAction)
            }
        }
        .padding(24).frame(width: 550).tint(green)
    }
}
