# WeChatExport · 隐私与安全

[简体中文](#simplified) · [繁體中文](#traditional) · [English](#english) · [技术说明](#details)

<a name="simplified"></a>
## 如何安全反馈

**遇到聊天泄露、越权读取或原备份被修改等风险，请勿在 Issue 里写出细节。** 私有仓库的 Issue 也能被其他有读取权限的人看到。即使私下报告，也只用虚构内容描述问题。

- **安全或隐私漏洞**　进入该项目的 **Security → Advisories → Report a vulnerability**，确认页面显示私密报告后再提交。可参阅 [GitHub 私密报告指南](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately)。
- **找不到私密报告按钮**　私有仓库没有这个入口。请通过你与维护者已有的可信渠道联系。如果没有，可以只在 Issue 中询问如何私下联系，不要贴出细节或发送真实资料。
- **一般使用问题**　先用内置示例或演示 ZIP 尝试复现。[使用问题表单](https://github.com/dinghr537/WeChatExport/issues/new?template=01-bug.yml)只需填写版本、系统、操作步骤、期望和实际结果。遇到真实数据才能复现的情况，用「一张图片」「一个群」等泛称描述即可。
- **已经误贴资料**　尽快编辑或删除原内容，联系维护者和平台协助处理。如泄露了密码或访问凭据，请及时更换或撤销。公开内容可能已被缓存或转发。

请注明受影响的版本。当前测试目标是 v1.0.0 和随附的离线阅读器。旧网页不会随应用升级而自动变化，请注明生成网页的版本，无法确认时可填「未知」。

<a name="traditional"></a>
## 如何安全回報

**涉及隱私外洩、未經授權的讀取或原始備份變更時，請勿公開回報細節。** 即使私下通報也只用虛構範例。

1. 在專案的 **Security → Advisories → Report a vulnerability** 確認是私密表單。請提供受影響的版本、觸發條件、重現步驟和可能造成的影響。
2. 私有儲存庫沒有此按鈕，其他有讀取權限的人也能看到 Issue。請透過與維護者既有的可信管道聯絡，或只詢問如何私下聯絡。一般使用問題可用示範檔重現，再提交 Issue。
3. 請勿提供真實聊天、姓名、帳號、裝置識別碼、檔案路徑、截圖、備份、資料庫、字典或日誌。若已誤貼，請盡快移除並撤銷外洩的憑證。

App 離線讀取本機備份。匯出內容未加密，雲端硬碟可能自動同步檔案。請使用私人資料夾。現在的測試範圍為 v1.0.0 和內附的閱讀器，舊網頁不會自動更新。

<a name="english"></a>
## Reporting security and privacy issues

**Do not post a public issue for a privacy leak, unexpected access to data or changes to a backup.** Even a private report should use synthetic examples only.

1. On the project page, choose **Security → Advisories → Report a vulnerability**. Confirm the report is private. Include the version, conditions, reproducible steps and impact. See [GitHub’s instructions](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately).
2. Private repositories lack this button. Anyone with read access can see Issues. Use an established, trusted channel to contact the maintainer or simply ask how to reach them privately. For ordinary bugs, use the built-in sample and the bug report form.
3. Do not send real chats, names, identifiers, paths, screenshots, logs, keys, backups, databases, dictionaries or exports. If you shared sensitive information by mistake, remove it promptly, contact the maintainers and platform, and rotate exposed credentials.

The current test target is v1.0.0 and its bundled reader. Older web exports retain their own reader. Include the version that produced your page if known.

The app processes local backups offline. Exports are unencrypted, including chat names and media. Save them to a private folder outside cloud sync. The app and browser remember only their respective interface language choices. No backup contents, message searches or contact details are saved as preferences.

<a name="details"></a>
## 本机处理与数据边界

请仅用自己的数据或经授权的备份。程序不需要微信登录信息、Apple 账户密码或手机密码。备份和导出请放在仓库外部，避免同步到公共位置。网页中的附件仍可能来自其他人，请自行核实后再打开。

批量导出时，总网页和「汇总资料（请保留）」包含所选聊天的名称、账号和消息预览，子文件夹名也可能标明所属账号。若只需取出一个聊天，请单独复制对应的子文件夹，并先核对其中的内容。网页和文件并未加密。

单聊天导出的目录名会显示聊天名称和类型，媒体名称会显示消息时间，附件还可能包含原文件名。仅看文件列表也可能暴露私人信息。要单独分享文件时请另存副本，检查文件名和内容，不要改动导出文件夹里的原文件。「归档资料（请保留）」中的消息和图像同样属于明文数据。

点首页的「隐私说明」，或在 Mac 菜单栏的「帮助」中选择「隐私说明」，即可查看应用如何处理数据。打开说明不会查找备份。App 不主动联网，不申请「本地网络」权限，不上传聊天记录或收集使用统计。「允许读取 iPhone 备份」用来访问本机的备份文件夹。导出时系统还可能询问是否允许访问保存位置。

使用已经在 Mac 上的备份和本机保存位置时，可以断开网络再查看、搜索、播放和导出。如果你已使用能管理单个应用对外连接的工具，也可以阻止本应用联网。macOS 的[本地网络权限](https://support.apple.com/zh-hans/guide/mac-help/mchla4f49138/mac)管理局域网设备的访问，无法用它禁用所有互联网连接。

导出器和网页不会使用消息中的远程资源地址补图，也没有联网补图选项。头像按标识匹配，表情包按文件摘要匹配。无法本地匹配时保留占位。请注意，系统或第三方同步工具可能另行同步你选定的目录。

导出清单保存汇总数量与 SHA-256 校验值。网页索引还包含每次导出独立的随机值及各会话的来源摘要。请把清单和索引也视作私人数据。校验只读取文件并解析固定包装的 JSON，不执行导出网页的脚本。校验可发现复制损坏或意外改动，无法认证来源，也无法防止有人同时替换内容和清单。请只打开可信的本地网页与附件。

导出的网页、TXT 和附件均为明文。头像、群图标、表情包、TXT 和网页索引都可能透露身份。需要分享个别内容时，请另行制作并核对脱敏副本。不要只修改网页显示的姓名后就分享整个目录。

独立版的浏览与导出程序均从 App 自己的目录启动。内置 Python 只运行指定的后端入口，使用包内标准库，不从用户目录、当前工作目录或备份中导入模块。应用只查找包内的 Zstandard 动态库和受限的媒体转换程序。转换程序未启用网络协议，只用管道收发数据。HEIC 转换仍使用 macOS 自带的图像工具。安装时请保留整个 App，不要自行替换内部文件。

带字典的本地独立版只打包特定版本的公开 5 号压缩字典。构建工具按固定 SHA-256 校验字典和上游许可，字典原件和含字典的成品放在仓库外。禁止从个人应用缓存、备份或 IPA 收集发布资源。用户导入过的有效字典优先使用，缓存无效时使用内置字典，不会改写缓存。来源声明不能代替权利人的再分发授权。对外发布前需核实授权范围。

开发者首次准备依赖时可显式运行带 `--fetch` 的命令，下载并核对固定版本的源码包、公开字典资源和磁盘映像制作工具。该步骤只用于构建，应用不会联网安装依赖。临时签名不能验证发布者身份。请通过可信来源获取软件，切勿为安装应用关闭 Gatekeeper 或系统完整性保护。

应用启动时不会扫描访达备份。查找或选择备份时，列表里的设备名称和时间也属于私人信息。点「看记录」或「看图」会在本机显示当前聊天，请留意旁人和屏幕共享。返回首页会清除本次选择，不会删除保存好的文件。

直接浏览不会生成网页、TXT、图片副本或持久搜索索引。消息位置、搜索结果和缩略图缓存在当前聊天的内存里。关闭浏览窗口会结束读取进程。若数据库带 WAL 日志，仍需在私有临时目录内复制对应数据库和日志再读取，正常关闭后清理。只选择 DB 文件夹不会向上查找图片。搜索词和发言人条件通过本机管道传递，不写到命令行参数或日志中。

直接播放只读取所选聊天中能够匹配的本地语音或视频。播放器按需读取数据，语音转码在内存里完成，不在备份或下载目录生成音视频副本。系统播放器禁止引用媒体外部的资源。应用不使用消息中的网址，不启动网络服务，不使用麦克风。点播放后声音会从 Mac 当前的输出设备发出，请注意周围环境。

App 只把手动选择的界面语言保存在这台 Mac 的应用偏好中。离线阅读器只尝试在浏览器的本地存储中记录语言选项 `WeChatExport.readerLanguage`，取值为 `zh-Hans`、`zh-Hant` 或 `en`。恢复跟随系统会移除该选项。禁止本地存储也能使用阅读器，偏好可能仅在当前页面生效。内置示例使用不持久化的网页环境。

网页的搜索词和筛选条件只留在当前页面内存。群成员筛选用会话内的独立编号区分同名发言人，不为此新增原始微信号。应用对复制后的文件只做读取和核对，不会改名、修复或重写校验清单。

命令行 `backups` 可能包含设备文件夹编号，`index` 和 `list` 可能包含姓名、账号等信息，`preview` 含消息摘要，`browse` 可能含消息正文和图片，导出和维护结果可能含文件路径。不要把这些输出存入日志或贴到反馈中。

应用会比对加载列表时的来源文件信息，发现数据库或日志变化时提示重新读取。这项检查用于发现常见的变化，不能证明备份来源可信或内容完整。

### 不应提交的内容

- 真实备份、导出目录、消息分块、聊天截图、头像、表情包、联系人名称、微信号、设备标识或个人文件路径。
- 真实 XML、下载链接参数、访问凭据、图片密钥和数据库文件。
- IPA、专用字典、完整崩溃报告或未经脱敏的日志。

本项目的模拟测试使用独立的临时目录。提交前请逐项检查文件清单和实际改动，即使文件类型已经加入忽略列表也要核对。
