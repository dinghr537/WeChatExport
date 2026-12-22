# 微信聊天导出（WeChatExport）维护指南

## 项目与边界

这是一个面向普通用户的原生 macOS 应用。用户用自己有权处理的未加密 Finder 本地备份或独立微信数据库，制作可搬移、可检索、可长期阅读的离线 HTML 和 UTF-8 TXT。App 和新导出的离线网页均支持简体中文、繁體中文和英文，默认跟随系统或浏览器，语言可分别选择。当前版本为 v1.0.0，目标为 Apple Silicon 和 macOS 14 以上（含 14）。

新会话先阅读 `README.md`、`BUILD.md`、`SECURITY.md`，再检查 `git status --short --branch` 和相关测试。保留已有工作。未经维护者明确要求，不创建远程仓库、不推送、不公开发布。项目自有代码采用 MIT。带字典的本地独立版通过 `runtime/release.sh` 生成，字典来源和许可边界见 `runtime/DictionaryNotice.md`。

## 隐私与数据完整性

- 应用、导出器和阅读器全程离线。禁止登录、上传、遥测、广告、在线分析、自动更新检查、CDN 取图、联网补图选项、远程字体或脚本。依赖齐备后构建和测试也应能离线完成。
- 优先使用虚构消息和合成媒体。私有备份、归档、日志、IPA 和真实压缩字典始终放在仓库外。截图仅允许已审核的 6 张 README 示例图进入 Git，即 `docs/screenshots/` 下 `zh-Hans`、`zh-Hant`、`en` 各自的 `export.png` 和 `search.png`。这 6 张图只能使用虚构数据，更新时须逐张核对内容与元数据。其余截图始终放在仓库外。确需验证真实数据时，限定在授权的本地范围，优先输出汇总计数。不要在报告、异常、进度或测试样例中写入正文、联系人、设备标识、密钥、链接参数或个人路径。
- 导出的 TXT、会话名、目录名、网页数据与媒体都是明文。`index`、`list`、导出结果和归档维护命令的标准输出可能含身份或路径。不要把这些输出转存为日志。提交前逐项检查暂存文件和差异，不能仅靠 `.gitignore`。
- 不连接或修改手机。源数据库使用只读连接。存在 WAL 时，只将所需的主库和 WAL 复制到私有临时目录后再读取。不要在源目录执行建索引、修复、检查点或其他写操作。只选了 DB 目录就不扫描其上级目录。
- 每次导出创建独立私有目录，禁止覆盖、原地续写或写入备份。保留独占创建、防符号链接、文件名规范化和重名保护。后端为 10 GiB 加 128 MiB 留余量，并计入即将写入的字节。中断须保留已完成文件与 `未完成.partial`，成功封存后才移除标记。
- 引用修复和本地增强只产生独立副本。仅 `rename` 在用户明确选中旧格式目录后更改最外层名称，保持内容不变。严禁对真实备份或归档运行开发测试。
- 不要求用户关闭 SIP、Gatekeeper 或其他系统安全保护。按需选择文件和目录。只接受可信本机来源，缺失或有歧义的媒体用占位说明，拒绝跨账号、按昵称猜配或远程回退。

## 代码地图

| 入口 | 责任和约定 |
| --- | --- |
| `src/WeChatExport.swift` | SwiftUI 窗口、会话筛选、选项和进度。主线程更新状态，后台 `OfflineTool` 通过 `Process` 调用包内脚本。非持久化 WKWebView 仅预览虚构示例。 |
| `src/wechat_txt.py` | CLI、备份识别、只读 SQLite、跨库会话归并、诊断、导出和媒体转换。按账号和会话分隔数据。保持已有 CLI 参数和 Swift 解码字段兼容。 |
| `src/message_dictionary.py` | 本机 libzstd、帧大小限制、5 号字典导入、指纹校验与缓存。只读指定资源，不运行 IPA。缓存为 `~/Library/Application Support/WeChatExport/MsgDict-5.dict`，不得打包。 |
| `src/quote_text.py` | 将引用及嵌套引用转换为安全可读文本或类型占位。保持普通文字里用户输入的代码原样。 |
| `src/local_assets.py`、`src/local_images.py` | 按账号和标识匹配头像，按实际内容摘要匹配表情。限制图片大小、尺寸和 ZIP 读取量。 |
| `src/archive_names.py`、`src/repair_archive.py`、`src/enhance_archive.py` | 文件名安全、旧归档检查、防覆盖改名、引用修复和本地增强。维护工具按固定包装解析 JSON，绝不执行选中归档的 JS。 |
| `src/archive_integrity.py` | `verify` 只读校验，校验清单、会话来源摘要、旧版结构和媒体引用检查。清单在移除未完成标记或发布副本到本地目录前生成。 |
| `src/Localization.swift`、`src/Interface.json` | App 界面语言、数量格式和本机处理提示。仅翻译界面文案，聊天原文、昵称和原文件名保持不变。 |
| `src/index.html` | 原生 HTML、CSS 和 JavaScript 阅读器。通过 `file:` 打开，按块加载、搜索、跳转和播放媒体。三种界面语言随网页内嵌，应用与网页分开记住语言选项。 |
| `silk/`、`src/icon.swift`、`build.sh` | 解码器及第三方 SDK、图标、App 装配、临时签名和测试。保留 `silk/LICENSE-SILK.txt` 与来源说明。 |

GUI 通过 `Process` 启动包内的 `Contents/MacOS/WeChatEngine`，由它加载包内的隔离 Python 环境。系统 Python 用于构建和源码测试。选择的会话 ID 以 JSON 数组从标准输入传递。GUI 使用的命令在标准输出返回单个 JSON，标准错误只用于脱敏进度。`list` 是面向本地终端的例外。修改协议时同时检查 Swift 的 Decodable 类型、Python 返回值和 CLI 回归测试。新增运行模块时更新 `build.sh` 内的 `app_files`，从同目录加载模块，避免从工作目录或备份导入代码。

App 版本 1.0.0 与归档格式版本 2 独立。默认导出使用 `01 打开聊天记录.html` 或 `01 打开全部聊天记录.html`，校验清单和相对路径约定见 `BUILD.md`。经典结构的网页入口为 `index.html`，索引为 `data/index.js` 的 `window.WXIndex`，每块最多 600 条，位于 `data/<会话ID>/<序号>.js` 并调用 `window.WXChunk`。媒体在 `media/` 下。修改分块、排序、字段或格式要兼顾旧阅读器、校验、修复与增强。不要直接拼接聊天内容为 HTML。修改内联脚本时同步更新 CSP 的脚本 SHA-256，并运行两个 Node 测试。

导出校验清单名为 `WeChatExport.json`。单个聊天和经典结构使用清单版本 1，批量总目录使用清单版本 2。校验值覆盖统计、规范化的相对文件名、长度和内容，排除清单自身、封存中的根标记及 Finder 辅助文件。新网页用 `integrityVersion` 防止清单丢失时降级到旧版检查。校验无法证明来源可信，严禁原地重新生成清单来掩盖损坏。

## 构建与回归

按 `BUILD.md` 准备完整 Xcode 15+、`/usr/bin/python3` 3.9+、带 libx264 和 libmp3lame 的 FFmpeg、本机 libzstd（测试需要训练 API）和 Node.js 18+。若 Xcode 未安装在默认位置，可指定 `DEVELOPER_DIR`。首次准备构建依赖时按照 `BUILD.md` 操作。依赖齐备后可在仓库根目录运行以下命令。

```sh
bash build.sh --test
codesign --verify --deep --strict build/WeChatExport.app
```

- 仅编译运行 `bash build.sh`，也会生成合成示例。脚本使用独立临时 HOME，输出 `build/WeChatExport.app`。已有同名 App 时会拒绝覆盖，重建前把旧构建移到一个新的本地位置。不要批量清空构建目录。应用使用本机临时签名，尚未公证，内置运行环境、libzstd 和媒体转换工具。
- `test_media.py`、`src/verification.py`、`validate_export.py` 和 `extra_test.py` 验证合成备份、媒体、SILK、会话隔离、跨库排序、WAL 和源文件不变。`src/test_export_safety.py` 检查写入余量、中断、保留旧结果、重试和进度隐私。
- `src/test_dictionary.py` 使用训练出的测试字典。保留错误字典拒绝、缓存重验和解码上限。`src/test_quotes.py` 覆盖嵌套引用、普通文字、元数据隔离与修复副本。命名、图片、旧归档增强分别由 `test_archive_names.py`、`test_local_images.py`、`test_enhance.py` 覆盖。
- 可单跑 `/usr/bin/python3 -I -B src/test_localization.py`、`/usr/bin/python3 -I -B src/test_export_safety.py`、`node src/test_jump.cjs` 和 `node src/test_visual.cjs`。阅读器改动另用内置示例在 WebKit 打开，搜索「蓝莓灯塔」并验证高亮跳转。Node 模拟 DOM 无法覆盖实际浏览器行为。
- 小步提交，先用合成数据固定问题再改实现。优先保留已验证的导出行为。涉及打包、数据格式或跨模块修改时跑完整测试并说明环境、结果和未验证范围。避免无关改写 SDK 或整文件格式化。

## 兼容性回归与后续工作

运行 `/usr/bin/python3 -I -B src/test_integrity.py` 检查以下行为。

1. 诊断与结果页分别展示来源缺失、解码失败和媒体缺失。已读取的消息可解码不能证明整个备份完整。
2. 系统通知仅保留安全可读字段，未知 XML 使用占位。用户输入的普通文本仍原样保留。
3. 增强时核对新网页的会话来源摘要。旧版逐条比对可用字段，无可靠成员标识或表情摘要时跳过相应补图并提示。
4. 清单损坏、分块错误、媒体缺失、符号链接和未完成标记不得通过校验。老网页仅检查结构，旧版纯 TXT 无法追溯校验。

后续用合成数据测量大规模搜索内存、校验耗时与交互，再决定索引或分页策略。增量导出前需单独设计消息身份、去重与变更处理。
