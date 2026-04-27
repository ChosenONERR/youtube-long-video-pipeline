# youtube-long-video-pipeline

YouTube 弱画面强脚本长视频（Hook+Body 结构）全自动生产流水线。输入 YouTube 爆款链接，自动完成拆爆款、出选题、三稿脚本、音频生成、封面/视觉提示词输出，最终通过 jimeng-cli 批量生成素材。

## 技术栈

- 语言 / 框架：Python 3.11+ / Claude Code Skill
- 关键依赖：
  - `openai` — Kimi k2.6 视觉 API、云雾 Anthropic Claude 中转
  - `yt-dlp` — YouTube 视频/音频下载
  - `requests` — Groq Whisper、MiniMax TTS、飞书 API
  - `python-dotenv` — 环境变量管理
  - `lark-oapi` — 飞书多维表格/文档读写

## 启动

```bash
# 安装依赖
pip install -r requirements.txt

# 配置环境变量（复制 .env.example 为 .env 并填入密钥）
cp .env.example .env

# 启动总导演（自动检测队列并推进）
python skills/director.py
```

## 部署

纯本地工具，无需部署。飞书多维表格作为外部状态存储和队列管理。

## 目录结构

```
src/
  nodes/          # 9 个业务节点
  clients/        # API 客户端（Kimi、云雾、Groq、MiniMax、飞书）
  utils/          # 工具（YouTube 下载、协议格式、状态恢复）
  prompts/        # 固定提示词（用户提供）
skills/
  director.py     # 总导演 Skill
temp/             # 临时文件（gitignore，7 天自动清理）
```

## 数据协议

所有节点中间产物使用 Markdown + YAML Frontmatter 格式存储，统一放在 `temp/{选题ID}/` 下。飞书多维表格作为队列和全局配置中心。

## 红线

- `.env` 和 API 密钥不进代码、不进 commit
- 所有过程稿在本地迭代，三稿定稿后才写入飞书存档
- 单线程执行，节点遇到 API 失败直接停住并记录阻塞原因
