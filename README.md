# iCloud 验证码 Web

一个面向自托管场景的 iCloud 隐私邮箱验证码收件面板。服务通过 IMAP 轮询你配置的 iCloud 邮箱，按收件地址查找邮件，提取常见验证码，并在浏览器中展示最近邮件及正文。

> [!WARNING]
> 本项目会接触 iCloud 邮件、App 专用密码和网页会话 Cookie，属于高敏感服务。请先完整阅读[安全警告](#安全警告)，确认仓库与 Git 历史中没有真实凭据，再进行部署或公开发布。

![iCloud 验证码 Web 桌面端深色界面](./preview-dark-liquid-desktop.png)

## 功能

- 按 iCloud 隐私邮箱地址查询最近两封匹配邮件。
- 从主题和正文中提取验证码，支持一键复制。
- 显示纯文本或经过沙箱隔离的 HTML 邮件正文。
- 支持 Google、MyMemory 和 LibreTranslate 邮件翻译。
- 为每个隐私邮箱生成独立查询 Key，支持生成、重置、启用与禁用。
- 管理员控制台支持跨账户浏览邮件，并按账号、关键词和分页筛选。
- 可导入 iCloud「隐藏邮件地址」网页会话并创建新地址。
- 提供请求限流、管理员角色分级和健康检查接口。
- 提供 systemd、Nginx 反向代理与定时清理部署示例。

## 快速开始

### 1. 准备环境

建议使用 Python 3.12。进入项目目录后创建虚拟环境并安装依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Linux 或 macOS 使用：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 2. 配置 iCloud 账户

复制账户示例并编辑本地配置：

```powershell
Copy-Item accounts.example.json accounts.json
```

Linux 或 macOS：

```bash
cp accounts.example.json accounts.json
```

`accounts.json` 的结构如下：

```json
{
  "accounts": [
    {
      "label": "主账号",
      "email": "your-name@icloud.com",
      "app_password": "xxxx-xxxx-xxxx-xxxx"
    }
  ]
}
```

- `label`：仅用于界面展示的账号名称。
- `email`：用于接收转发邮件的 iCloud 登录邮箱。
- `app_password`：Apple 账户生成的 App 专用密码，**不是 Apple 账户主密码**。生成与撤销方法见 [Apple 官方说明](https://support.apple.com/zh-cn/102654)。

需要配置多个 iCloud 账户时，在 `accounts` 数组中继续添加对象。真实的 `accounts.json` 已被 `.gitignore` 排除，不要修改示例文件来保存真实凭据。

### 3. 配置环境变量

`.env.example` 是完整的环境变量清单。应用直接读取进程环境；若你的启动工具不会自动加载 `.env`，请通过 Shell、systemd、容器或密钥管理服务注入变量。

最低限度应设置以下变量：

```powershell
$env:ICLOUD_ACCOUNTS_FILE = (Resolve-Path .\accounts.json)
$env:MAIL_ADMIN_PASSWORD = "请替换为随机强密码"
$env:MAIL_KEY_ADMIN_PASSWORD = "请替换为另一个随机强密码"
python -m uvicorn main:app --host 127.0.0.1 --port 8880
```

两个管理员密码必须不同。可分别运行以下命令生成随机值：

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

启动后访问 <http://127.0.0.1:8880/>，健康检查地址为 <http://127.0.0.1:8880/health>。

## 配置说明

| 变量 | 默认值 | 用途 |
| --- | --- | --- |
| `ICLOUD_ACCOUNTS_FILE` | `accounts.json` | iCloud 账户 JSON 文件路径 |
| `MAIL_DATA_DIR` | `data` | 运行时私有数据目录 |
| `HME_SESSION_DIR` | `data/hme-sessions` | 「隐藏邮件地址」网页会话保存目录 |
| `MAIL_ADMIN_PASSWORD` | 空 | 主管理员密码，可查看邮件、管理 Key 和创建隐私邮箱 |
| `MAIL_KEY_ADMIN_PASSWORD` | 空 | Key 管理员密码，只能生成或重置查询 Key |
| `TRANSLATE_PROVIDER` | `google` | 翻译提供方：`google`、`mymemory` 或 `libretranslate` |
| `TRANSLATE_API_URL` | 空 | LibreTranslate 的 API 地址 |
| `TRANSLATE_API_KEY` | 空 | LibreTranslate 的可选 API Key |
| `TRANSLATE_TARGET_LANGUAGE` | `zh-CN` | 翻译目标语言 |

管理员密码留空时，对应管理员能力不会启用。使用翻译功能会将邮件标题或正文发送给所选翻译服务，请根据自己的隐私要求决定是否启用。

## 安全警告

- **公开仓库前必须轮换历史凭据。** 如果真实账号、App 专用密码、查询 Key、管理员密码或 iCloud Cookie 曾出现在工作区、提交或补丁中，应先在对应服务端撤销或更换，再清理 Git 历史。仅删除文件不足以消除泄露风险。
- `accounts.json`、`.env`、`.mailbox_key_secret`、`mailbox_keys*.json`、`mailbox_keys*.txt`、`data/` 和 HME 会话文件都不得提交、打包进镜像或上传到制品库。
- iCloud 网页会话 Cookie 的权限接近已登录会话。不要把 cURL、HAR 或会话 JSON 发到 Issue、日志、截图或聊天记录中。
- 邮箱查询 Key 只限制单个隐私邮箱的查询，不是完整的站点登录系统；内存限流也不能替代反向代理鉴权、防火墙和网络访问控制。
- 生产环境必须使用 HTTPS，把 Uvicorn 放在可信反向代理之后，并只向受信任用户开放。不要直接将开发启动命令暴露到公网。
- HTML 邮件可能包含追踪内容或恶意标记。项目使用沙箱预览降低风险，但仍应在隔离环境中运行并保持依赖更新。
- 发现漏洞或疑似泄露时，请按 [SECURITY.md](./SECURITY.md) 私密报告，不要在公开 Issue 中粘贴敏感信息。

## 测试

项目测试基于 Python 标准库 `unittest`，无需真实 iCloud 凭据：

```bash
python -m unittest discover -v -p "test_*.py"
```

提交前还应确认敏感文件没有进入 Git 暂存区：

```bash
git status --short
git diff --cached --name-only
```

## 部署

生产部署示例与运维检查见 [README_DEPLOY.md](./README_DEPLOY.md)。部署前请将示例中的域名、服务器路径、用户、反向代理和服务参数替换成自己的环境，并通过系统密钥存储或受限权限的环境文件提供秘密。

部署后可用以下命令检查服务：

```bash
curl --fail --silent --show-error http://127.0.0.1:8880/health
```

## 非官方声明

本项目是独立的开源软件，与 Apple Inc. 没有隶属、合作、赞助或认可关系。Apple、iCloud、iCloud+ 和「隐藏邮件地址」是其各自权利人的商标或服务名称。

项目依赖未公开的网页交互和第三方服务行为，接口可能随时变化。使用者应自行确认其使用方式符合 Apple 的服务条款、当地法律及账户安全要求，并自行承担部署和使用风险。

## 许可证

本项目采用 [MIT 许可证](./LICENSE)。
