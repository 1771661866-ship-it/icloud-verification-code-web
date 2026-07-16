# 部署说明

本文使用 Ubuntu、systemd 和 Nginx 作为示例。请先完成 [README.md](README.md) 中的账号与管理员配置，切勿把真实密码、Cookie 或 `accounts.json` 提交到 Git。

## 1. 准备目录

```bash
sudo mkdir -p /home/ubuntu/icloud-mail-web
sudo chown -R ubuntu:ubuntu /home/ubuntu/icloud-mail-web
cd /home/ubuntu/icloud-mail-web
```

把仓库内容放入该目录，然后复制并填写本地配置：

```bash
cp accounts.example.json accounts.json
cp .env.example .env
chmod 600 accounts.json .env
```

`accounts.json` 保存 iCloud 邮箱与应用专用密码，`.env` 保存管理员密码和其他可选配置。两者均已被 `.gitignore` 排除。

## 2. 安装并启动

```bash
chmod +x deploy/install_on_server.sh
bash deploy/install_on_server.sh
```

脚本会创建虚拟环境、安装依赖，并安装 Web 服务及每周邮件清理定时器。

检查服务：

```bash
systemctl status icloud-mail-web --no-pager -l
curl -sS http://127.0.0.1:8880/health
```

健康检查应返回 `{"status":"ok"}`。

## 3. 配置反向代理

复制 [deploy/nginx.example.conf](deploy/nginx.example.conf)，把 `mail.example.com` 替换为自己的域名，再按服务器环境补充 HTTPS 证书配置。

修改后检查并重载 Nginx：

```bash
sudo nginx -t
sudo systemctl reload nginx
```

## 4. 更新配置

修改 `accounts.json` 或 `.env` 后重启服务：

```bash
sudo systemctl restart icloud-mail-web
```

生产环境建议只允许可信网络访问管理员接口，并在反向代理层增加 HTTPS、访问控制和额外限流。
