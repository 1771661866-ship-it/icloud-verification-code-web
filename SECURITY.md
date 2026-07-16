# 安全策略

## 支持范围

本项目目前只维护默认分支的最新版本。旧提交、个人分支、第三方修改版以及未经维护者确认的部署环境不在安全支持范围内。

## 私密报告漏洞

请优先使用仓库的 GitHub 私密漏洞报告功能：进入 **Security → Advisories → Report a vulnerability**。如果该功能尚未启用，请通过维护者 GitHub 主页提供的私密联系方式建立联系。

请勿在公开 Issue、讨论区、Pull Request、日志或截图中披露漏洞细节及任何真实凭据。报告中建议包含：

- 受影响的提交、版本或部署方式；
- 可复现的最小步骤和预期影响；
- 必要的请求与响应片段，但须移除邮箱、Cookie、Token、密码、Key 和服务器地址；
- 已尝试的缓解措施；
- 如有可能，提供修复建议或最小复现代码。

维护者会在确认问题后尽快回复，并在修复公开前与你协调披露时间。请给维护者合理的修复窗口。

## 高敏感数据

以下内容一律视为秘密，不应进入 Git、构建产物、公开日志、Issue 或聊天记录：

- `accounts.json` 中的 iCloud 邮箱和 App 专用密码；
- `.env` 中的管理员密码、翻译 API Key 和其他部署秘密；
- `.mailbox_key_secret`、`mailbox_keys*.json` 和 `mailbox_keys*.txt`；
- `data/`、`cleanup-audits/` 及其中的邮件数据和审计数据；
- 从浏览器导出的 cURL、HAR、Cookie、DSID、Client ID 和 HME 会话 JSON；
- 真实的隐私邮箱地址、查询 Key、邮件主题、正文与附件。

仓库提供的 `.gitignore` 只能减少误提交，不能替代提交前审查、GitHub Secret Scanning、推送保护和凭据轮换。

## 发生泄露时

1. 立即停止公开部署或限制网络访问，不要等待历史清理完成。
2. 在 Apple 账户中撤销受影响的 App 专用密码，并使相关 iCloud 网页会话失效。
3. 更换主管理员密码、Key 管理员密码、邮箱查询 Key、密钥种子和第三方 API Key。
4. 检查访问日志、邮件活动和账户登录记录，确认影响范围。
5. 从 Git 历史、发布包、缓存和制品中移除秘密；但仍应把它们视为已永久泄露，因为克隆和镜像可能无法收回。
6. 修复根因后再恢复服务，并通过私密安全公告协调披露。

Apple App 专用密码的撤销方法见 [Apple 官方说明](https://support.apple.com/zh-cn/102654)。

## 部署安全基线

- 仅使用 App 专用密码，绝不填写 Apple 账户主密码。
- 使用 HTTPS 和可信反向代理；Uvicorn 仅监听回环地址或受保护的内部网络。
- 通过系统密钥存储、容器 Secret 或权限受限的环境文件注入秘密。
- 为运行用户授予最小权限，并限制 `accounts.json`、`.env` 和 `data/` 的文件权限。
- 为管理员入口增加反向代理鉴权、VPN、访问控制列表或等效保护。
- 不把应用内存限流视为抗暴力破解或抗拒绝服务边界。
- 谨慎启用翻译：邮件内容会发送给配置的第三方翻译服务。
- 定期更新依赖、轮换凭据、检查异常登录，并备份必要数据。

GitHub 关于安全策略和私密安全公告的说明见 [GitHub 文档](https://docs.github.com/zh/code-security/getting-started/adding-a-security-policy-to-your-repository)。
