import SwiftUI

struct PrivacyButton: View {
    let showDetails: () -> Void
    @State private var hovering = false

    var body: some View {
        Button(action: showDetails) {
            HStack(spacing: 12) {
                Image(systemName: "checkmark.shield.fill")
                    .font(.system(size: 26)).foregroundStyle(greenText)
                VStack(alignment: .leading, spacing: 4) {
                    Text(tr("全程离线，不上传聊天记录")).font(.headline)
                    Text(tr("无需登录，不会修改或删除原备份。"))
                        .font(.callout).foregroundStyle(.primary.opacity(0.78))
                }
                Spacer(minLength: 12)
                HStack(spacing: 5) {
                    Image(systemName: "info.circle").font(.title3)
                    Text(tr("隐私说明")).underline(hovering)
                }
                .font(.callout.weight(.medium)).foregroundStyle(greenText)
            }
            .padding(.vertical, 13).padding(.horizontal, 16)
            .frame(width: 420)
            .background(green.opacity(hovering ? 0.14 : 0.08), in: RoundedRectangle(cornerRadius: 12))
            .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(greenText.opacity(hovering ? 0.55 : 0.22)))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .onHover { hovering = $0 }
        .accessibilityLabel(tr("全程离线，不上传聊天记录，不修改原备份。隐私说明"))
        .accessibilityHint(tr("了解文件夹权限、如何断网使用，以及怎样保管导出的文件"))
        .help(tr("查看隐私说明，了解如何断网使用"))
    }
}

struct PrivacyDetails: View {
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            HStack {
                Text(tr("隐私说明")).font(.title2.bold())
                Spacer()
                Button(tr("关闭")) { dismiss() }.keyboardShortcut(.cancelAction)
            }
            detail("checkmark.shield.fill", tr("全程在这台 Mac 上处理"),
                   tr("本 App 不联网，也不会申请「本地网络」权限。查看、搜索、播放和导出都在本机完成，不上传备份或聊天记录，不收集使用统计。"))
            detail("folder", tr("为什么要点「允许」？"),
                   tr("查找备份时，点「允许」是为了读取本机的「Backup」文件夹。App 不会修改或删除原备份，也不会索要微信或 Apple 账户密码。"))
            detail("wifi.slash", tr("可以断网使用"),
                   tr("断开网络后，你仍可查看、搜索和导出本机备份。如果已有的网络管理工具支持按应用设置，也可以单独禁止「{0}」联网。", AppIdentity.name))
            detail("lock.open", tr("请妥善保管导出的文件"),
                   tr("导出的网页、文本和附件没有加密。建议保存在只有你能访问的本机文件夹里。iCloud 云盘和其他网盘可能会自动同步文件。"))
        }
        .padding(24).frame(width: 538)
    }

    private func detail(_ symbol: String, _ title: String, _ explanation: String) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: symbol)
                .font(.system(size: 17, weight: .medium)).foregroundStyle(greenText)
                .frame(width: 24, height: 20).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 5) {
                Text(title).font(.headline)
                Text(explanation).lineSpacing(3).foregroundStyle(.primary.opacity(0.82))
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .accessibilityElement(children: .combine)
    }
}
