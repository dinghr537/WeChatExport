import Foundation
import Observation
import SwiftUI

enum InterfaceLanguage: String, CaseIterable {
    case system, simplified = "zh-Hans", traditional = "zh-Hant", english = "en"

    static func preferred(_ languages: [String]) -> Self {
        for value in languages {
            let parts = value.lowercased().replacingOccurrences(of: "_", with: "-").split(separator: "-")
            if parts.first == "en" { return .english }
            guard parts.first == "zh" || parts.first == "yue" else { continue }
            if parts.contains("hans") { return .simplified }
            if parts.contains("hant") || parts.first == "yue" || parts.contains(where: { ["tw","hk","mo"].contains($0) }) {
                return .traditional
            }
            return .simplified
        }
        return .english
    }

    var title: String {
        switch self {
        case .system: return tr("跟随系统")
        case .simplified: return "简体中文"
        case .traditional: return "繁體中文"
        case .english: return "English"
        }
    }

    var locale: Locale {
        switch self {
        case .simplified: return Locale(identifier: "zh_CN")
        case .traditional: return Locale(identifier: "zh_TW")
        case .english: return Locale(identifier: "en_US")
        case .system: return .autoupdatingCurrent
        }
    }
}

// Views observe only the language. Switching does not recreate a window, the
// chat list, its filters or the selected backup. Workers may also read strings.
final class InterfaceSettings: Observable {
    static let shared = InterfaceSettings()
    static let preference = "interfaceLanguage"
    private let lock = NSLock()
    private let changes = ObservationRegistrar()
    private var choice: InterfaceLanguage
    private let automatic: InterfaceLanguage

    private init() {
        automatic = InterfaceLanguage.preferred(Locale.preferredLanguages)
        #if WORKFLOW_TESTS
        choice = InterfaceLanguage(rawValue: ProcessInfo.processInfo.environment["WX_TEST_LANGUAGE"] ?? "") ?? .simplified
        #else
        choice = InterfaceLanguage(rawValue: UserDefaults.standard.string(forKey: Self.preference) ?? "") ?? .system
        #endif
    }

    var selection: InterfaceLanguage {
        get {
            changes.access(self, keyPath: \.selection)
            return lock.withLock { choice }
        }
        set {
            guard newValue != selection else { return }
            changes.withMutation(of: self, keyPath: \.selection) {
                lock.withLock { choice = newValue }
                #if !WORKFLOW_TESTS
                if newValue == .system { UserDefaults.standard.removeObject(forKey: Self.preference) }
                else { UserDefaults.standard.set(newValue.rawValue, forKey: Self.preference) }
                #endif
            }
        }
    }

    var current: InterfaceLanguage {
        let language = selection
        return language == .system ? automatic : language
    }
}

private enum InterfaceStrings {
    // Keys are the Simplified Chinese UI phrases. The other two columns are
    // Traditional Chinese and English. User data is never a lookup key.
    static let phrases: [String: [String]] = {
        #if WORKFLOW_TESTS
        let app = ProcessInfo.processInfo.environment["WX_TEST_APP"] ?? ""
        let url = URL(fileURLWithPath: app).appendingPathComponent("Contents/Resources/Interface.json")
        #else
        guard let url = Bundle.main.url(forResource: "Interface", withExtension: "json") else { return [:] }
        #endif
        guard let data = try? Data(contentsOf: url) else { return [:] }
        return (try? JSONDecoder().decode([String: [String]].self, from: data)) ?? [:]
    }()
    static let slot = try! NSRegularExpression(pattern: #"\{(\d+)(?:\|([^|{}]*)\|([^|{}]*))?\}"#)
    static let number = try! NSRegularExpression(pattern: #"[0-9]+(?:[.,][0-9]+)*"#)

    static func render(_ key: String, _ args: [String], _ language: InterfaceLanguage) -> String {
        let format: String
        if language != .simplified, let pair = phrases[key], pair.count == 2 {
            format = pair[language == .english ? 1 : 0]
        } else { format = key }
        guard !args.isEmpty else { return format }
        // Substitute in a single pass. Braces, percent signs, etc. in a name
        // or path are always literal, even if they resemble another slot.
        let source = format as NSString
        let result = NSMutableString(string: format)
        for match in slot.matches(in: format, range: NSRange(location: 0, length: source.length)).reversed() {
            guard let i = Int(source.substring(with: match.range(at: 1))), args.indices.contains(i) else { continue }
            let value = args[i]
            let part = match.range(at: 2).location == NSNotFound ? value :
                source.substring(with: match.range(at: value == "1" ? 2 : 3))
            result.replaceCharacters(in: match.range, with: part)
        }
        return result as String
    }

    // The offline worker emits fixed, path-free status and error strings.
    // Match whole phrases, with numeric fields for progress and counts.
    static func statusPhrase(_ value: String, _ language: InterfaceLanguage) -> String? {
        if phrases[value] != nil { return render(value, [], language) }
        let source = value as NSString
        let numbers = number.matches(in: value, range: NSRange(location: 0, length: source.length))
        guard !numbers.isEmpty, numbers.count <= 6 else { return nil }
        let key = NSMutableString(string: value)
        for (i, match) in numbers.enumerated().reversed() {
            key.replaceCharacters(in: match.range, with: "{\(i)}")
        }
        guard phrases[key as String] != nil else { return nil }
        return render(key as String, numbers.map { source.substring(with: $0.range) }, language)
    }
}

func tr(_ key: String, _ values: Any...) -> String {
    InterfaceStrings.render(key, values.map { String(describing: $0) }, InterfaceSettings.shared.current)
}

// Only for app-generated progress, errors and diagnostic counts, never chat
// bodies, names, search terms, filenames or a user's clipboard.
func statusText(_ message: String) -> String {
    let language = InterfaceSettings.shared.current
    guard language != .simplified, !message.isEmpty else { return message }
    func phrase(_ s: String) -> String? { InterfaceStrings.statusPhrase(s, language) }
    if let text = phrase(message) { return text }
    let join = language == .english ? " " : ""
    func part(_ s: String) -> String {
        if let text = phrase(s) { return text }
        if s.hasPrefix("来源可能不完整，") {
            let list = s.dropFirst("来源可能不完整，".count).dropLast().components(separatedBy: "、")
            return tr("来源可能不完整，") + list.map { phrase($0) ?? $0 }.joined(separator: tr("、")) + tr("。")
        }
        if s.contains(" · ") {
            return s.components(separatedBy: " · ").map { phrase($0) ?? $0 }.joined(separator: " · ")
        }
        if s.hasSuffix(" 条") {
            return s.components(separatedBy: "、").map { item in
                guard let space = item.dropLast(2).lastIndex(of: " ") else { return item }
                let reason = String(item[..<space])
                let count = String(item[item.index(after: space)...])
                return (phrase(reason) ?? reason) + " " + (phrase(count) ?? count)
            }.joined(separator: tr("、"))
        }
        return s
    }
    let sentences = message.components(separatedBy: "。")
    return sentences.enumerated().compactMap { i, fragment in
        fragment.isEmpty ? nil : part(fragment + (i < sentences.count - 1 ? "。" : ""))
    }.joined(separator: join)
}

struct LanguagePicker: View {
    var body: some View {
        @Bindable var settings = InterfaceSettings.shared
        Picker(tr("界面语言"), selection: $settings.selection) {
            ForEach(InterfaceLanguage.allCases, id: \.self) { item in
                Text(verbatim: item.title).tag(item)
            }
        }
        .pickerStyle(.inline)
    }
}

struct LanguageMenu: View {
    var body: some View {
        Menu {
            LanguagePicker()
        } label: {
            HStack(spacing: 5) {
                Image(systemName: "globe")
                Text(verbatim: InterfaceSettings.shared.current.title)
            }
        }
        .menuStyle(.borderlessButton)
        .fixedSize()
        .accessibilityLabel(tr("界面语言"))
        .accessibilityValue(InterfaceSettings.shared.current.title)
        .help(tr("界面语言"))
    }
}
