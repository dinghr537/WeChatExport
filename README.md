# 微信聊天导出

简体中文 · [繁體中文](README.zh-Hant.md) · [English](README.en.md)

WeChatExport 可以把 iPhone 备份里的微信聊天记录导出为可搜索的离线网页或 TXT 文本。整个过程在 Mac 上完成，不需要登录微信，也不会修改原备份。

- 适用于 Apple 芯片的 Mac，要求 macOS 14 或更高版本。
- 需要用访达（Finder）制作的**未加密 iPhone 备份**。无法直接读取 iCloud 或 Mac 版微信里的聊天。[怎么准备备份？](docs/guide.zh-Hans.md#backup)

<a name="download"></a>
## 安装

下载 [WeChatExport v1.0.0（DMG）](https://github.com/dinghr537/WeChatExport/releases/download/v1.0.0/WeChatExport-1.0.0-2-arm64.dmg)，打开后把「微信聊天导出」拖到「应用程序」。复制完成后，从「应用程序」双击打开。无需另装其他软件。

[下载同一版本的 ZIP](https://github.com/dinghr537/WeChatExport/releases/download/v1.0.0/WeChatExport-1.0.0-2-arm64.zip) · [版本说明和校验值](https://github.com/dinghr537/WeChatExport/releases/tag/v1.0.0) · [从源码构建](BUILD.md)

<a name="first-launch"></a>
### 第一次打开被 macOS 拦住了？

当前版本使用本机临时签名，未经 Apple 公证。如果只提示「无法验证开发者」或「Apple 无法检查是否含有恶意软件」，请先确认安装包来自本项目且你信任它，再按以下步骤操作。

1. 关闭提示，打开苹果菜单 →「系统设置」→「隐私与安全性」。
2. 向下滚动到「安全性」，找到「微信聊天导出」，点「仍要打开」。
3. 按系统提示验证身份，再点「打开」。以后通常可以直接双击。

按钮通常只在尝试打开后的[约一小时内](https://support.apple.com/zh-cn/guide/mac-help/mh40616/mac)出现。找不到时，先再双击一次 App。受管理的 Mac 可能没有这个选项。

**如果系统明确提示 App 已损坏、会损害电脑或检测到恶意软件，请停止安装。** 不要关闭系统安全保护。[Apple 的安全打开说明](https://support.apple.com/zh-cn/102445)

## 导出聊天

查找备份时，macOS 还可能请你允许读取「Backup」文件夹。这一步只用于读取你选定的本机备份。

1. 点「查找本机 iPhone 备份」，按设备名和日期选好备份，再点「查看聊天列表」。
2. 勾选要导出的聊天，点「设置导出内容和位置」。
3. 网页和 TXT 可以同时选。需要图片、语音、视频和附件时，点「全部内容」。
4. 确认保存位置，点「开始导出」。

<a href="docs/screenshots/zh-Hans/export.png"><img src="docs/screenshots/zh-Hans/export.png" width="720" alt="导出设置，示例中同时选择了离线网页、TXT 和全部媒体"></a>

每个聊天都有独立的文件夹。批量导出网页时，打开 `01 打开全部聊天记录.html` 就能跨聊天搜索。只选 TXT 时没有总网页。

<a name="demo"></a>
## 试用离线网页

[下载演示 ZIP](https://github.com/dinghr537/WeChatExport/releases/download/v1.0.0/WeChatExport-1.0.0-demo.zip)，完整解压后打开 `01 打开全部聊天记录.html`。示例中的聊天都是虚构的，无需安装 App 或准备备份。如果已安装 App，也可以在首页点「预览网页版示例」。

打开示例里的「海边散步队」，点「搜当前聊天」，输入 `路线`。能同时搜到一条消息和附件 `周末路线.txt`。点「查看前后消息」可以跳回原文。

<a href="docs/screenshots/zh-Hans/search.png"><img src="docs/screenshots/zh-Hans/search.png" width="720" alt="在虚构群聊中搜索路线，找到一个附件和一条消息"></a>

## 注意事项

- 备份里没有的原图和附件，导出时也无法恢复。
- 导出文件**未加密**。请保存在私人、不自动同步的位置。换电脑时请复制整个导出文件夹。
- 只处理自己或已获授权的备份。

## 反馈

[报告使用问题](https://github.com/dinghr537/WeChatExport/issues/new?template=01-bug.yml) · [提出功能建议](https://github.com/dinghr537/WeChatExport/issues/new?template=02-feature.yml) · [安全或隐私问题](SECURITY.md#simplified)

请用虚构示例描述问题，不要上传聊天、截图、备份或日志。

[使用指南](docs/guide.zh-Hans.md) · [更新日志](CHANGELOG.md) · [参与贡献](CONTRIBUTING.md) · [MIT 许可证](LICENSE) · [第三方说明](THIRD_PARTY_NOTICES.md)

本项目与微信、腾讯没有隶属或合作关系。
