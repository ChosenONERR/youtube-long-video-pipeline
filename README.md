# youtube-long-video-pipeline

YouTube 弱画面强脚本长视频（Hook+Body 结构）全自动生产流水线。

输入一条 YouTube 爆款链接，自动完成拆爆款、出选题、三稿脚本、音频生成、封面/视觉提示词输出，最终生成可直接在剪映中打开的草稿文件。

## 核心特点

- **全流程自动化**：从 URL 到剪映草稿，一键跑完
- **弱画面强脚本**：画面服务于脚本，角色只做动作和表情，不发音、不对口型
- **精确音视频对齐**：基于 Whisper ASR 时间戳，图片持续时间与配音精确匹配
- **批量素材生成**：通过 jimeng-cli-auto 批量生成图片和视频素材

## 完整工作流

```
YouTube URL
    │
    ▼
┌─────────────┐
│ 1. 拆爆款    │  分析爆款视频结构、提取字幕、总结规律
│ deconstruct  │  输出：爆款分析报告
└──────┬──────┘
       │
       ▼
┌─────────────┐
│ 2. 出选题    │  基于爆款分析，生成多个选题候选
│ topics       │  输出：选题列表（写入飞书多维表格）
└──────┬──────┘
       │
       ▼
┌─────────────┐
│ 3. Hook大纲  │  为选定选题生成 Hook + Body 结构大纲
│ hook         │  输出：结构化大纲
└──────┬──────┘
       │
       ▼
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│ 4. 一稿      │ ──► │ 5. 二稿      │ ──► │ 6. 三稿(终稿)│
│ draft-01     │     │ draft-02     │     │ draft-03     │
│ 初版脚本      │     │ 审核+修改     │     │ 最终定稿      │
└──────┬──────┘     └──────┬──────┘     └──────┬──────┘
       │                   │                   │
       │                   │                   ▼
       │                   │           ┌─────────────┐
       │                   │           │ 7. 音频生成   │
       │                   │           │ audio        │
       │                   │           │ MiniMax TTS  │
       │                   │           └──────┬──────┘
       │                   │                  │
       │                   │                  ▼
       │                   │           ┌─────────────┐
       │                   │           │ 8. 视觉生成   │
       │                   │           │ cover-visual │
       │                   │           │ 分析→提示词→CSV│
       │                   │           │ →生图→生视频  │
       │                   │           └──────┬──────┘
       │                   │                  │
       │                   │                  ▼
       │                   │           ┌─────────────┐
       │                   │           │ 9. 剪映草稿   │
       │                   │           │ jianyin-draft│
       │                   │           │ 精确对齐音视频 │
       │                   │           └─────────────┘
       │                   │
       └───────────────────┘
              （所有节点中间产物存储在本地）
```

## 技术栈

- **Python 3.11+**
- **Kimi k2.5/k2.6** — 长文本分析、视觉提示词生成
- **MiniMax TTS** (`speech-2.8-hd`) — 异步长文本语音合成
- **Groq Whisper** (`whisper-large-v3`) — 音频时间戳分析
- **pyJianYingDraft** — 剪映草稿文件生成
- **即梦 (jimeng-cli-auto)** — 批量图片/视频生成
- **飞书多维表格** — 队列管理和全局配置
- **yt-dlp** — YouTube 视频下载

## 目录结构

```
D:/projects/tools/youtube-long-video-pipeline/
├── src/
│   ├── nodes/              # 9 个业务节点
│   │   ├── deconstruct.py
│   │   ├── generate_topics.py
│   │   ├── hook_outline.py
│   │   ├── draft_01.py
│   │   ├── draft_02.py
│   │   ├── draft_03.py
│   │   ├── audio.py
│   │   ├── cover_visual.py      # 含 5 个子步骤
│   │   └── jianyin_draft.py     # 剪映草稿生成
│   ├── clients/            # API 客户端
│   │   ├── kimi_client.py
│   │   ├── minimax_client.py
│   │   ├── groq_client.py
│   │   ├── feishu_client.py
│   │   └── yunwu_client.py
│   ├── utils/              # 工具函数
│   │   └── protocol.py     # Markdown 读写、ID 生成
│   ├── prompts/            # 固定提示词模板
│   │   ├── visual_analyze.txt
│   │   └── visual_generate.txt
│   └── external/           # 外部工具整合
│       └── jimeng/         # 即梦批量生图/生视频脚本
│           ├── batch_generate.py
│           └── batch_generate_video.py
├── skills/
│   └── director.py         # 总导演 CLI 入口
├── temp/                   # 临时文件（gitignore）
│   └── {topic_id}/         # 每个选题的独立工作目录
│       ├── 06_draft_03.md          # 终稿
│       ├── 07a_scene_analysis.md   # 场景分析（画面编号+脚本）
│       ├── 07b_visual_prompts.md   # 视觉提示词
│       ├── 07c_pic_prompts.csv     # 图片 CSV
│       ├── 07c_video_prompts.csv   # 视频 CSV
│       ├── audio/
│       │   └── final.mp3           # 配音音频
│       └── visuals/
│           ├── pics/               # 生成的图片
│           └── videos/             # 生成的视频
├── requirements.txt
├── .env                    # 环境变量（API 密钥等）
├── .env.example            # 环境变量模板
└── README.md               # 本文件
```

## 环境配置

1. **复制环境变量模板**

```bash
cp .env.example .env
```

2. **填入 API 密钥**（`.env` 文件）

```
KIMI_API_KEY=your_kimi_api_key
MINIMAX_API_KEY=your_minimax_api_key
GROQ_API_KEY=your_groq_api_key
FEISHU_APP_ID=your_feishu_app_id
FEISHU_APP_SECRET=your_feishu_app_secret
```

3. **安装依赖**

```bash
pip install -r requirements.txt
```

4. **配置剪映草稿目录**（可选，Windows 默认已配置）

如需自定义剪映草稿保存位置，设置环境变量：

```
JIANYING_DRAFT_DIR=D:\Your\Custom\Draft\Path
```

## 使用方式

所有操作通过 `director.py` 执行：

```bash
python skills/director.py <command> [args...]
```

### 完整工作流命令

| 命令 | 说明 | 示例 |
|:---|:---|:---|
| `deconstruct <url> [topic_id]` | 拆爆款视频 | `director.py deconstruct https://youtube.com/watch?v=xxx` |
| `topics <topic_id>` | 出选题 | `director.py topics pilbRRboHAQ_001` |
| `hook <topic_id> [index]` | 生成 Hook 大纲 | `director.py hook pilbRRboHAQ_001` |
| `draft-01 <topic_id>` | 一稿 | `director.py draft-01 pilbRRboHAQ_001` |
| `draft-02 <topic_id>` | 二稿（审核+修改） | `director.py draft-02 pilbRRboHAQ_001` |
| `draft-03 <topic_id>` | 三稿（终稿） | `director.py draft-03 pilbRRboHAQ_001` |
| `audio <topic_id>` | 音频生成 | `director.py audio pilbRRboHAQ_001` |
| `cover-visual <topic_id> [角色1 角色2 ...]` | 视觉全流程（文本步骤） | `director.py cover-visual pilbRRboHAQ_001 Shane` |
| `jianyin-draft <topic_id>` | 生成剪映草稿 | `director.py jianyin-draft pilbRRboHAQ_001` |

### 视觉子命令（独立执行）

`cover-visual` 一键跑完前 3 个文本步骤，后 2 个素材生成步骤需单独执行：

| 命令 | 说明 | 示例 |
|:---|:---|:---|
| `visual-analyze <topic_id>` | 场景分析 | `director.py visual-analyze pilbRRboHAQ_001` |
| `visual-prompts <topic_id> [角色...]` | 生成视觉提示词 | `director.py visual-prompts pilbRRboHAQ_001 Shane` |
| `visual-csv <topic_id>` | 生成 CSV | `director.py visual-csv pilbRRboHAQ_001` |
| `visual-pics <topic_id> [--indices ...]` | 批量生图 | `director.py visual-pics pilbRRboHAQ_001 --indices 4,8,12` |
| `visual-videos <topic_id> [--indices ...]` | 批量生视频 | `director.py visual-videos pilbRRboHAQ_001` |

## 数据协议

所有节点中间产物使用 **Markdown + YAML Frontmatter** 格式，统一存放在 `temp/{topic_id}/` 下。

### 关键文件

| 文件 | 来源节点 | 内容 | 下游消费 |
|:---|:---|:---|:---|
| `06_draft_03.md` | draft-03 | 终稿（含画面提示） | audio, cover-visual |
| `07a_scene_analysis.md` | visual-analyze | 画面编号+对应脚本原文 | visual-prompts, jianyin-draft |
| `07b_visual_prompts.md` | visual-prompts | 每组画面的图片Prompt+视频Prompt | visual-csv |
| `07c_pic_prompts.csv` | visual-csv | 序号,文生图提示词,风格提示词 | visual-pics |
| `07c_video_prompts.csv` | visual-csv | 序号,文生视频提示词,...,视频时长 | visual-videos |
| `audio/final.mp3` | audio | 完整配音音频 | jianyin-draft |
| `visuals/pics/{N}-1.png` | visual-pics | 生成的图片 | jianyin-draft |

### 画面分析格式

场景分析文档使用严格的 2 列表格，**不含画面类型或描述列**：

```markdown
| 画面编号 | 对应脚本原文（完整复制，不可省略） |
|---|---|
| 1 | It's 1 a.m. You're lying in bed... |
| 2 | Ding. Push notification... |
```

划分依据是**画面切换逻辑和叙事节奏**，不是句子数量。

## 各节点详细说明

### 1. 拆爆款 (deconstruct)

下载 YouTube 视频，提取字幕，分析其 Hook 结构、叙事节奏、情绪曲线、转场方式，输出爆款分析报告。

### 2. 出选题 (topics)

基于爆款分析，生成 5-10 个同领域选题候选，写入飞书多维表格。用户从中选择一个推进。

### 3. Hook 大纲 (hook)

为选定选题生成 Hook + Body 结构大纲：
- **Hook**（前 15-30 秒）：抓注意力
- **Body**（主体）：论点展开
- **CTA Outro**（结尾）：行动号召

### 4-6. 三稿脚本 (draft-01 → draft-02 → draft-03)

- **一稿**：基于大纲写出完整脚本
- **二稿**：审核（逻辑、表达、节奏），提出修改意见，生成二稿
- **三稿**：终稿定稿，清理画面提示标记，准备进入音频和视觉生产

### 7. 音频生成 (audio)

使用 MiniMax `speech-2.8-hd` 异步长文本 TTS，一次性生成完整配音音频。

**文本清理**：自动去除 Markdown 标记、画面提示 `【画面：...】`、章节标题、占位符 `____`、音效描述 `(Ding)` 等不应朗读的内容。

### 8. 视觉生成 (cover_visual)

5 步工作流：

1. **场景分析** (`step_analyze`)：用 Kimi k2.5 将终稿按画面切换逻辑拆分为 2 列表格
2. **视觉提示词** (`step_prompts`)：用 Kimi k2.6 分批（每批 5 个画面）生成中文图片/视频提示词
3. **CSV 导出** (`step_csv`)：导出为即梦 CLI 所需的 CSV 格式
4. **批量生图** (`step_pics`)：调用 jimeng-cli-auto 批量生成图片
5. **批量生视频** (`step_videos`)：调用 jimeng-cli-auto 批量生成视频

**提示词规范**：
- 所有提示词用**中文**输出，角色名保留英文（如 `Shane`）
- 角色**不发音、不对口型**，只通过动作和表情演绎旁白
- 图片 Prompt 包含：主体、构图、环境、场景连续性
- 视频 Prompt 包含：角色动作、镜头运动、情绪变化

### 9. 剪映草稿 (jianyin_draft)

**核心创新**：基于 Whisper ASR 时间戳实现音视频精确对齐。

**流程**：
1. 用 Groq Whisper 对 `final.mp3` 做句子级时间戳转写
2. 将转写结果与画面脚本进行**模糊匹配**（贪婪匹配 + 边界重叠修正）
3. 每个画面得到精确的起止时间（秒级精度）
4. 用 pyJianYingDraft 生成 `draft_content.json`

**输出**：
- 视频轨道：图片按顺序排列，每张图的持续时间 = 对应配音的实际时长
- 音频轨道：完整配音音频从头播放
- 可直接在剪映中打开并导出

## 关键设计决策

### 为什么用 Whisper 而不是按画面分段生成音频？

按画面分段生成 TTS 虽然能得到精确时长，但需要 30 次 API 调用，且音色/语调可能不连贯。Whisper 后处理方案：
- 1 次 TTS 调用（成本低）
- 1 次 Whisper 调用（低成本）
- 音色完全一致
- 时间戳精确到句子级

### 为什么场景分析用 k2.5，提示词生成用 k2.6？

- **k2.5**：长文本稳定，9000+ 字符的场景分析不会报错
- **k2.6**：视觉理解更强，但长文本容易 `InternalServerError`，所以分批处理（每批 5 个画面）

### 画面划分标准

唯一依据是**脚本内容的叙事节奏和画面切换逻辑**：
- 地点/环境变化 → 新画面
- 新视觉元素/角色出现 → 新画面
- 时间线跳转 → 新画面
- 视角/镜头类型变化 → 新画面
- 同一画面内的连续叙述，即使有多句话，不强行拆分

## 注意事项

1. **API 配额**：MiniMax 异步 TTS 和 Kimi API 有调用限制，长视频可能消耗较多配额
2. **即梦 CLI**：批量生图/生视频依赖外部工具 `jimeng-cli-auto`，需单独配置
3. **剪映版本**：pyJianYingDraft 生成的草稿兼容剪映 5+，模板模式仅支持 5.9 及以下
4. **临时文件清理**：`temp/` 目录下的文件建议定期清理，避免磁盘占满

## 故障排查

| 问题 | 可能原因 | 解决 |
|:---|:---|:---|
| MiniMax TTS 轮询超时 | 状态大小写不匹配 | 已修复（`status.upper()`） |
| 视觉提示词解析为空 | 输出格式不匹配 | 已适配无 `### 场景` 标记的格式 |
| k2.6 长文本报错 | 输入超过 8K 字符 | 改用 k2.5 做场景分析 |
| 图片生成失败 | 即梦服务端问题 | 单独重试：`visual-pics --indices N` |
| 剪映草稿打不开 | 素材路径变动 | 确保图片/音频文件未被移动或删除 |
