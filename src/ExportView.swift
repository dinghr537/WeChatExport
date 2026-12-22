import AppKit
import SwiftUI

private struct ArchiveHelpActions {
    let privacy: () -> Void
    let prepare: () -> Void
    let read: () -> Void
    let example: () -> Void
    let dictionary: () -> Void
}

private struct ArchiveHelpKey: FocusedValueKey {
    typealias Value = ArchiveHelpActions
}

private extension FocusedValues {
    var archiveHelp: ArchiveHelpActions? {
        get { self[ArchiveHelpKey.self] }
        set { self[ArchiveHelpKey.self] = newValue }
    }
}

struct ArchiveHelpCommands: Commands {
    @FocusedValue(\.archiveHelp) private var actions

    var body: some Commands {
        CommandGroup(replacing: .help) {
            Button(tr("怎么准备 iPhone 备份？")) { actions?.prepare() }
                .disabled(actions == nil)
            Button(tr("导出的聊天在哪？")) { actions?.read() }
                .disabled(actions == nil)
            Button(tr("预览网页版示例")) { actions?.example() }
                .disabled(actions == nil)
            Divider()
            Menu(tr("语言")) { LanguagePicker() }.disabled(actions == nil)
            Button(tr("隐私说明…")) { actions?.privacy() }
                .disabled(actions == nil)
            Button(tr("微信消息字典…")) { actions?.dictionary() }
                .disabled(actions == nil)
        }
    }
}

struct ExportView: View {
    @StateObject private var model = Model()
    #if WORKFLOW_TESTS
    init(testModel: Model) { _model = StateObject(wrappedValue: testModel) }
    #endif
    @State private var showingHelp = false
    @State private var showingPrivacy = false
    @State private var dictionaryHelp = false
    @State private var example = false
    @State private var guide = false
    @State private var readingHelp = false
    @State private var confirmHome = false
    @State private var followingSheet: (() -> Void)?
    @Environment(\.scenePhase) private var scenePhase

    // Finish the system sheet transition before presenting another picker.
    private func afterDismiss() {
        let action = followingSheet
        followingSheet = nil
        action?()
    }

    private var helpActions: ArchiveHelpActions? {
        guard !model.busy, !showingHelp, !showingPrivacy, !dictionaryHelp, !guide, !example, !readingHelp,
              model.messageCheck == nil, model.browser == nil, !model.reviewSelection, model.backupSearch == nil,
              !confirmHome, model.notice == nil else { return nil }
        return ArchiveHelpActions(privacy: { showingPrivacy = true }, prepare: { guide = true },
                                  read: { readingHelp = true }, example: { example = true },
                                  dictionary: { dictionaryHelp = true })
    }

    var body: some View {
        content
            .disabled(model.busy)
            .accessibilityHidden(model.busy)
            .overlay {
                if let activity = model.activity {
                    WorkingView(model: model, activity: activity)
                        .background(Color(nsColor: .windowBackgroundColor))
                }
            }
            .frame(minWidth: 790, minHeight: 540)
            .environment(\.locale, InterfaceSettings.shared.current.locale)
            .focusedSceneValue(\.archiveHelp, helpActions)
            .tint(green)
            .onChange(of: InterfaceSettings.shared.current) { _, _ in model.refreshLanguage() }
            .onChange(of: scenePhase) { _, phase in
                if phase == .active { model.refreshCapacity() }
            }
            .sheet(isPresented: $showingPrivacy) { PrivacyDetails() }
            .sheet(isPresented: $showingHelp, onDismiss: afterDismiss) {
                HelpSheet(model: model) { tool in
                    followingSheet = {
                        switch tool {
                        case .check(let scope): model.checkMessages(in: scope)
                        case .result(let check): model.messageCheck = check
                        case .dictionary: dictionaryHelp = true
                        case .example: example = true
                        case .guide: guide = true
                        case .files: readingHelp = true
                        }
                    }
                    showingHelp = false
                }
            }
            .sheet(isPresented: $guide, onDismiss: afterDismiss) {
                BackupGuide(back: { guide = false }, retry: {
                    followingSheet = { model.chooseSource() }
                    guide = false
                })
            }
            .sheet(isPresented: $readingHelp, onDismiss: afterDismiss) {
                ReadingHelp(downloads: {
                    followingSheet = { model.openFolder(Model.defaultOutput) }
                }, checkCopy: {
                    followingSheet = { model.chooseExportForVerification() }
                })
            }
            .sheet(isPresented: $dictionaryHelp, onDismiss: afterDismiss) {
                DictionaryHelp(model: model) { followingSheet = { model.chooseDictionary() } }
            }
            .sheet(item: $model.messageCheck, onDismiss: afterDismiss) { check in
                DiagnosticSheet(check: check) {
                    followingSheet = { model.chooseDictionary() }
                }
            }
            .sheet(isPresented: $model.reviewSelection) {
                SelectionReview(items: model.chosen, accounts: model.accounts.count > 1, apply: model.applyReview)
            }
            .sheet(item: $model.browser) { target in
                ChatBrowseView(target: target, owner: model)
            }
            .sheet(isPresented: $example) { ExampleView() }
            .sheet(item: $model.backupSearch, onDismiss: afterDismiss) { search in
                BackupPicker(search: search, switching: !model.selected.isEmpty) { action in
                    followingSheet = {
                        switch action {
                        case .use(let item): model.useBackup(item, from: search)
                        case .browse: model.browseForBackup()
                        case .refresh: model.findBackups(in: search.root, afterPanel: true)
                        case .findLocal: model.chooseSource()
                        }
                    }
                }
            }
            .alert(model.notice?.title ?? "", isPresented: Binding(
                get: { model.notice != nil }, set: { if !$0 { model.notice = nil } }), presenting: model.notice) { notice in
                if notice.canChooseBackup {
                    Button(tr("重新查找备份…"), action: model.chooseSource)
                    Button(tr("手动选择备份文件夹…")) { DispatchQueue.main.async { model.browseForBackup() } }
                }
                Button(tr("知道了"), role: .cancel) {}
            } message: { notice in Text(notice.message) }
            .alert(tr("返回首页？"), isPresented: $confirmHome) {
                Button(tr("取消"), role: .cancel) {}
                Button(tr("返回首页"), action: model.returnHome)
            } message: {
                Text(tr("将清除本次的聊天勾选和导出设置。原备份和保存好的文件不会改变。"))
            }
    }

    @ViewBuilder private var content: some View {
        if let source = model.source {
            VStack(spacing: 0) {
                sourceBar(source)
                Divider()
                ZStack {
                    // Keeping the same List alive preserves its exact viewport,
                    // including a partially visible row and multiple selections.
                    ChatSelection(model: model)
                        .id(model.sourceToken)
                        .opacity(model.step == .chats ? 1 : 0)
                        .disabled(model.step != .chats)
                        .allowsHitTesting(model.step == .chats)
                        .accessibilityElement(children: model.step == .chats ? .contain : .ignore)
                        .accessibilityHidden(model.step != .chats)
                    if model.step == .settings {
                        ExportOptionsView(model: model)
                    } else if model.step == .outcome, let outcome = model.outcome {
                        ExportOutcomeView(model: model, outcome: outcome)
                    }
                }
            }
        } else {
            welcome
        }
    }

    private var welcome: some View {
        VStack(spacing: 0) {
            Spacer()
            VStack(spacing: 13) {
                Image(systemName: "bubble.left.and.bubble.right.fill")
                    .font(.system(size: 52, weight: .medium)).foregroundStyle(green)
                    .padding(.bottom, 5).accessibilityHidden(true)
                Text(AppIdentity.name).font(.system(size: 26, weight: .semibold))
                Text(tr("把微信聊天记录导出为离线网页或 TXT 文本，也可直接搜消息、看图、听语音和看视频。"))
                    .foregroundStyle(.secondary)
                HStack(spacing: 5) {
                    Text(tr("需要这台 Mac 上的未加密 iPhone 备份。"))
                    Button(tr("怎么准备备份？")) { guide = true }.buttonStyle(.link)
                }
                .font(.callout).padding(.top, -5)
                PrivacyButton { showingPrivacy = true }
                    .padding(.top, 6)
                Button(action: model.chooseSource) {
                    Label(tr("查找本机 iPhone 备份…"), systemImage: "magnifyingglass").frame(minWidth: 182)
                }
                .controlSize(.large).buttonStyle(.borderedProminent)
                .keyboardShortcut("o", modifiers: .command)
                .padding(.top, 6)
                Text(tr("如果出现「允许读取 iPhone 备份」窗口，点「允许」即可查看备份列表。"))
                    .font(.callout).foregroundStyle(.secondary)
                HStack(spacing: 5) {
                    Text(tr("备份在其他位置？")).foregroundStyle(.secondary)
                    Button(tr("手动选择备份文件夹…")) { model.browseForBackup() }
                        .buttonStyle(.link)
                        .help(tr("可选择移动硬盘上的备份或单独保存的微信数据库文件夹。"))
                }
                .padding(.top, 10)
            }
            Spacer()
            HStack(spacing: 16) {
                Button(tr("预览网页版示例")) { example = true }.buttonStyle(.link)
                Divider().frame(height: 14)
                Button(tr("导出的聊天在哪？")) { readingHelp = true }.buttonStyle(.link)
            }
            .padding(.horizontal, 24).padding(.bottom, 20)
        }
        .frame(maxWidth: .infinity)
        .overlay(alignment: .topTrailing) {
            LanguageMenu().padding(.horizontal, 20).padding(.vertical, 16)
        }
    }

    private var heading: String {
        switch model.step {
        case .chats: return tr("聊天列表")
        case .settings: return tr("导出设置")
        case .outcome: return tr("导出结果")
        }
    }

    private func sourceBar(_ source: URL) -> some View {
        HStack(spacing: 14) {
            if model.step == .chats {
                Button {
                    if model.selected.isEmpty { model.returnHome() } else { confirmHome = true }
                } label: { Label(tr("首页"), systemImage: "house") }
                .help(tr("返回首页，清除本次选择"))
            } else {
                Button(action: model.goBack) {
                    Label(model.previousStep == .settings ? tr("返回导出设置") : tr("返回聊天列表"), systemImage: "chevron.left")
                }
                .help(model.previousStep == .settings ? tr("回到刚才的导出设置") : tr("保留勾选和筛选，回到原来的列表位置"))
            }
            VStack(alignment: .leading, spacing: 4) {
                Text(heading).font(.title3.weight(.semibold))
                ViewThatFits(in: .horizontal) {
                    Text(model.sourceLabel).fixedSize()
                    Text(model.briefSource).lineLimit(1).truncationMode(.middle)
                }
                .foregroundStyle(.secondary).font(.callout).help(model.sourceLabel + "\n" + source.path)
            }
            Spacer(minLength: 0)
            if model.step != .outcome && model.outcome != nil {
                Button(tr("上次导出结果"), action: model.showLastOutcome).buttonStyle(.link)
            }
            if model.step == .chats {
                Menu(tr("更换备份")) {
                    Button(tr("查找本机 iPhone 备份…"), action: model.chooseSource)
                        .keyboardShortcut("o", modifiers: .command)
                    Button(tr("手动选择备份文件夹…")) { model.browseForBackup() }
                    Divider()
                    Button(tr("重新读取当前备份")) { model.load(source) }
                        .keyboardShortcut("r", modifiers: .command)
                }
                .fixedSize()
            }
            Button(tr("帮助与检查…")) { showingHelp = true }
                .help(tr("查看备份和导出说明，或检查消息能否读出"))
                .fixedSize()
        }
        .padding(.horizontal, 20).padding(.vertical, 13)
    }
}

private enum HelpAction {
    case check(MessageScope)
    case result(MessageCheck)
    case dictionary, example, guide, files
}

private struct HelpSheet: View {
    @ObservedObject var model: Model
    let choose: (HelpAction) -> Void
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text(tr("帮助与检查")).font(.title2.bold())
                Spacer()
                Button(tr("关闭")) { dismiss() }.keyboardShortcut(.cancelAction)
            }
            HStack(spacing: 20) {
                Button(tr("怎么准备备份？")) { choose(.guide) }
                Button(tr("导出的聊天在哪？")) { choose(.files) }
                Button(tr("预览网页版示例")) { choose(.example) }
            }
            .buttonStyle(.link)
            if !model.checkScopes.isEmpty { checks }
            HStack(spacing: 10) {
                if let status = model.dictionary {
                    Image(systemName: status.ready ? "checkmark.circle" : "book.closed")
                        .foregroundStyle(status.ready ? green : Color.secondary)
                    Text(status.ready ? status.title : tr("需要微信消息字典？"))
                        .foregroundStyle(.secondary)
                    Spacer(minLength: 0)
                    Button(status.ready ? tr("来源与说明…") : tr("了解如何导入…")) { choose(.dictionary) }
                        .buttonStyle(.link)
                } else {
                    ProgressView().controlSize(.small)
                    Text(tr("正在检查消息字典…")).foregroundStyle(.secondary)
                }
            }
            .font(.callout)
        }
        .padding(22).frame(width: 610).tint(green)
        .task { if model.dictionary == nil { await model.refreshDictionary() } }
    }

    private var checkButtons: some View {
        ForEach(model.checkScopes) { scope in
            Button(scope.buttonTitle(model.checkTargets(in: scope).count)) { choose(.check(scope)) }
        }
    }

    private var checks: some View {
        VStack(alignment: .leading, spacing: 7) {
            HStack {
                Text(tr("检查消息能否读出")).font(.headline)
                Text(tr("可选")).foregroundStyle(.secondary)
                Spacer()
                if let check = model.lastCheck {
                    Button(tr("查看上次检查结果")) { choose(.result(check)) }.buttonStyle(.link)
                }
            }
            Text(tr("统计有多少条消息正文读不出，不查图片、语音等原件。不会开始导出，随时可以停止。"))
                .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            if model.hiddenCount > 0 {
                Text(tr("已勾选的聊天中有 {0} 个不在当前列表里。", model.hiddenCount)).font(.callout)
            }
            ViewThatFits(in: .horizontal) {
                HStack(spacing: 10) { checkButtons }.fixedSize()
                VStack(alignment: .leading, spacing: 8) { checkButtons }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(13).background(.background, in: RoundedRectangle(cornerRadius: 10))
        .padding(.bottom, 4)
    }
}

private struct DictionaryHelp: View {
    @ObservedObject var model: Model
    let pickFile: () -> Void
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Label(tr("微信消息字典"), systemImage: "book.closed").font(.title2.bold())
            Text(tr("部分微信消息需要配套的字典才能读出。它只在本机使用，不会上传聊天记录。"))
            if let status = model.dictionary {
                VStack(alignment: .leading, spacing: 6) {
                    Text(status.ready ? status.title : tr("尚未加载可用的 5 号字典")).fontWeight(.semibold)
                    if status.ready {
                        Text(tr("查看、搜索和导出时会自动使用，无需再安装或导入。"))
                        Text(status.isBundled
                             ? tr("内置的 5 号字典来自 Wepo 项目，原资源来自微信。完整来源和权利说明随应用提供。")
                             : tr("当前优先使用你之前在这台 Mac 上导入并通过校验的字典。"))
                            .foregroundStyle(.secondary)
                    } else {
                        Text(tr("仅在消息提示需要 5 号字典时，选择你已有的字典文件或 iPhone 微信安装包。应用只保存字典，不会安装微信。"))
                    }
                }
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(14).background(.background, in: RoundedRectangle(cornerRadius: 10))
            } else {
                ProgressView(tr("正在检查字典…")).controlSize(.small)
            }
            HStack {
                Button(tr("手动导入本机字典…")) { pickFile(); dismiss() }
                    .buttonStyle(.link).disabled(model.dictionary == nil || model.checkingDictionary)
                Spacer()
                Button(tr("关闭")) { dismiss() }.keyboardShortcut(.cancelAction)
            }
        }
        .padding(22).frame(width: 470).tint(green)
        .task { if model.dictionary == nil { await model.refreshDictionary() } }
    }
}

private struct WorkingView: View {
    @ObservedObject var model: Model
    let activity: Activity
    @State private var started = Date()

    var body: some View {
        VStack(spacing: 14) {
            ProgressView().controlSize(.large).padding(.bottom, 6)
            Text(model.control?.stopping == true ? model.progress : activity.title)
                .font(.title2.bold())
            if model.control?.stopping != true && model.progress != activity.title + "…" {
                Text(statusText(model.progress)).monospacedDigit().multilineTextAlignment(.center)
            }
            if activity == .diagnose {
                Text(tr("只检查消息正文，不会导出文件。停止检查不会改变聊天勾选。"))
                    .font(.callout).foregroundStyle(.secondary)
            } else if activity == .export {
                Text(tr("停止后会保留已完成的文件和聊天选择。再次导出会在新文件夹里从头开始。"))
                    .font(.callout).foregroundStyle(.secondary)
            } else if activity == .verify {
                Text(tr("只核对你选择的文件夹，不会更改任何文件。"))
                    .font(.callout).foregroundStyle(.secondary)
            }
            HStack(spacing: 5) {
                Text(tr("已用时"))
                Text(started, style: .timer).monospacedDigit()
            }
            .font(.callout).foregroundStyle(.secondary)
            if let control = model.control {
                Button(activity.stopLabel, action: model.stopTask)
                    .disabled(control.stopping).padding(.top, 8)
            }
        }
        .padding(24).frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

private struct ReadingHelp: View {
    let downloads: () -> Void
    let checkCopy: () -> Void
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 17) {
            Label(tr("找到已导出的聊天"), systemImage: "folder").font(.title2.bold())
            Text(tr("默认保存在访达的「下载」里。单个聊天按名字找，多个聊天按「微信聊天记录」和导出时间找。更改过保存位置的话，请到当时选择的文件夹里找。"))
                .fixedSize(horizontal: false, vertical: true)
            VStack(alignment: .leading, spacing: 12) {
                Label(tr("一次导出多个聊天，双击「01 打开全部聊天记录」。"), systemImage: "macwindow")
                Label(tr("只看一个聊天，打开它的文件夹，双击「01 打开聊天记录」。"), systemImage: "folder")
                Label(tr("只选了 TXT 时，双击「文字记录」文件即可阅读。"), systemImage: "doc.text")
            }
            .padding(15).frame(maxWidth: .infinity, alignment: .leading)
            .background(.background, in: RoundedRectangle(cornerRadius: 10))
            HStack(alignment: .firstTextBaseline, spacing: 14) {
                Text(tr("换电脑时请复制整个文件夹，可检查文件有没有遗漏。"))
                    .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                Button(tr("检查复制后的文件…")) { checkCopy(); dismiss() }
                    .buttonStyle(.link).fixedSize()
            }
            Text(tr("看到「未完成.partial」时，请保留原备份并重新导出。"))
                .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            HStack {
                Spacer()
                Button(tr("关闭")) { dismiss() }.keyboardShortcut(.cancelAction)
                Button(tr("打开下载文件夹")) { downloads(); dismiss() }.buttonStyle(.borderedProminent)
            }
        }
        .padding(24).frame(width: 520).tint(green)
    }
}
