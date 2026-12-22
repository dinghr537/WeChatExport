# 在 Mac 上构建微信聊天导出（WeChatExport） 1.0.0

**如果只想使用 App，请直接安装独立版。** 以下工具仅用于从源码构建、测试和制作安装包。独立版面向 Apple 芯片 Mac，部署目标为 macOS 14.0。

## 带字典的本地独立版

下面的命令会编译 v1.0.0（构建 2），运行完整测试，并生成 DMG、应用 ZIP、演示 ZIP 和校验值。首次准备时需要网络和下节列出的开发工具。最终用户无需安装这些工具。

```sh
bash runtime/release.sh --fetch
```

后续使用 `bash runtime/release.sh` 即可离线重建。默认输出为 `~/Downloads/WeChatExport-Local`，已有同名 App 时拒绝覆盖，可用 `WX_RELEASE_DIR` 指定新的仓库外目录。脚本不会上传、申请公证或发布任何文件。

- `runtime/dictionary.lock` 固定了公开的 5 号压缩字典和两份上游许可的版本与校验值。构建输入默认在 `~/Library/Caches/WeChatExport/PublicResources/v5`，也可用 `WX_PUBLIC_DICTIONARY_DIR` 指定仓库外的绝对路径。不要使用用户的应用缓存目录、备份或微信 IPA 作为构建输入。
- `runtime/dictionary.py` 只安装三个固定名称和指纹匹配的文件及来源说明。独立版将它们保存在 `Contents/Resources/ThirdParty/WeChatDictionary`，随 App 一起签名。运行时优先使用通过校验的个人导入字典，其次校验内置字典，其他字典编号继续给出提示。
- 真实字典不进入 Git。来源和许可边界见 [第三方资源说明](runtime/DictionaryNotice.md)。社区 MIT 标注不等于原权利人授予独立再分发许可。此版本仅在本地制作。公开分发前请确认权利范围。

构建完成后，在输出目录的 `WeChatExport-1.0.0-2-arm64/` 中可以找到下列文件。

| 文件 | 内容 |
| --- | --- |
| `WeChatExport-1.0.0-2-arm64.dmg` | 适用于 Apple 芯片 Mac 的安装镜像 |
| `WeChatExport-1.0.0-2-arm64.zip` | 同一个 App 的压缩包 |
| `WeChatExport-1.0.0-demo.zip` | 由构建时生成的虚构聊天制作的离线网页，不含 App、字典或备份 |
| `SHA256SUMS.txt` | 以上三个文件的 SHA-256 校验值 |

在上述目录中运行 `shasum -a 256 -c SHA256SUMS.txt` 可检查本地文件是否与清单一致。应用 ZIP 和演示 ZIP 由 `runtime/zip_artifact.py` 创建。脚本为非 ASCII 文件名保留 UTF-8 标志，并检查执行权限和文件校验值，避免跨平台解压时中文文件名变成乱码。演示包只取自通过签名验证的应用内置示例。打包后会重新解压，校验清单并逐文件比对。切勿使用个人备份或导出替代内置示例。独立阅读器在 HTML 文件里保留项目的 MIT 许可，应用内另有 `Contents/Resources/LICENSE` 及各组件自己的声明。

## 不含字典的开发构建

准备完整 Xcode 15 或更高版本、`/usr/bin/python3` 3.9 或更高版本。开发机要有支持 libx264 和 libmp3lame 的 FFmpeg，用来生成虚构的演示视频和音调。完整测试还需要 Node.js 18 或更高版本和支持训练 API 的本机 libzstd。使用 Homebrew 时可运行 `brew install ffmpeg zstd node`。已在 macOS 15.5 和 Xcode 16.1 验证。若 Xcode 安装在其他位置，请先设置 `DEVELOPER_DIR`。

在源码根目录运行以下命令。仅维护者首次准备依赖时需要联网。若前一次构建已经存在，请先把 `build/WeChatExport.app` 和要重新制作的同版本安装包目录分别移到新位置。脚本会拒绝覆盖。

```sh
bash runtime/prepare.sh --fetch
bash build.sh --test
codesign --verify --deep --strict build/WeChatExport.app
bash runtime/package.sh --fetch
```

- 第一行按 `runtime/sources.lock` 的固定 HTTPS 地址获取三个官方源码包，在解压前逐个核对 SHA-256。构建产物和源码缓存默认位于 `build/runtime-cache`。可设置 `WX_RUNTIME_CACHE` 为私有的绝对路径，`JOBS` 可以调节并行任务数。第三方源码和编译产物不进 Git。
- 平时只编译运行 `bash build.sh` 即可。签名后的主程序是 `build/WeChatExport.app`。应用内的 4 个示例聊天由随包程序生成并检查。开发源码仍可单独使用本机 Python 启动命令行工具。
- 最后一行在首次运行时另下载两个由 `runtime/packaging.lock` 锁定的纯 Python 工具包，制作访达窗口布局。它们仅用于构建，不安装到本机 Python 或分发应用。脚本创建 DMG、应用及演示 ZIP 和 `SHA256SUMS.txt`，放在 `build/WeChatExport-1.0.0-2-arm64/`。ZIP 会解压复核，DMG 会重新以只读方式挂载并检查布局、签名和内置归档，结束后自动推出。
- 如需从零离线构建，可预先把两个锁定文件列出的原始文件按原文件名放入缓存下的 `sources/` 和 `layout/`。正常编译、测试和打包时省去 `--fetch` 即可。缓存校验值与目录中的文件不符时，请将对应的缓存子目录移走后从已核验的原始包重建。
- 当前脚本使用本机临时签名，不包含 Developer ID 签名或 Apple 公证，不会上传应用或创建 GitHub 发行版。临时签名的完整性检查通过，不代表可通过互联网下载后的 Gatekeeper 检查。

开发构建仅用于测试。对外准备带字典版本时，请执行第一节的 `runtime/release.sh`，不要把两种构建混放。准备公开发布前参阅[本地发布核对表](docs/RELEASING.md)。

## 应用名称与兼容性

主程序为 `WeChatExport`。安装镜像与 ZIP 内的应用文件名为 `微信聊天导出.app`。构建会写入简体中文、繁体中文和英文的 `InfoPlist.strings`。系统应用名称随 macOS 显示为「微信聊天导出」「微信聊天匯出」或「WeChatExport」。应用内语言可在不重启的情况下单独切换。

原生界面通过 `src/Localization.swift` 从 App 自带的 `Interface.json` 读取短语。键是简体中文，值依次是繁体中文和英文。变量使用 `{0}`、`{1}` 等编号，英文单复数使用 `{0|message|messages}`。仅翻译程序生成的标签和受控的处理进度或错误，用户输入始终按原文显示。备份列表和聊天索引中的可选标记区分生成的名称和实际名称，消息中的可选发言人角色只用于显示。

阅读器的三语文案在 `src/index.html` 内联脚本的 `translations` 中，随每份网页独立保存。修改后更新脚本 CSP 的 SHA-256，运行 `/usr/bin/python3 -I -B src/test_localization.py` 和下方的两个 Node 测试。手动回归应在单聊天页和汇总页分别测试三种语言、原文搜索、日期、发言人、媒体和关闭存储权限的情况。

应用标识为 `local.offline.WeChatExport.LocalMedia`。用户手动导入的字典保存到 `~/Library/Application Support/WeChatExport/MsgDict-5.dict`，与构建用的公开字典分开存放。导出校验清单名为 `WeChatExport.json`，随聊天文件夹一起保存。

## 运行组件和回归

`runtime/engine.c` 将固定的后端入口与静态 CPython 解释器组合为 `WeChatEngine`。启动时仅加入包内的 `stdlib.zip`，禁用环境变量选取解释器、用户 site-packages 和字节码写回。应用从 `Contents/MacOS` 启动这个程序，不使用用户的 Python。命令行协议保持不变，例如在源码根目录可运行下面的命令。

```sh
build/WeChatExport.app/Contents/MacOS/WeChatEngine verify --folder build/WeChatExport.app/Contents/Resources/Example
```

Zstandard 动态库位于 `Contents/Frameworks`。内置的 `WeChatMedia` 是单独运行的 FFmpeg，仅启用管道、必要的编解码器和格式转换。直接浏览和导出都用它处理 AMR、Ogg 和 WXGF。WAV 预览与原件分开保存。HEIC 使用系统自带的 sips。上游许可、对应 FFmpeg 压缩源码及配置脚本均放在应用内的 `Contents/Resources/ThirdParty`，详见 [组件声明](runtime/NOTICE.md)。

`src/test_standalone.py` 会拷贝并移动实际打包的应用，以全新的主目录、不可用的 PATH 和受干扰的 Python 环境测试示例、合成压缩消息、搜索、播放、导出及校验。它还检查架构、动态链接路径、局域网权限声明和媒体转换器支持的协议。开发机的 FFmpeg 支持 libopus 和 libx265 时，额外生成 Ogg 和 WXGF 测试输入。发布前仍应在没有安装开发工具的另一台 Mac 上验证实际下载、授权和首次启动。

依赖准备好后，构建和测试均可离线完成。脚本用临时主目录隔离应用缓存，从源码编译 SwiftUI 界面与语音解码器，绘制图标，并在临时目录中生成完全虚构的示例。测试还会用合成音调、模拟消息和训练得到的测试字典验证导出。无需 iPhone、真实备份、微信安装包或账户。临时文件在脚本结束时自动清理。

头像与自定义表情包只从用户指定的本机备份中匹配。网页对微信内置表情使用系统 Emoji 近似显示。开发构建不包含真实字典。带字典的独立版在全新主目录中用虚构消息验证首次解码、已导入字典的优先级、缓存损坏后的回退和内置资源损坏时的拒绝行为。

完整测试会用打包后的导出器校验 App 内置示例。SwiftUI 入口与后端调用位于 `WeChatExport.swift`，界面分在 `BackupViews.swift`、`ChatSelection.swift`、`ExportOptions.swift`、`ExportView.swift`、`Privacy.swift` 和 `Localization.swift`。应用版本号为 1.0.0，构建号为 2。构建号与网页格式、校验清单版本互相独立。

直接浏览使用 `ChatBrowseView.swift`、`ArchiveBrowser.swift` 和包内的 `chat_browser.py`。每个窗口通过本机管道绑定一个会话和一份来源快照。标准输入首行是单个会话 ID 组成的 JSON 数组，收到就绪响应后，客户端逐条请求并等到完整响应后再发下一条。标准输出是分段发送的单个 JSON 对象，内含 `responses` 数组。关闭输入会停止读取和清理资源。没有本地网络服务或持久化搜索数据库。

`ChatPlayback.swift` 和 `PlaybackViews.swift` 使用系统 AVFoundation。浏览协议的 `poster` 只请求封面和可用状态，`media` 打开指定消息的语音或视频，`range` 每次最多读取 512 KiB，`release` 只关闭相应编号的流。只保留一条活动流。测试构建使用静音播放器，验证时钟前进、暂停、重播、实际解码的视频帧以及跳转。运行完整测试的 Mac 需要能访问系统媒体播放服务。单跑 Python 测试时，若未准备测试音调和 WeChatSilk，该项测试会跳过。

`--test` 还会在隔离环境编译和运行 `src/test_workflow.swift`，通过真实 Swift 模型调用本次构建的应用包内程序，走查备份选择、同名识别、预览、隐藏勾选、停止、重试和结果校验。测试仅使用虚构数据，不打开真实的系统文件选择窗口。长列表测试会将窗口从默认宽度缩到最小再恢复，核对表头使用的范围是否跟随实际列表宽度变化，并检查导出后能否回到原来的滚动位置。

单独验证备份状态、同路径来源替换、时间顺序、同名成员错配、系统通知过滤、清单损坏与中断保护时，可直接运行以下合成测试。

```sh
/usr/bin/python3 -I -B src/test_source.py
/usr/bin/python3 -I -B src/test_browser.py
/usr/bin/python3 -I -B src/test_integrity.py
/usr/bin/python3 -I -B src/test_export_safety.py
node src/test_jump.cjs
node src/test_visual.cjs
```

单跑 `test_browser.py` 会根据本机是否已生成合成媒体样本决定是否执行 Finder 图片测试。完整构建会生成样本并测试跨账号图片隔离、组合条件、翻页、全文、上下文、只读访问、停止和 WAL 清理。

直接浏览的手动回归使用合成备份。在聊天和图片列表里连续滚过分页位置，确认消息不重复、视图不跳动。对同时有高清图和缩略图的消息，列表应显示清晰版本。点图后用方向键切换，按空格收起、再按空格重新打开，点「查看前后消息」后按 Esc 应回到原筛选。在搜索框里输入带空格的中文关键词，检查光标移动和输入不触发翻页。

阅读器修改后还要打开 App 内的「预览网页版示例」，在聊天列表输入「蓝莓灯塔」，点「在消息中搜索」并点结果。核对原文高亮、上下文、日历首尾跳转、媒体类型筛选和缺失说明。在小窗口下检查按钮是否都能点到。两个 Node 测试不能代替 WebKit 实际渲染。

网页版保留 v2 的 600 条分块结构。来自群成员的消息可带仅在当前聊天内有效的 `member` 序号，0 表示发言人未能识别。无该字段的数据仍可浏览。用合成归档检查同名发言人、日期边界、跨页切图、返回筛选和语音播放。

## 发布版和维护脚本的边界

应用仅提供导出后的只读核对。在首页的「导出的聊天在哪？」中点「检查复制后的文件…」，选择复制后的文件夹。带校验清单的文件可以核对是否发生改动。这与导出前检查消息正文能否读出是两项独立操作。

`upgrade`、`repair`、`enhance` 和 `rename` 仅通过源码版 `src/wechat_txt.py` 提供。发布版不注册这些命令，也不打包 `repair_archive.py` 和 `enhance_archive.py`。完整构建会分别验证成品中没有这些入口，以及开发脚本对虚构样例的兼容性。

## 单聊天与多聊天目录

`export --layout auto` 按勾选的聊天数量决定目录形式。即使媒体筛选后只剩一个匹配的聊天，原先多选仍使用汇总目录。`--layout classic` 沿用旧结构和网页入口 `index.html`。应用使用默认设置。新旧网页都沿用 v2 数据协议，每块最多 600 条消息。

- `src/archive_names.py` 定义入口、文件名、去重和目录识别。单聊天入口为 `01 打开聊天记录.html`，索引在 `归档资料（请保留）/index.js`，带有 `layout: "single"`。版本 1 校验清单保存在归档资料中，覆盖所有文件及相对路径，排除清单自身、封存时的未完成标记和访达辅助文件。
- `src/archive_batch.py` 负责批量目录。每个聊天直接使用单聊天结构，独立封存。总入口为 `01 打开全部聊天记录.html`，`汇总资料（请保留）/index.js` 标记 `layout: "batch"` 和 `integrityVersion: 2`。每个聊天的 `folder` 只允许一个目录名。总网页在加载分块、头像和消息媒体时加上对应目录前缀。聊天内容和附件直接使用子文件夹中的原件。相同的单聊天阅读器在支持时通过文件克隆节省空间，其他卷采用独占新建。每个副本可单独移动。
- 汇总清单使用版本 2。它绑定总网页、总索引、统计、每个子文件夹的规范化名称和完整子清单。检查时必须逐一校验子清单覆盖的实际文件，重算汇总统计，并核对每个子索引和总索引。维护操作只枚举磁盘上的直接子目录，不按导入的脚本内容拼接读写路径。升级、引用修复和增强都在原目录旁生成副本。批量中的单个聊天若需单独维护，先复制到整份导出以外。
- 纯 TXT 导出不生成网页或 JS。汇总清单仍记录每个子目录与其校验清单的对应关系。每个完成的聊天会单独移除其未完成标记，外层标记要等整个导出成功后才移除。

`src/test_single_archive.py` 需要合成的 MediaDemo。它会验证跨账号同名、子文件夹独立复制、部分完成、缺失或改名、旧结构兼容和批量维护。完整测试还会在离屏窗口检查「返回聊天列表」保留列表位置。手动回归时请用 WebKit 测试总网页的跨聊天搜索和原文跳转，核对不同账号的同名聊天分别加载各自的图片和附件，单独拷出一个聊天后再验证一次。

## SILK 源码

`silk/sdk` 只包含 [pilk-nogil 0.4.3](https://pypi.org/project/pilk-nogil/0.4.3/) 源码包中 Skype SILK SDK 的 `interface` 和 `SKP_SILK_SRC` 下的 `SKP_*.c` 及 `SKP_*.h`。该源码包的 SHA-256 为 `1d68b75bd4c685850436958c5219151f49d0aceef8e10b89657095b68f34b245`。Skype Limited 的版权与再分发条款见 [LICENSE-SILK.txt](silk/LICENSE-SILK.txt)。构建脚本会将该声明复制到应用的资源目录中，发布二进制时请保留它。
