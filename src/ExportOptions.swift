import AppKit
import SwiftUI

@MainActor private func locationLabel(_ folder: URL) -> String {
    if folder.standardizedFileURL == Model.defaultOutput.standardizedFileURL { return tr("下载文件夹") }
    if folder.deletingLastPathComponent().standardizedFileURL == Model.defaultOutput.standardizedFileURL {
        return tr("下载文件夹  ›  ") + folder.lastPathComponent
    }
    return (folder.path as NSString).abbreviatingWithTildeInPath
}

struct ExportOptionsView: View {
    @ObservedObject var model: Model

    private func member<T: Hashable>(_ item: T, in items: Binding<Set<T>>) -> Binding<Bool> {
        Binding(get: { items.wrappedValue.contains(item) }, set: { enabled in
            if enabled { items.wrappedValue.insert(item) }
            else { items.wrappedValue.remove(item) }
        })
    }

    private var summary: String {
        let count = model.chosen.count
        let names = model.chosen.prefix(2).map(\.name).joined(separator: tr("、"))
        let others = count > 2 ? tr(" 等 {0} 个聊天", count) : ""
        return names + others
    }

    private var contentNote: String {
        let options = model.options
        if let problem = options.selectionProblem { return problem }
        if !options.parts.contains(.text) {
            return tr("只导出所勾选类型的消息。没有这些消息的聊天会跳过，其他文字也不会保存。")
        }
        if options.parts == [.text] {
            return tr("图片、语音、视频和附件只保留文字说明。想保存原文件，请勾选相应类型。")
        }
        return tr("未勾选的媒体只保留文字说明。勾选后，备份中找不到的文件也会留下提示。")
    }

    private var blocked: String? {
        if model.sourceChanged { return tr("备份已变动，请重新读取并核对聊天。") }
        if let problem = model.options.selectionProblem { return problem }
        if let status = model.destinationStatus, !status.canSave { return status.detail }
        return nil
    }

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    if let warning = model.sourceNotice {
                        Label(warning, systemImage: "exclamationmark.triangle.fill")
                            .font(.callout).foregroundStyle(.orange)
                    }
                    section(tr("已选聊天")) { selection }
                    Divider()
                    section(tr("文件格式")) { formats }
                    Divider()
                    section(tr("保存内容")) { contents }
                    Divider()
                    section(tr("保存位置")) { destination }
                }
                .frame(maxWidth: 780)
                .padding(.horizontal, 26).padding(.vertical, 22)
                .frame(maxWidth: .infinity)
            }
            .scrollBounceBehavior(.basedOnSize)
            Divider()
            HStack(spacing: 16) {
                Label(blocked ?? tr("文件未加密，能打开文件夹的人都能看。请保存到私人、不自动同步的位置。"),
                      systemImage: blocked == nil ? "lock.open" : "exclamationmark.triangle.fill")
                    .font(.callout).foregroundStyle(blocked == nil ? Color.secondary : Color.primary)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
                if model.sourceChanged, let source = model.source {
                    Button(tr("重新读取备份")) { model.load(source) }
                } else {
                    if model.destinationStatus?.canSave == false && model.options.valid {
                        Button(tr("更改保存位置…"), action: model.chooseOutput)
                    }
                    Button(action: model.export) {
                        Label(tr("开始导出"), systemImage: "square.and.arrow.down").frame(minWidth: 112)
                    }
                    .controlSize(.large).buttonStyle(.borderedProminent).disabled(!model.canExport)
                }
            }
            .padding(.horizontal, 22).padding(.vertical, 15)
        }
        .toggleStyle(.checkbox)
    }

    private func section<Content: View>(_ label: String, @ViewBuilder content: () -> Content) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 16) {
            Text(label).fontWeight(.semibold).frame(width: 76, alignment: .leading)
            VStack(alignment: .leading, spacing: 9, content: content)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    @ViewBuilder private var selection: some View {
        HStack {
            Text(summary).lineLimit(1).truncationMode(.middle).help(summary)
            Spacer()
            Button(tr("查看已选聊天…")) { model.reviewSelection = true }
                .help(tr("核对这次要导出的聊天，可以取消勾选"))
        }
        let count = model.selected.count
        let accounts = model.selectedAccounts > 1 ? tr("，涉及 {0} 个微信账号", model.selectedAccounts)
            : model.accounts.count > 1 ? "  ·  \(model.chosen.first?.account ?? "")" : ""
        Text(tr("共 {0} 个聊天，原有 {1} 条消息", count, model.chosenMessages) + accounts)
            .font(.callout).foregroundStyle(.secondary)
        if model.hiddenCount > 0 {
            Label(tr("有 {0} 个已勾选的聊天不在当前列表，仍会一起导出。", model.hiddenCount), systemImage: "eye.slash")
                .font(.callout).foregroundStyle(.orange)
        }
        if let check = model.selectedCheck, !model.sourceChanged {
            HStack(spacing: 15) {
                Button { model.messageCheck = check } label: {
                    if check.report.skipped > 0 {
                        Label(tr("有 {0} 条正文读不出，查看原因", check.report.skipped), systemImage: "exclamationmark.triangle")
                    } else {
                        Label(tr("已检查的消息正文均可读，查看结果"), systemImage: "checkmark.circle")
                    }
                }
                Button(tr("重新检查正文")) { model.checkMessages(in: .selected) }
            }
            .buttonStyle(.link).font(.callout)
        } else if !model.sourceChanged {
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                Button(tr("检查消息能否读出")) { model.checkMessages(in: .selected) }
                    .buttonStyle(.link).fixedSize()
                    .accessibilityHint(tr("可选，只读已勾选聊天的消息正文，不会开始导出"))
                Text(tr("可选。统计已勾选聊天中有多少条正文读不出，不查附件，也不会开始导出。"))
                    .foregroundStyle(.secondary).font(.callout).fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var formats: some View {
        HStack(alignment: .top, spacing: 28) {
            VStack(alignment: .leading, spacing: 4) {
                Toggle(tr("离线网页"), isOn: member(.html, in: $model.options.formats))
                Text(model.selected.count > 1 ? tr("每个聊天单独保存，另有总网页可一起搜索。") : tr("用浏览器搜索聊天、查看图片和播放语音。"))
                    .font(.callout).foregroundStyle(.secondary)
            }
            VStack(alignment: .leading, spacing: 4) {
                Toggle(tr("TXT 文本"), isOn: member(.txt, in: $model.options.formats))
                Text(model.selected.count > 1 ? tr("每个聊天的文字和文件都放在自己的文件夹。") : tr("每个聊天一份文本，媒体文件另存。"))
                    .font(.callout).foregroundStyle(.secondary)
            }
        }
    }

    @ViewBuilder private var contents: some View {
        HStack(spacing: 16) {
            Toggle(Part.text.label, isOn: member(.text, in: $model.options.parts))
            Toggle(tr("头像"), isOn: $model.options.avatars)
                .disabled(!model.options.formats.contains(.html))
                .help(tr("头像只显示在离线网页中。"))
            Toggle(tr("表情包"), isOn: $model.options.stickers)
            Spacer(minLength: 0)
        }
        HStack(spacing: 22) {
            ForEach(Part.allCases.filter { $0 != .text }, id: \.self) { part in
                Toggle(part.label, isOn: member(part, in: $model.options.parts))
            }
        }
        HStack(spacing: 14) {
            Text(tr("快速勾选")).foregroundStyle(.secondary)
            Button(tr("全部内容")) { model.options.selectAll() }.disabled(model.options.allSelected)
                .help(tr("勾选所有可用的内容类型，不改变文件格式和保存位置"))
            Button(tr("只选文字")) { model.options.textOnly() }
                .help(tr("保留消息文字和说明，取消所有图片、语音、视频和附件"))
            if model.options.formats.contains(.html) {
                Button(tr("文字、头像和表情包")) { model.options.restoreDefaultContent() }
                    .help(tr("恢复网页版的默认内容，不包含聊天图片、视频、语音或文件附件"))
            }
        }
        .buttonStyle(.link).font(.callout)
        Text(contentNote)
            .font(.callout).foregroundStyle(model.options.selectionProblem == nil ? Color.secondary : .orange)
            .fixedSize(horizontal: false, vertical: true)
        if model.databaseOnly {
            Label(tr("这里只读取所选数据库，图片、语音等只能保留消息说明。要保存原文件，请更换为完整备份。"), systemImage: "info.circle")
                .font(.callout).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
        } else if !model.options.formats.contains(.html) {
            Text(tr("头像仅用于离线网页。")).font(.callout).foregroundStyle(.secondary)
        }
    }

    @ViewBuilder private var destination: some View {
        HStack(spacing: 12) {
            Image(systemName: "folder.fill").foregroundStyle(.secondary).font(.title3)
            Text(locationLabel(model.output))
                .lineLimit(2).truncationMode(.middle).textSelection(.enabled).help(model.output.path)
            Spacer(minLength: 0)
            Button(tr("更改保存位置…"), action: model.chooseOutput).fixedSize()
        }
        if let status = model.destinationStatus {
            Text(status.detail)
                .font(.callout).foregroundStyle(status.canSave ? Color.secondary : .orange)
                .help(status.spaceHelp)
        } else {
            Text(tr("正在检查保存位置和可用空间…")).font(.callout).foregroundStyle(.secondary)
        }
        Text(tr("每次新建一个文件夹，不会覆盖上次的导出。")).font(.callout).foregroundStyle(.secondary)
    }
}

struct ExportOutcomeView: View {
    @ObservedObject var model: Model
    let outcome: ExportOutcome
    @State private var showDetails = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                switch outcome {
                case .saved(let result):
                    saved(result)
                case .stopped(let output):
                    incomplete(output: output, problem: nil)
                case .failed(let failure):
                    incomplete(output: failure.partialOutput, problem: failure.userMessage)
                }
            }
            .frame(maxWidth: 660, alignment: .leading)
            .padding(.vertical, 36).padding(.horizontal, 28)
            .frame(maxWidth: .infinity)
        }
        .scrollBounceBehavior(.basedOnSize)
    }

    private func headline(_ title: String, _ detail: String, symbol: String, color: Color) -> some View {
        HStack(alignment: .top, spacing: 15) {
            Image(systemName: symbol).font(.system(size: 36)).foregroundStyle(color)
            VStack(alignment: .leading, spacing: 6) {
                Text(title).font(.title.bold())
                Text(detail).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    @ViewBuilder private func saved(_ archive: ExportResult) -> some View {
        let attention = archive.needsAttention
        headline(archive.completionTitle,
                 archive.summaryText,
                 symbol: attention ? "exclamationmark.triangle.fill" : "checkmark.circle.fill",
                 color: attention ? .orange : green)
        location(archive.output, partial: false)
        HStack(spacing: 12) {
            if archive.html {
                Button(archive.batchLayout == true ? tr("打开全部聊天记录") : tr("打开离线网页")) {
                    model.showArchive(archive)
                }.buttonStyle(.borderedProminent)
                Button(tr("打开导出文件夹")) { model.openFolder(archive.folder) }
            } else {
                Button(archive.batchLayout == true ? tr("查看各个聊天文件夹") : tr("打开 TXT 所在文件夹")) {
                    model.openFolder(archive.folder)
                }.buttonStyle(.borderedProminent)
            }
        }
        .controlSize(.large)
        if attention {
            VStack(alignment: .leading, spacing: 9) {
                if !archive.sourceWarning.isEmpty {
                    caution(statusText(archive.sourceWarning))
                    Text(tr("请保留原备份，核对最近的聊天。如有缺失，请从完整的备份重新导出。"))
                        .font(.callout).foregroundStyle(.secondary)
                }
                if archive.unreadable > 0 {
                    caution(tr("{0} 条消息正文读不出，已保留消息类型和原因。", archive.unreadable))
                }
                if archive.dictionaryNeeded > 0 {
                    HStack {
                        if model.dictionary?.ready == true {
                            Text(tr("微信消息字典已就绪。重新导出才能更新这 {0} 条消息。", archive.dictionaryNeeded))
                            if model.previousStep == nil && !model.sourceChanged {
                                Button(tr("返回导出设置"), action: model.openSettings).buttonStyle(.link)
                            }
                        } else {
                            Text(tr("其中 {0} 条需要微信消息字典。导入后需重新导出。", archive.dictionaryNeeded))
                            Button(tr("导入微信消息字典…"), action: model.chooseDictionary).buttonStyle(.link)
                        }
                    }
                }
            }
            .fixedSize(horizontal: false, vertical: true)
        }
        if archive.skippedChats > 0 {
            Label(tr("另有 {0} 个聊天没有符合所选类型的消息，已跳过。", archive.skippedChats), systemImage: "info.circle")
                .font(.callout).foregroundStyle(.secondary)
        }
        ExportDetails(archive: archive, expanded: $showDetails)
        Divider()
        Text(archive.readingGuide + tr("换电脑时如需保留全部聊天，请复制最外层文件夹。请保留原始备份。"))
            .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        if model.previousStep == nil {
            HStack(alignment: .top, spacing: 28) {
                VStack(alignment: .leading, spacing: 4) {
                    Button(tr("重新选择聊天"), action: model.chooseOtherChats)
                    Text(tr("清空本次勾选和筛选，回到聊天列表。"))
                        .font(.callout).foregroundStyle(.secondary)
                }
                VStack(alignment: .leading, spacing: 4) {
                    Button(tr("修改导出设置"), action: model.openSettings)
                        .disabled(model.sourceChanged)
                    Text(tr("保留勾选，重新选择内容、格式或保存位置。"))
                        .font(.callout).foregroundStyle(.secondary)
                }
            }
            .buttonStyle(.link)
            .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func location(_ path: String, partial: Bool) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 14) {
            Label(locationLabel(URL(fileURLWithPath: path, isDirectory: true)), systemImage: "folder.fill")
                .textSelection(.enabled).lineLimit(3).truncationMode(.middle).help(path)
            Spacer(minLength: 0)
            Button(partial ? tr("在访达中找到未完成的文件夹") : tr("在访达中选中此文件夹")) {
                model.showInFinder([path])
            }
            .buttonStyle(.link).fixedSize()
            .help(tr("打开上一级目录，并选中这次导出的文件夹"))
        }
        .padding(14)
        .background(.background, in: RoundedRectangle(cornerRadius: 9))
    }

    private func caution(_ text: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 9) {
            Image(systemName: "exclamationmark.circle").foregroundStyle(.orange)
            Text(text).fixedSize(horizontal: false, vertical: true)
        }
    }

    @ViewBuilder private func incomplete(output: String?, problem: String?) -> some View {
        headline(problem == nil ? tr("已停止导出") : tr("导出未完成"),
                 problem ?? tr("已保留你的聊天选择和导出设置。"),
                 symbol: problem == nil ? "stop.circle" : "exclamationmark.triangle.fill",
                 color: problem == nil ? .secondary : .orange)
        if let output {
            location(output, partial: true)
            Text(tr("已写完的文件仍在原处。「未完成.partial」表示这次导出没有完成，请保留原备份。"))
                .fixedSize(horizontal: false, vertical: true)
        } else if problem == nil {
            Text(tr("尚未创建新的导出文件夹。"))
        }
        Text(tr("再次导出会在新文件夹里从头开始，不会覆盖已有文件。")).foregroundStyle(.secondary)
        if model.previousStep == nil {
            HStack {
                if model.sourceChanged, let source = model.source {
                    Button(tr("重新读取备份")) { model.load(source) }.buttonStyle(.borderedProminent)
                } else if !model.selected.isEmpty {
                    Button(tr("返回导出设置"), action: model.openSettings).buttonStyle(.borderedProminent)
                }
            }.controlSize(.large)
        }
    }
}

struct ExportDetails: View {
    let archive: ExportResult
    @Binding var expanded: Bool

    var body: some View {
        let notes = archive.exportDetails
        if !notes.isEmpty {
            VStack(alignment: .leading, spacing: 0) {
                Button {
                    expanded.toggle()
                } label: {
                    HStack(spacing: 8) {
                        Image(systemName: expanded ? "chevron.down" : "chevron.right")
                            .font(.caption.weight(.semibold)).frame(width: 12)
                        Text(expanded ? tr("收起导出说明") : tr("查看这次导出的详细说明"))
                            .fontWeight(.medium).fixedSize()
                        if !expanded && !archive.mediaSummary.isEmpty {
                            Text(archive.mediaSummary)
                                .foregroundStyle(.secondary).multilineTextAlignment(.leading)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        Spacer(minLength: 0)
                    }
                    .padding(.horizontal, 12).padding(.vertical, 10)
                    .frame(maxWidth: .infinity, minHeight: 36, alignment: .leading)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityValue(expanded ? tr("已展开") : tr("已收起"))
                .accessibilityHint(tr("点击整行可以展开或收起"))
                if expanded {
                    Text(notes.joined(separator: "\n"))
                        .foregroundStyle(.secondary).textSelection(.enabled).lineSpacing(4)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.leading, 32).padding(.trailing, 12).padding(.bottom, 12)
                }
            }
            .font(.callout)
            .background(.background, in: RoundedRectangle(cornerRadius: 9))
        } else if !archive.mediaSummary.isEmpty {
            Text(archive.mediaSummary).font(.callout).foregroundStyle(.secondary)
        }
    }
}
