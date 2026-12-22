# WeChatExport · Third-party materials

[MIT](LICENSE) covers the original WeChatExport code and documentation. Third-party components keep their own notices and terms. The app’s license does not grant rights to the WeChat dictionary, trademarks, backups or the contents of a chat.

项目自有代码与文档采用 [MIT 许可](LICENSE)。第三方组件按各自的许可和声明提供。微信字典、商标、备份及聊天内容不属于本项目的授权范围。

專案自有程式碼與文件採用 [MIT 授權](LICENSE)。第三方元件保留各自的授權與聲明。微信字典、商標、備份及聊天內容不在本專案的授權範圍內。

## What ships

The paths below are relative to `Contents/Resources` inside the Mac app.

| Component | Purpose | Source and notices |
| --- | --- | --- |
| WeChatExport | Native app, local tools and offline reader | [LICENSE](LICENSE) in the source tree and `LICENSE` in the app. The standalone HTML reader also contains the notice. |
| Skype SILK SDK | Decode voice messages | [License and copyright](silk/LICENSE-SILK.txt) and [source history](BUILD.md#silk-源码). The app includes `LICENSE-SILK.txt`. The license excludes patent grants and restricts endorsement. |
| CPython | Run the bundled offline engine | `ThirdParty/Python/` includes the Python license, `license.rst` and HACL notices. See [Python’s license history](https://docs.python.org/3/license.html). |
| Zstandard | Decompress messages | The standalone library’s BSD notice is in `ThirdParty/Zstandard/LICENSE`. |
| FFmpeg | Convert local media | The separate `WeChatMedia` executable uses [LGPL 2.1 or later](https://ffmpeg.org/legal.html). The build disables network protocols, GPL and nonfree components. `ThirdParty/FFmpeg/` contains the license, matching source archive and [build recipe](runtime/build-media.sh). |
| WeChat message dictionary No. 5 | Read certain compressed messages | The dictionary edition includes `ThirdParty/WeChatDictionary/` with provenance, pinned hashes and both upstream notices. See [dictionary details](runtime/DictionaryNotice.md). |

For exact component versions and source addresses, see [runtime inputs](runtime/sources.lock), [component notes](runtime/NOTICE.md) and [dictionary inputs](runtime/dictionary.lock). The two [Finder layout tools](runtime/packaging.lock) run only during packaging. They are not installed with the app.

## Dictionary and distribution

The [upstream dictionary notice](https://github.com/FlyKite/Wepo/blob/1705beb95ef2d8a8eb161b4e0abd7647bdfd616e/packages/core/dicts/README.md) identifies dictionary No. 5 as a WeChat WCDB resource and lists the collection under MIT. The two community license notices are included for attribution. They do not by themselves establish Tencent’s permission to redistribute the dictionary. Verify the scope of permission before distributing a build to others.

维护者可以按 [BUILD.md](BUILD.md#不含字典的开发构建) 生成不含字典的安装包。发布带字典的版本前，应单独核实这份资源的再分发授权。字典的 SHA-256 仅用于核对文件内容。

No dictionary binary, personal dictionary cache, IPA or user backup is stored in the source tree. The standalone demo contains fictional messages and synthetic media and does not include the dictionary or the application.

WeChatExport is an independent project. It is not affiliated with or endorsed by Tencent or WeChat.
