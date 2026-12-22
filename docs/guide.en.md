# WeChatExport user guide

[Home](../README.en.md) · [简体中文](guide.zh-Hans.md) · [繁體中文](guide.zh-Hant.md)

## Start with a sample

No phone is needed. Download the [demo ZIP](../README.en.md#demo), extract it and open `01 打开全部聊天记录.html`. If you already have the app, click **Preview a sample export** on the home screen.

Try searching for `蓝莓灯塔`. The sample messages are in Chinese, even when the controls are in English. Click a result to jump to the original conversation. Select **Photos** and use the arrow keys to browse. Some originals are deliberately absent in this example.

## Install and choose a language

Use an Apple silicon Mac running macOS 14 or later. Choose the [DMG or app ZIP](../README.en.md#download) and copy the whole app to Applications. The standalone build includes the reader, media tools and WeChat dictionary No. 5. It works offline.

If macOS cannot verify the developer, see [first-launch instructions](../README.en.md#first-launch). Stop if macOS reports damage or malware.

The globe on the home screen changes the app language. After opening a backup, use **Help → Language** in the Mac menu bar. macOS controls its own menus and file panels. The exported reader has a separate language menu in its sidebar, or at the top of the chat list on a narrow screen.

<a name="backup"></a>
## Find the right backup

The app reads an unencrypted local iPhone backup saved by Finder. It does not read directly from an iPhone, iCloud, WeChat for Mac or an encrypted backup. Only process backups that you own or are authorized to read.

1. Click **Find iPhone Backups**. If you see **Allow Access to iPhone Backups**, click **Allow** without opening a numbered subfolder. This gives the app access to the local backup folder.
2. Match the device name and backup date. To include a particular message, choose a backup made after it arrived. If several entries look alike, click **Show in Finder** to check their locations.
3. For an external drive, click **Choose Backup Folder** and select `Backup` or the device folder. To find the default folder manually, press ⇧⌘G in the file picker, paste `~/Library/Application Support/MobileSync/Backup/` and press Return.
4. Click **View Chats**. No files have been exported yet.

If you need a backup, see [Apple’s Finder instructions](https://support.apple.com/en-us/108796). Keep older backups you need and wait for Finder to show a new backup date. If local backup encryption is enabled, keep that protection. The app will never ask for your Apple Account, phone or WeChat password.

If you choose a standalone WeChat database folder, the app reads that folder only. To see original media, choose the full backup.

## Browse without exporting

| Goal | Action |
| --- | --- |
| Find a group or person | Search the chat list by name, note or WeChat ID. Sort by name, message count or last message. |
| Find a particular message | Click a name or **Read**, then press ⌘F. Separate keywords with spaces to require every word. |
| Find photos from one sender | Choose **Photos**, then **Group members** and **Date**. You can select several senders. Date ranges include both endpoints. |
| Locate a result in context | Choose **Show in Chat**. Press Esc to return to the previous results. |
| Compare photos | Click to enlarge, double-click to zoom, use ← and → to move and press Space or Esc to close. |
| Play voice or video | Click a voice message to play or pause, or click a video cover. In the video player, Space pauses and the arrow keys seek by five seconds. |

Keyword search reads text and file names. It does not transcribe audio or recognize text in photos. Original files may be absent, damaged or unsupported. A thumbnail or cover is not evidence that the original is available.

## Export

1. Select the checkboxes on the left. Switching accounts and filtering retain your previous selections. **Review Selection** includes hidden selections.
2. Open **Export Settings**. Choose an offline web page, TXT or both. **Everything** includes available media and attachments. The default includes text and message descriptions and tries to match local avatars and stickers for the web page.
3. Choose a private destination. The export is not encrypted. A cloud-synced folder may transfer its contents independently of the app.
4. Click **Start Export**. A new folder is created each time. **Stop Export** keeps finished files and a `未完成.partial` marker. Keep the original backup. Retrying creates a fresh folder.

The optional **Check message text** command checks readable text in the chosen scope. It doesn’t check original media or prove the backup is complete.

## Read, move or verify a copy

The on-disk names stay the same across interface languages. The date on the outer folder is the export date. Media filenames use message times.

| Name | Meaning |
| --- | --- |
| `01 打开全部聊天记录.html` | Open the overview and search across the selected chats. |
| `01 打开聊天记录.html` | Read one chat. |
| `文字记录.txt` | Part of the filename for a UTF-8 transcript. |
| `聊天文件` | Media and attachments, grouped by type. |
| `归档资料（请保留）` and `汇总资料（请保留）` | Reader data, previews, indexes and file checklists. Keep them in place. |

Move the entire outer folder to keep the overview working. To take one chat, copy its whole subfolder. Don’t rename files inside an export. Folder names and previews can reveal who participated.

To check a copy, choose **Help → Find exported chats → Check Copied Files** and select the complete copy. This compares files to the export checklist without rewriting anything. A successful check does not establish who created the files or whether the original backup contained every message.

## Troubleshooting

- **Some messages are missing.** Check the backup date and account. A backup can only contain what was present when it was made.
- **A database log (WAL) could not be read in full.** Recent messages may exist only in this log. Keep your backup and let Finder finish before trying again. If you copied the backup, copy the entire folder again.
- **A message needs a dictionary.** Open **Help → WeChat Message Dictionary**. The standalone edition includes dictionary No. 5. A verified, manually imported dictionary takes priority. For older exports, export again from the original backup.
- **A photo looks blurry.** The backup may only include a thumbnail. Missing originals cannot be fetched from the network.
- **A file is missing.** Check whether its media type was selected. Export again with the type enabled. You cannot open attachments directly in the app’s message preview.
- **Disk space is low.** The exporter stops before free space falls below about 10.9 GB. This is a safety margin, not space allocated in advance.

Please report problems using [fictional data only](../SECURITY.md#english).
