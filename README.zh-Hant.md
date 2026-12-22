# 微信聊天匯出

[简体中文](README.md) · 繁體中文 · [English](README.en.md)

WeChatExport 可將 iPhone 備份中的微信聊天記錄匯出為可搜尋的離線網頁或 TXT 文字檔。全程在 Mac 上處理，無須登入微信，也不會更動原始備份。

- 需要配備 Apple 晶片且執行 macOS 14 或更新版本的 Mac。
- 需要用 Finder 製作的**未加密 iPhone 備份**。無法直接讀取 iCloud 或 Mac 版微信裡的聊天。[如何準備備份？](docs/guide.zh-Hant.md#backup)

<a name="download"></a>
## 安裝

下載 [WeChatExport v1.0.0（DMG）](https://github.com/dinghr537/WeChatExport/releases/download/v1.0.0/WeChatExport-1.0.0-2-arm64.dmg)，開啟後將「微信聊天匯出」拖到「應用程式」。拷貝完成後，從「應用程式」按兩下打開。無須另外安裝軟體。

[下載同一版本的 ZIP](https://github.com/dinghr537/WeChatExport/releases/download/v1.0.0/WeChatExport-1.0.0-2-arm64.zip) · [版本說明與 SHA-256 雜湊值](https://github.com/dinghr537/WeChatExport/releases/tag/v1.0.0) · [從原始碼建置](BUILD.md)

<a name="first-launch"></a>
### 第一次打開時被 macOS 阻擋？

這個版本使用本機臨時簽署，尚未經過 Apple 公證。如果只提示「無法驗證開發者」或「Apple 無法檢查是否含有惡意軟體」，請先確認安裝檔來自本專案且你信任它，再依下列步驟操作。

1. 關閉提示，開啟「蘋果」選單 →「系統設定」→「隱私權與安全性」。
2. 向下捲動到「安全性」，找到「微信聊天匯出」，按一下「強制打開」。
3. 依照系統提示驗證身分，再按「打開」。之後通常可以直接按兩下打開。

按鈕通常只在嘗試開啟後的[約一小時內](https://support.apple.com/zh-tw/guide/mac-help/mh40616/mac)出現。找不到時，先再按兩下 App。由機構管理的 Mac 可能沒有這個選項。

**如果系統明確提示 App 已損壞、會損害電腦或偵測到惡意軟體，請停止安裝。** 請勿關閉系統安全防護。[Apple 的安全開啟說明](https://support.apple.com/zh-tw/102445)

## 匯出聊天

尋找備份時，macOS 可能會另外詢問是否允許讀取「Backup」資料夾。這項權限只用於讀取你選取的本機備份。

1. 按「尋找本機 iPhone 備份」，依裝置名稱和日期選取備份，再按「查看聊天列表」。
2. 勾選要匯出的聊天，按「設定匯出內容和位置」。
3. 可同時選擇網頁和 TXT。若要一併儲存圖片、語音、影片和附件，請選「全部內容」。
4. 確認儲存位置，按「開始匯出」。

<a href="docs/screenshots/zh-Hant/export.png"><img src="docs/screenshots/zh-Hant/export.png" width="720" alt="匯出設定，示範中已選擇離線網頁、TXT 與全部媒體"></a>

每個聊天各有一個資料夾。批次匯出網頁時，開啟 `01 打开全部聊天记录.html` 即可搜尋所有聊天。只選 TXT 時不會產生總網頁。

<a name="demo"></a>
## 試用離線網頁

[下載示範 ZIP](https://github.com/dinghr537/WeChatExport/releases/download/v1.0.0/WeChatExport-1.0.0-demo.zip)，完整解壓縮後開啟 `01 打开全部聊天记录.html`。示範中的聊天都是虛構的，無須安裝 App 或準備備份。若已安裝 App，也可以在首頁按「預覽網頁版示例」。

開啟示範檔中的「海边散步队」，按「搜目前聊天」，輸入簡體中文 `路线`。結果會列出提到路線的訊息和 `周末路线.txt`。按「查看前後訊息」即可回到原文。

<a href="docs/screenshots/zh-Hant/search.png"><img src="docs/screenshots/zh-Hant/search.png" width="720" alt="在虛構群組搜尋路线，同時找到一個附件和一則訊息"></a>

## 注意事項

- 備份中沒有的原始圖片和附件，匯出時也無法復原。
- 匯出檔案**沒有加密**。請存放在私人且不會自動同步的位置。換電腦時請拷貝整個匯出資料夾。
- 只處理自己或已獲授權的備份。

## 意見回饋

[回報使用問題](https://github.com/dinghr537/WeChatExport/issues/new?template=01-bug.yml) · [提出功能建議](https://github.com/dinghr537/WeChatExport/issues/new?template=02-feature.yml) · [安全或隱私問題](SECURITY.md#traditional)

請用虛構範例說明問題，勿上傳聊天、截圖、備份或日誌。

[使用指南](docs/guide.zh-Hant.md) · [更新記錄](CHANGELOG.md) · [參與貢獻](CONTRIBUTING.md#traditional) · [MIT 授權](LICENSE) · [第三方說明](THIRD_PARTY_NOTICES.md)

本專案與微信、騰訊沒有隸屬或合作關係。
