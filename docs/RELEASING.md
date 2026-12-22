# 本地发布核对表

当前目标为 **v1.0.0（构建 2）**。本页是维护者的操作说明。构建和验证均不会创建远程仓库、推送代码或上传文件。

## 1. 核对源码

- [ ] 阅读 [许可证](../LICENSE)、[第三方说明](../THIRD_PARTY_NOTICES.md)和[安全说明](../SECURITY.md)。确认将要提供的组件和字典的分发条件。
- [ ] 逐项检查暂存差异和 Git 可达历史。检查个人邮箱、绝对路径、凭据、截图、数据库、导出文件和字典原件。即使文件已被忽略，也不要强制加入。
- [ ] 对照 `build.sh`、三份 README、[更新日志](../CHANGELOG.md)和安装包文件名。标签应指向生成该版本的源码提交，保留先前版本的标签。
- [ ] 对照[构建说明](../BUILD.md)运行完整测试。使用虚构消息复现问题，确认导出到不同目录、取消、重试和复制后的校验正常。

## 2. 核对本地文件

在空的仓库外目录运行带字典的独立版构建。已准备依赖时可设置新的输出目录。

```sh
export WX_RELEASE_DIR="$(mktemp -d "$HOME/Downloads/WeChatExport.XXXXXXXX")"
bash runtime/release.sh
codesign --verify --deep --strict "$WX_RELEASE_DIR/WeChatExport.app"
cd "$WX_RELEASE_DIR/WeChatExport-1.0.0-2-arm64"
shasum -a 256 -c SHA256SUMS.txt
```

- [ ] 独立版能自动加载内置字典。用全新测试用户在断网状态下打开内置示例。不要把个人缓存当作构建材料。
- [ ] 解压 `WeChatExport-1.0.0-demo.zip`，打开总网页并搜索「蓝莓灯塔」。检查图片、音视频、附件、三语切换及复制出来的单聊天文件夹。
- [ ] 演示 ZIP、应用 ZIP、DMG 和校验清单都在仓库外。检查压缩包中没有真实备份、缓存、调试日志或签名材料。
- [ ] README 只引用 `docs/screenshots/` 里三种语言各自的 `export.png` 和 `search.png`。逐张确认截图来自内置虚构数据，检查图像和元数据中没有个人路径、真实设备名或真实账号。其他截图不进 Git。
- [ ] 在另一台未安装开发工具的 Apple 芯片 Mac 上测试实际下载后的首次打开和文件夹授权。当前包为本机临时签名，未公证。不要将本机签名校验通过描述成已通过公证。若改用 Developer ID，请先签名并完成公证，再制作和复核最终安装包与校验值。

### 首次打开与签名

本机临时签名可用来检查文件完整性。通过 GitHub 分发并让 macOS 验证发布者身份，需要 [Developer ID](https://developer.apple.com/help/glossary/developer-id-certificate/)。开发者计划的标准年费为 99 美元，实际金额以 [Apple 注册页面](https://developer.apple.com/help/account/membership/program-enrollment/)为准。下载用户无需购买会员。

使用 Developer ID 时，先签名所有嵌套程序和动态库，再签名主应用。按 [Apple 公证流程](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)处理最终分发文件。现有打包脚本仅生成临时签名，正式签名前应切换签名流程，避免重建时覆盖签名。公证需要把分发包提交给 Apple，不能包含个人备份、临时测试文件或签名密钥。

- [ ] 从真实下载入口验证首次启动。若只提示无法验证开发者，可按[安装说明](../README.md#first-launch)操作。遇到损坏或恶意软件提示时停止。保留 macOS 的安全设置。
- [ ] 用虚构备份分别检查第一次打开、访问备份目录和保存导出结果时的授权提示。三项操作独立验证。

## 3. 在 GitHub 发布

- [ ] 核对仓库名称、可见性和标签指向。发布版本时保持仓库可见性不变。
- [ ] 公开仓库可用后，在仓库 **Settings** 里启用 [Private vulnerability reporting](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/configure-for-a-repository)。以非维护者视角核对 **Security → Advisories → Report a vulnerability** 能打开私密提交表单，确认维护者能收到通知。
- [ ] 检查公开 Issue 选择器的隐私提醒。任何渠道均不要求提供聊天记录或备份。
- [ ] 以已核对的本地标签为准准备 Release 草稿。上传前再次核对字典与组件权利、签名状态和所选文件。只选成品，不上传临时目录。
- [ ] 核对三份 README 中的安装包和演示 ZIP 下载链接。重新下载附件，对照本地校验值逐项检查。
