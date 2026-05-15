# 微信公众号文章自动发布工具

本项目是一个本地运行的微信公众号文章内容池与自动发布系统，使用 FastAPI、SQLAlchemy、SQLite、APScheduler、httpx 和 Pydantic 实现。微信侧只调用官方接口，不使用 Selenium、Cookie 或任何绕过平台规则的方式。

## 安装依赖

```bash
cd /home/sky/projects/wechat_auto_publish
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Ubuntu/Debian 如果缺少 `venv` 或 `pip`，先安装系统包：

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip
```

## 配置 AppID 和 AppSecret

启动服务后调用配置接口：

```bash
curl -X PUT http://127.0.0.1:8000/api/publish-config \
  -H "Content-Type: application/json" \
  -d '{
    "app_id": "你的AppID",
    "app_secret": "你的AppSecret",
    "publish_time": "09:00",
    "daily_publish_limit": 1,
    "selection_strategy": "priority",
    "auto_publish_enabled": false
  }'
```

`GET /api/publish-config` 只返回 `app_secret_set`，不会回显 AppSecret。

## 配置 IP 白名单

在微信公众平台后台进入开发设置，将运行本服务的出口公网 IP 加入接口 IP 白名单。否则获取 token 时通常会返回 `40164`。

如果本地机器没有固定公网 IP，建议先部署到有固定出口 IP 的服务器，或使用符合微信要求的固定出口网络。

## 启动服务

```bash
cd /home/sky/projects/wechat_auto_publish
source .venv/bin/activate
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

健康检查：

```bash
curl http://127.0.0.1:8000/health
```

首次启动会自动创建 SQLite 表，默认数据库文件为 `data/app.db`。

## 创建文章

封面图可以先放到 `uploads/covers/`，文章里传本地绝对路径或相对当前工作目录可访问的路径。

```bash
curl -X POST http://127.0.0.1:8000/api/articles \
  -H "Content-Type: application/json" \
  -d '{
    "title": "测试文章",
    "author": "作者",
    "digest": "摘要",
    "content": "<p>正文内容</p>",
    "content_format": "html",
    "cover_path": "/home/sky/projects/wechat_auto_publish/uploads/covers/cover.jpg",
    "priority": 10
  }'
```

查询文章：

```bash
curl http://127.0.0.1:8000/api/articles
curl http://127.0.0.1:8000/api/articles/1
```

修改文章：

```bash
curl -X PUT http://127.0.0.1:8000/api/articles/1 \
  -H "Content-Type: application/json" \
  -d '{"title": "新标题"}'
```

## 加入待发布池

```bash
curl -X POST http://127.0.0.1:8000/api/articles/1/ready
```

文章进入 `READY` 后，自动任务会按 `priority desc, created_at asc` 选择文章。也可以通过 `selection_strategy=fifo` 改成先进先出。

取消待发布：

```bash
curl -X POST http://127.0.0.1:8000/api/articles/1/cancel
```

## 手动发布

只创建微信草稿：

```bash
curl -X POST http://127.0.0.1:8000/api/articles/1/create-wechat-draft
```

创建草稿并提交发布：

```bash
curl -X POST http://127.0.0.1:8000/api/articles/1/publish
```

查询该文章发布状态：

```bash
curl -X POST http://127.0.0.1:8000/api/articles/1/sync-status
```

提交发布成功只代表微信接受了发布任务，最终结果必须看状态查询。系统会把 `freepublish/get` 返回的成功状态更新为 `PUBLISHED`，失败状态更新为 `FAILED`。

## 启用每天自动发布

```bash
curl -X PUT http://127.0.0.1:8000/api/publish-config \
  -H "Content-Type: application/json" \
  -d '{
    "auto_publish_enabled": true,
    "publish_time": "09:00",
    "daily_publish_limit": 2,
    "random_delay_minutes": 0,
    "continue_on_failure": true
  }'
```

调度器每分钟检查一次是否到达当天发布时间。到点后会：

1. 检查 `auto_publish_enabled`
2. 检查当天已成功提交发布数量
3. 选择 `READY` 文章
4. 将文章置为 `LOCKED`
5. 上传封面永久素材
6. 创建草稿
7. 提交发布
8. 保存 `publish_id`
9. 后续定时轮询发布状态

手动执行一次任务：

```bash
curl -X POST http://127.0.0.1:8000/api/publish/run-once
```

同步所有待确认发布状态：

```bash
curl -X POST http://127.0.0.1:8000/api/publish/sync-status
```

## 常见错误排查

- `40164`: 当前服务器出口 IP 不在微信公众号 IP 白名单中。
- `40013`: AppID 不正确。
- `40125`: AppSecret 不正确。
- `48001`: 账号没有接口权限，检查认证状态和接口权限。
- `53503`: 草稿未通过发布检查，检查标题、封面、正文、正文图片来源和平台内容规范。
- `53504` 或 `53505`: 微信要求到公众平台后台处理草稿或手动保存后再发布。
- 发布接口返回成功但文章没发布：这是正常的异步流程，继续调用 `sync-status`。
- 外部正文图片不显示：微信会过滤外部图片 URL，正文图片应使用官方图文图片上传接口获得的 URL。

## 安全说明

- AppSecret 和 access_token 不会写入日志摘要。
- `publish_logs` 保存的是脱敏后的请求和响应摘要。
- 同一篇文章已有 `publish_id` 或处于 `PUBLISH_SUBMITTED/PUBLISHED` 时不会再次提交发布。
