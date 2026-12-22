# 参与 WeChatExport

[简体中文](#simplified) · [繁體中文](#traditional) · [English](#english)

<a name="simplified"></a>
## 简体中文

**提问题不需要交出聊天记录。** 一般问题请先用[虚构演示](README.md#demo)复现。说明在哪一步、使用哪个版本、期望和实际结果即可。安全或隐私风险请按[私密报告说明](SECURITY.md)处理。

欢迎改进文案、翻译、无障碍操作、离线阅读器和合成测试。一次改动尽量只解决一个问题。提交前请确认以下事项。

- 仅使用虚构数据。不要提交聊天记录、截图、日志、备份、字典原件、安装包、设备信息、个人路径或访问凭据。
- 保持原备份只读。App 与离线网页不接入网络、分析服务或远程资源。保持中途停止、重新导出和重名保护。
- 修改界面时核对三种语言和最小窗口。网页改动还要测试窄窗口、键盘、搜索、跳转和媒体。不要翻译真实消息或昵称。
- 对照[构建说明](BUILD.md)运行相关测试。说明测试环境、运行了哪些检查，以及还没验证的部分。
- 逐项检查暂存内容。第三方材料须说明来源和许可范围。请确认自己有权按本项目的 [MIT 许可](LICENSE)提交原创贡献。

<a name="traditional"></a>
## 繁體中文

一般問題請先用[虛構示範檔](README.zh-Hant.md#demo)重現。提供版本、操作步驟與結果即可。安全或隱私問題請使用[私密通報](SECURITY.md#traditional)。

- 單次變更聚焦一個問題。只使用合成資料，不附真實聊天、截圖、日誌、備份、字典、安裝檔、個人路徑或識別碼。
- 保持離線處理及原始備份唯讀。保留停止匯出與避免覆寫的保護。
- 測試三種語言與窄視窗。修改網頁時也要確認搜尋、鍵盤、跳轉和媒體功能。
- 請依[建置說明](BUILD.md)測試，在變更說明中列出環境、結果與尚未驗證的部分。提交前逐一核對檔案，註明第三方來源，確認有權按 [MIT](LICENSE) 提交原創內容。

<a name="english"></a>
## English

Use the [fictional demo](README.en.md#demo) for bug reports. Include the version, steps and expected and actual results. Follow the [private reporting instructions](SECURITY.md#english) for security or privacy risks.

- Keep each change focused. Use synthetic fixtures only. Never attach real messages, screenshots, logs, backups, dictionaries, installers, identifiers, private paths or credentials.
- Keep the app and reader offline and the original backup read-only. Preserve cancellation, safe retries and protection against overwriting existing exports.
- Test all three languages at the minimum window size. For reader changes, also check narrow layouts, keyboard interaction, search, navigation and media. Leave user text and names untouched.
- Follow the [build guide](BUILD.md) and report what was tested, the environment and any gaps. Inspect the staged files. Document the origin and terms of third-party material. Only contribute original work that you can share under the [MIT license](LICENSE).

## 本地检查 · 本機測試 · Local checks

无需真实备份。No real backup is required. From the project root with the [build prerequisites](BUILD.md) installed, run the relevant checks.

```sh
/usr/bin/python3 -I -B src/test_localization.py
node src/test_jump.cjs
node src/test_visual.cjs
git diff --check
git diff --cached --check
```

For changes to the exporter, packaging or multiple components, run `bash build.sh --test` with an unused output location and verify the app signature. The [release checklist](docs/RELEASING.md) covers the dictionary edition and demo.
