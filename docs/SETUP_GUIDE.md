# FrameForge 安装与使用指南（Setup & Usage Guide）

FrameForge 通过 AI Agent 驱动 **本地前期策划/生图 + 云端 Colab L4 视频渲染 + 本地 FFmpeg/Whisper 后期合成** 的全自动制片流水线。

---

## 一、云端算力接入方案选型（支持双驱动自动探测）

FrameForge 支持 **两种云端 Colab L4 调度方案**。每次启动 `frameforge-director` 技能时，Agent 会在 **Gate 0 自动并行探测** 两个方案的可用状态：
- **仅一个可用**：自动使用已就绪的方案，无需额外操作；
- **两个都可用**：弹出选项让你自由选择（默认推荐 `google-colab-cli`）；
- **两个都不可用**：向你展示下面两种方案的优缺点与平台限制，由你选定后由 Agent 一步步指导完成安装与登录。

| 对比维度 | 方案 A：`google-colab-cli`（跨 Agent 首选） | 方案 B：双 MCP（`agy-colab-panel` + 官方 Colab MCP） |
| :--- | :--- | :--- |
| **适用系统** | **macOS / Linux 原生**（Windows 需在 **WSL 2** 下运行） | **Windows / macOS / Linux 全平台原生**（Windows 无需 WSL 2） |
| **适用 Agent** | **任意 Agent 通用**（Antigravity / Claude Code / Cursor / Codex） | **首推 Google Antigravity**（`agy-colab-panel` 仅提供 Antigravity 插件，其他 Agent 需自行适配） |
| **鉴权配置难度** | ⭐⭐⭐⭐⭐ 极简：`colab auth` 一键登录，**无需自建 GCP OAuth** | ⭐⭐⭐ 中等：需在 Google Cloud Console 自建 Web OAuth Client |
| **抢卡排队 / 4 分钟保活 / CU 核验** | 由 FrameForge 内置的 **`colab_cli_driver.py`** 自动补齐（参考 panel 逻辑实现排队抢卡、240s 心跳保活与 `colab usage` 归零核验） | 由 `agy-colab-panel` 内置提供，额外带右侧栏可视化监控 UI |

---

## 二、方案 A 安装：`google-colab-cli`（推荐 macOS / Linux / WSL 2）

- **开源仓库**：[googlecolab/google-colab-cli](https://github.com/googlecolab/google-colab-cli)
- **安装与登录**：
  ```bash
  # 安装（推荐 uv 或 pip）
  uv tool install google-colab-cli
  # 或 pip install google-colab-cli

  # 浏览器 OAuth 登录（Token 自动存入系统密钥链，无需配置 GCP 控制台）
  colab auth

  # 验证安装与精确 CU 余额查询
  python skills/frameforge-director/scripts/colab_cli_driver.py probe
  ```
- **内置非 Panel 抢卡与保活脚本（`colab_cli_driver.py`）**：
  - 排队抢卡：`python skills/frameforge-director/scripts/colab_cli_driver.py snipe --gpu L4 --session ff-job --interval 30`
  - 4 分钟后台保活：`python skills/frameforge-director/scripts/colab_cli_driver.py keepalive --session ff-job --interval 240 --pid-file keepalive.pid`
  - 一键停机并核验 `0 CU/h`：`python skills/frameforge-director/scripts/colab_cli_driver.py stop --session ff-job --pid-file keepalive.pid`

---

## 三、方案 B 安装：双 MCP 服务（推荐 Windows 原生 + Antigravity）

如果你在 **Windows 原生环境**（不想装 WSL 2）或希望拥有 **Antigravity 右侧栏可视化算力面板**，请配置以下两个 MCP 服务：

1. **Colab 算力面板 MCP（`agy-colab-panel-sniper`）**：负责精确 CU 余额查询、实时速率监控、排队抢卡、后台保活、以及任务结束后的 `0` 活跃实例归零核验。
2. **Google 官方 Colab MCP（`colab`）**：负责真正的云端算力生命周期控制（`create_runtime` / `create_session` / `execute_code` / `delete_runtime`）与代理连接 Token 签发。

---

### 3.1 安装 Colab 算力面板插件（`agy-colab-panel`）

- **开源仓库**：[cyscjl/agy-colab-panel](https://github.com/cyscjl/agy-colab-panel)（实测验证版本 `v1.4.1`）
- **在 Antigravity 中安装**：
  1. 克隆仓库到本地或通过 Antigravity Plugins Manager 安装 `agy-colab-panel` 插件并启用；
  2. 打开右侧栏的 **Colab 算力面板**，点击登录你的 Google Colab 账号（建议 **Colab Pro** 及以上，L4 显卡需要 Compute Units）；
  3. 验证：在对话中让 Agent 调用 `agy-colab-panel-sniper` 的 `colab_panel_overview`，能正常返回 `balance`（CU 余额）与 `subscription.tier` 即配置成功。
- **非 Antigravity 客户端适配提示**：
  - `agy-colab-panel` 本质上是一个附带本地 Node.js MCP Server 的 Antigravity 插件；如需在其他 MCP 客户端使用，请参考其仓库中的 MCP 入口脚本自行配置 stdio 启动与 OAuth 凭据路径，或仅依赖下方官方 Colab MCP 并手动在 Colab 网页端核对余额。

---

### 3.2 配置 Google 官方 Colab MCP（`https://colaboratory.googleapis.com/mcp`）

Google 官方 Colab MCP 是一个远程 Streamable HTTP MCP 端点，需要使用你自己的 **Google Cloud Web OAuth Client** 完成鉴权。

#### 步骤 1：在 Google Cloud Console 创建 Web OAuth 客户端
1. 打开 [Google Cloud Console → APIs & Services → Credentials](https://console.cloud.google.com/apis/credentials)，新建或选择一个项目；
2. 配置 **OAuth consent screen**（External 外部应用即可，将你自己的 Gmail 添加为 **Test users**）；
3. 点击 **Create Credentials → OAuth client ID**：
   - **Application type（应用类型）**：务必选择 **`Web application`**（不要选 Desktop app，否则会报 `redirect_uri_mismatch`）；
   - **Authorized redirect URIs（已授权的重定向 URI）**：填入：
     ```text
     https://antigravity.google/oauth-callback
     ```
     *(注：如果你使用其他支持 OAuth 的 MCP 客户端，请填入对应客户端的 OAuth 回调地址。)*
4. 创建完成后记下 **`Client ID`** 和 **`Client Secret`**。

#### 步骤 2：写入 Antigravity 全局 `mcp_config.json`
编辑 `C:\Users\<你的用户名>\.gemini\config\mcp_config.json`（macOS/Linux 为 `~/.gemini/config/mcp_config.json`），在 `mcpServers` 下加入 `colab` 配置：

```json
{
  "mcpServers": {
    "colab": {
      "serverUrl": "https://colaboratory.googleapis.com/mcp",
      "oauth": {
        "clientId": "<YOUR_GOOGLE_OAUTH_CLIENT_ID>",
        "clientSecret": "<YOUR_GOOGLE_OAUTH_CLIENT_SECRET>",
        "scopes": [
          "https://www.googleapis.com/auth/colaboratory"
        ]
      }
    }
  }
}
```

> **安全提醒**：切勿将包含真实 `clientId` / `clientSecret` 的 `mcp_config.json` 提交到任何公开仓库！

#### 步骤 3：重启并完成 OAuth 登录
1. 在 Antigravity 的 **Plugins / MCP** 面板中重启 `colab` 服务，点击出现的登录按钮完成 Google 授权；
2. 验证：让 Agent 调用 `colab` 的 `get_subscription` 与 `list_runtimes`，正常返回订阅等级即打通。

---

## 三、核心依赖二：本地环境安装

### 3.1 必需依赖
- **Python 3.11+**（已在 Python 3.13 / Windows 11 实测通过）
- **FFmpeg & ffprobe**（确保在系统 `PATH` 中，用于视频归一化、零漂移拼接、分段 BGM 混音与 ASS 硬字幕压制）：
  ```powershell
  # Windows (winget)
  winget install Gyan.FFmpeg
  # 验证
  ffmpeg -version
  ffprobe -version
  ```

### 3.2 可选依赖：本地 `faster-whisper` 毫秒级自动字幕对齐
如果你希望中英双语/单语字幕**精确贴合每一帧开口与闭嘴瞬间**（而不是按剧本估算秒数），可安装轻量级本地语音对齐引擎（无需独显，纯 CPU 几秒跑完）：

```powershell
pip install faster-whisper
```

首次开启 `--align whisper` 时，会自动下载一次量化模型并缓存到 `frameforge/assets/models/whisper/`（之后纯离线运行）：
- `base`：约 **145 MB**（纯英文/清晰普通话最快，CPU 2~4 秒）
- `small`（推荐）：约 **480 MB**（中英混合 + 嘈杂特效音精度高，CPU 5~10 秒）
- `large-v3-turbo`：约 **1.5 GB**（复杂口音最高精度）

如果不安装或不想下载模型，在制作时选择 `subtitle_align: "script"` 即可，完全不影响出片。

---

## 四、五大可插拔能力矩阵（本地源 / 当前 Agent 技能 / 内置多引擎）

FrameForge 的 **5 大核心生产环节** 全部采用统一的三层可插拔设计——每项均支持 **本地源**、**借用当前 Agent 已安装的其他 MCP/Skill（0 CU 前期出片）**、以及 **FrameForge 内置多种实现**，在 Gate 1 拍板阶段由用户自由搭配：

| 生产环节 | 本地源 | 借用当前 Agent 技能 / MCP（0 CU） | 内置多种实现（用户自选） |
| :--- | :--- | :--- | :--- |
| **1. 角色声音 / TTS**（`cast[].voice_provider`） | `local_file`（自备 `.wav`） | `agent_audio`（动态调用当前 Agent 已安装的语音/TTS MCP 或 Skill） | `bootstrap_first`（云端 L4 Phase 0 静音棚定音） / `local_tts`（⏳ 本地 TTS） / `none` |
| **2. 角色定妆**（`cast[].image_provider`） | `local_file`（自备参考图） | `agent_image`（动态调用当前 Agent 已有的生图工具 / MCP / Skill） | `colab_image`（⏳ 云端生图） |
| **3. 首帧 / 转场关键帧**（`shots[].image_provider`） | `local_file` | `agent_image`（动态调用当前 Agent 已有的生图工具 / MCP / Skill） | `colab_image` / `none`（`motion_extend` 自动尾帧、`video_drive` 视频驱动） |
| **4. 整体 / 分段 BGM**（`bgm_segments[].provider`） | `local_file` / `local_catalog`（本地曲库打分匹配） | `agent_audio`（动态调用当前 Agent 已安装的音频/音乐 MCP 或 Skill） | `colab_acestep`（云端 L4 Phase -1 ACE-Step 1.5 与 H3 下载并行） / `source_audio`（原片分轨） / 不启用 `[]` |
| **5. 视频生成**（`shots[].video_provider`） | `local_clip`（现有视频混剪） / `image_kenburns` | `agent_video`（动态调用当前 Agent 已安装的视频生成 MCP 或 Skill） | `colab_h3`（L4 MiniMax-H3：`ref2va` / `motion_extend` / `video_drive`） / `hyperframes` / `remotion` / `blender_3d` |

> **确认节奏说明**：
> - 采用 **本地源 / Agent 技能** 生成的定妆、声音、BGM，全部在 **Gate 2A（开机前 · 0 CU）** 交给用户试听与审图确认，满意后再开机；
> - 采用 **云端 L4** 生成的 BGM（`colab_acestep`）或角色声纹（`bootstrap_first`），开机后在 **Gate 3.2（最长 2 分钟自动推进热审片窗口）** 统一拉回 Tab 3 供用户试听、延时或热重抽，2 分钟无回复则自动进入 Phase 1 视频渲染。

---

## 五、四页签统一制片台与实时进度面板

整个 5-Gate 制片流程共用同一个可视化网页 **`works/<work_id>/output/studio.html`**，全程可直接在浏览器中审图、听声、盯进度与对账：

### 1. Tab 2｜角色定妆照 & 逐镜关键帧审图（Gate 2A / 2B，0 CU）
先确认角色造型与每一镜首帧构图，满意后再开机烧卡，彻底避免返工浪费算力：

![FrameForge 制片台 Tab 2 - 定妆与关键帧](images/studio_tab2_storyboard.png)

### 2. Tab 3｜实时制作进度面板 & Phase 0 声纹提前试听（Gate 3）
云端渲染期间支持**一键刷新 / 开启 10 秒自动刷新**：
- **Phase 0 棚录定音**每生成一个角色声音就立刻拉回本地，页面直接出现音频播放器，边渲染就能边试听角色音色；
- **Phase 1 分镜渲染**每完成一镜自动回传并展示耗时、随机种子、绑定声纹与可播放片段。

![FrameForge 制片台 Tab 3 - 实时进度与声纹试听](images/studio_tab3_progress.png)

### 3. Tab 4｜成片预览与完整 CU 算力账单（Gate 4）
任务结束自动释放 Colab L4 并核验 **`0` 活跃实例 / `0 CU/h`**，同屏展示最终成片、净耗 CU、总推理时长与分辨率体积：

![FrameForge 制片台 Tab 4 - 成片与账单](images/studio_tab4_final.png)

---

## 六、快速开始（5-Gate 导演工作流）

1. **打开工作区**：在 Antigravity 中将 **`frameforge/` 目录**直接作为工作区打开，系统会自动加载 [frameforge-director](../.agents/skills/frameforge-director/SKILL.md) 导演技能。
2. **一句话起盘**：直接告诉 Agent 你想拍什么，例如：
   > “我想拍一个 40 秒 16:9 的好莱坞恶搞短片：外星霸主打败众英雄，报社老板靠经典仰天狂笑音波反杀拯救世界，英文原声 + 中英双语字幕。”
3. **按 5-Gate 节奏把关（前期 0 CU，满意再开机）**：
   - **Gate 0（环境自检）**：Agent 自动检测 `colab` 与 `agy-colab-panel-sniper` MCP 状态，以及是否启用本地 Whisper 字幕对齐；
   - **Gate 1（设计拍板 · 0 CU）**：交互确认画幅、风格、时长、配音、字幕模式、分段 BGM、声纹策略，生成 `output/studio.html`（Tab 1）确认；
   - **Gate 2A（角色定妆 · 0 CU）**：先出角色定妆照（Character Bible）并确认，避免全画完才发现人物不对；
   - **Gate 2B（分镜关键帧 · 0 CU）**：基于确认的角色照生成全部首帧关键帧，刷新 Tab 2 确认；
   - **Gate 3（Colab L4 全自动批跑）**：记录初始 CU → 申请 L4 → 3 步云端部署 ComfyUI + MiniMax-H3 → 官方代理直传素材 → **Phase 0 棚录声纹并提前拉回 Tab 3 试听** → Phase 1 跨场景 `Audio 1~3` 声纹锁渲染；
   - **Gate 4（强制释放 + 后期合成 + CU 账单）**：立刻删除 L4 实例并核验 `0 CU/h` → 本地 FFmpeg 零漂移合成 + 可选 Whisper 对齐 ASS 硬字幕（保留纯净母版 `final_clean.mp4`）→ 输出 Tab 4 成片与完整账单。

---

## 七、FrameForge Studio 本地 Web 工作台 + 跨 Agent MCP 配置（可选）

FrameForge 内置了一套 **前后端分离的暗黑风本地制片工作台**（`studio/`），由三个解耦组件构成，**100% 跨 Agent 通用**（支持 Antigravity / Claude Code / Cursor / Codex 等任意 MCP 客户端，后端与 MCP 均为纯 Python 标准库零依赖）：

- **`studio/backend/`**：单实例后台 HTTP + SSE 守护进程（默认 `http://127.0.0.1:8765`），同时托管构建好的 React 前端静态包 `studio/web/dist/`、提供作品库/配方库/进度/审片批注 REST API 与字节流播放，并内置 **可插拔存储层**（支持 `local` 本地盘、`nas` 局域网 NAS + 本地 SSD 热缓存归档、`gdrive` Google Drive 同步盘或 `rclone` 远端）。
- **`studio/mcp/server.py`**：标准 stdio JSON-RPC 2.0 MCP 服务器。Agent 调用任意 `studio_*` 工具时会自动确保后台守护进程运行，并返回**可点击的工作台深链接**（如 `http://127.0.0.1:8765/#/works/<work_id>?tab=progress`），用户点开即可实时看进度、听 BGM/声纹、写重抽批注。

### 在任意 MCP 客户端注册 `frameforge-studio`
在 Antigravity / Claude Code / Cursor / Codex 的 `mcp_config.json` 中加入：

```json
{
  "mcpServers": {
    "frameforge-studio": {
      "command": "python",
      "args": ["<PATH_TO_FRAMEFORGE>/studio/mcp/server.py"]
    }
  }
}
```

### 手动启动工作台（或前端二次开发）
```powershell
# 直接启动后台守护进程（自动托管 studio/web/dist，浏览器打开 http://127.0.0.1:8765）
python studio/backend/launcher.py

# 前端热更新开发模式（可选）
npm --prefix studio/web run dev
```

---

## 八、常用本地命令行速查

```powershell
# 1. 校验蓝图 & 编译 VIDEO.md
python pipeline/video_md.py validate --storyboard works/<work_id>/storyboard.json
python pipeline/video_md.py render --storyboard works/<work_id>/storyboard.json --out works/<work_id>/VIDEO.md

# 2. 生成/刷新四页签统一审片台
python pipeline/preview.py --work works/<work_id> --tab storyboard

# 3. 本地重新合成（一键切换字幕模式或对齐方式，0 CU 秒出）
python pipeline/postprocess.py --work works/<work_id> --subtitle-mode bilingual --align whisper --whisper-model small
python pipeline/postprocess.py --work works/<work_id> --subtitle-mode single --align script
python pipeline/postprocess.py --work works/<work_id> --subtitle-mode none

# 4. 运行本地端到端与回归测试
python -m unittest discover -s tests -p "test_*.py" -v
```
