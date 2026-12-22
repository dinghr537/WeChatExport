# WeChatExport

[简体中文](README.md) · [繁體中文](README.zh-Hant.md) · English

Export WeChat conversations from an iPhone backup as searchable offline web pages or plain text. Everything runs locally on your Mac. The app doesn't require a WeChat login or modify your backup.

- Requires an Apple silicon Mac running macOS 14 or later.
- Use an **unencrypted** iPhone backup made with Finder on your Mac. The app can't read directly from iCloud or WeChat for Mac. [How to prepare a backup](docs/guide.en.md#backup)

<a name="download"></a>
## Installation

Download [WeChatExport v1.0.0 (DMG)](https://github.com/dinghr537/WeChatExport/releases/download/v1.0.0/WeChatExport-1.0.0-2-arm64.dmg), open the disk image and drag the app to Applications. Once the copy finishes, double-click WeChatExport in Applications. No other software is required.

[Download the app as a ZIP](https://github.com/dinghr537/WeChatExport/releases/download/v1.0.0/WeChatExport-1.0.0-2-arm64.zip) · [Release notes and checksums](https://github.com/dinghr537/WeChatExport/releases/tag/v1.0.0) · [Build from source](BUILD.md)

<a name="first-launch"></a>
### If macOS blocks the first launch

This build uses an ad hoc signature and hasn't been notarized by Apple. If macOS says it can't verify the developer or check the app for malware, continue only if you trust the app and downloaded it from this project.

1. Dismiss the alert. Open Apple menu → **System Settings** → **Privacy & Security**.
2. Scroll down to **Security**, find WeChatExport and click **Open Anyway**.
3. Authenticate if prompted and click **Open**. Subsequent launches usually work normally.

The button is available for [about an hour](https://support.apple.com/guide/mac-help/open-a-mac-app-from-an-unknown-developer-mh40616/mac) after a launch attempt. Try opening the app again if the button is missing. Managed Macs may restrict this option.

**Stop if macOS says the app is damaged, will harm your computer or contains malware.** Keep macOS security protections enabled. [Apple’s guidance](https://support.apple.com/en-us/102445)

## Export chats

When you look for a backup, macOS may separately ask for permission to read the Backup folder. The app uses this access to read the local backup you select.

1. Click **Find iPhone Backups**. Choose a backup by device and date, then click **View Chats**.
2. Check the chats you want to save and click **Export Settings**.
3. Select an offline web page, TXT or both. Choose **Everything** to include photos, voice messages, videos and attachments.
4. Check the destination and click **Start Export**.

<a href="docs/screenshots/en/export.png"><img src="docs/screenshots/en/export.png" width="720" alt="Export Settings with the web page, TXT and all media selected"></a>

Each chat gets its own folder. For a batch web export, open `01 打开全部聊天记录.html` to search all chats. TXT-only exports don't include an overview page.

<a name="demo"></a>
## Try the offline reader

[Download the sample ZIP](https://github.com/dinghr537/WeChatExport/releases/download/v1.0.0/WeChatExport-1.0.0-demo.zip), extract the entire archive and open `01 打开全部聊天记录.html`. The chats are fictional. You don't need the app or a backup. If you already have the app, click **Preview a sample export** on the home screen.

Open **海边散步队** in the sample, click **Search Chat** and paste `路线` (“route”). The search finds both a message and an attachment named `周末路线.txt`. Click **Show in Chat** to see the surrounding messages.

<a href="docs/screenshots/en/search.png"><img src="docs/screenshots/en/search.png" width="720" alt="Searching for 路线 in a fictional chat finds one attachment and one message"></a>

## Notes

- The app can't recover photos or attachments missing from the backup.
- **Exports are unencrypted.** Choose a private folder that doesn't sync automatically. Copy the entire export folder when moving to another computer.
- Only use backups you have permission to read.

## Feedback

[Report a bug](https://github.com/dinghr537/WeChatExport/issues/new?template=01-bug.yml) · [Suggest a feature](https://github.com/dinghr537/WeChatExport/issues/new?template=02-feature.yml) · [Report a privacy or security issue](SECURITY.md#english)

Use fictional examples. Keep real chats, screenshots, backups and logs out of reports.

[User guide](docs/guide.en.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md#english) · [MIT license](LICENSE) · [Third-party materials](THIRD_PARTY_NOTICES.md)

WeChatExport is independent of Tencent and WeChat.
