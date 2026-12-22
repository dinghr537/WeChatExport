# 微信聊天导出（WeChatExport）· 随附组件

以下内容随本机版提供。使用这些组件不需要联网或另装开发工具。此目录不包含用户的备份、微信安装包或用户缓存。附带微信消息字典的版本另在 WeChatDictionary 目录提供资源来源和权利说明。

- CPython 3.14.11 以静态方式链接进 WeChatEngine，只运行固定的应用入口，使用精简的标准库和系统 SQLite、libffi、Expat 等库。未改动上游源码。许可及第三方声明见 Python 目录。
- Zstandard 1.6.0 以单独的动态库提供。使用上游 BSD 许可，声明见 Zstandard 目录。
- WeChatMedia 是单独运行的 FFmpeg 9.1，使用上游未修改源码和 LGPL 2.1 或更新版本许可。仅启用本地管道和指定的转换格式，未启用网络、GPL、nonfree 或第三方编解码库。FFmpeg 目录含许可、源码压缩包和构建脚本。可在 Apple 芯片 Mac 上解压源码，将 build-media.sh 放到源码根目录，使用 Xcode 工具链运行 bash build-media.sh 重建。生成的 ffmpeg 对应 WeChatMedia，应用封装时另行签名。
- SILK 语音解码程序的许可位于上一级目录的 LICENSE-SILK.txt。

各源码包的下载地址与 SHA-256 见本目录的 sources.lock。
