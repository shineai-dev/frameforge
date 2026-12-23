# AGENTS.md — FrameForge 开发规范与协作守则

本文件定义了在 **FrameForge** 仓库中进行代码开发、文档维护、视频制片与自动化测试时，所有 AI Agent 与人类贡献者必须遵守的工程标准。

---

## 1. 架构铁律（Single Source of Truth）

1. **`storyboard.json` 是唯一事实源（SSOT）**：
   - 所有分镜、角色、音色策略、分段 BGM、字幕配置均以 `works/<work_id>/storyboard.json` 为准，并必须通过 `skills/frameforge-director/references/storyboard.schema.json` 与 `skills/frameforge-director/scripts/video_md.py validate` 校验。
   - `VIDEO.md` 与 `output/studio.html` 均为编译/渲染产物，禁止手改后反向覆盖结构化字段。
2. **Skill 唯一源码原则（Zero-Build Single Source）**：
   - 所有可执行脚本、Schema 与 ComfyUI 工作流模板直接作为唯一源码存放在 `skills/frameforge-director/`（`scripts/`、`references/`、`assets/`），不额外维护根目录重复副本；
   - `.agents/skills.json` 指向 `skills`，确保本地 Antigravity 自动发现与外部 `npx skills add` 100% 同步。
2. **单镜目录隔离（Per-Shot Isolation）**：
   - 每个分镜的素材、原始视频与精剪成品严格隔离在 `works/<work_id>/shots/shot_XX/`，确保断点续传、单镜重抽（`--only shot_XX`）与未来多子 Agent 并行剪辑时零文件冲突。
3. **四页签统一审片台**：
   - 所有阶段的预览统一渲染到 `works/<work_id>/output/studio.html`（Tab 1 设计拍板 / Tab 2 定妆与关键帧 / Tab 3 制作进度与声纹试听 / Tab 4 成片与账单），不要拆散为多个零散 HTML 文件。
   - CSS 必须保留全局 `box-sizing: border-box;` 与媒体容器 `object-fit: contain`，兼容 `9:16` 竖屏与 `16:9` 横屏不裁切、不出框。

---

## 2. 云端算力与计费硬性红线

1. **先本地 0 CU 过关，再开机烧卡**：
   - 严格执行 **5-Gate 制片流**：Gate 0（MCP 自检）→ Gate 1（设计终稿）→ Gate 2A（定妆照签字）→ Gate 2B（全部分镜关键帧签字）→ Gate 3（L4 渲染）→ Gate 4（强制删机 + 合成 + 账单）。严禁跳过 Gate 2A 直接画全部分镜，或未经用户确认就申请 GPU。
2. **音频/视频双热审片窗口（2 分钟 / 5 分钟自动推进或止损）与强制 CU 归零核验**：
   - **Gate 3.2（音频热审片，最长 2 分钟）**：若本片生成了 Phase -1 AI BGM（推荐与 Step B1 模型下载并行、独立子进程退出释放 100% 显存）或 Phase 0 角色声纹，拉回 Tab 3 后挂 2 分钟定时器供用户试听/热重抽，超时自动进入 Phase 1 视频渲染；
   - **Gate 3.5（视频热审片，最长 5 分钟）**：Gate 3 全部镜头拉回后保留热机最长 5 分钟供用户抽检，支持 0 秒冷启动热重抽 `--only shot_XX`；必须挂 5 分钟自动超时定时器，超时未回复自动关机止损；
   - 任何云端任务结束（**热审片确认、5 分钟超时、或发生异常/报错**），必须第一时间释放 L4 并核实 `active_runtimes == 0`、`hourly_rate == 0`，写入标准 `cu_report.json`。
3. **Colab 引导工程规范**：
   - 云端引导必须拆分为 3 个短步骤（Step A 安装 / Step B1 下载模型 / Step B2 启动 ComfyUI），防止触发 MCP 单次调用超时；
   - 所有云端后台常驻进程（`ComfyUI`、`run_local.py`）的 `subprocess.Popen` **必须传 `start_new_session=True`**，防止 Jupyter kernel 中断连带杀掉子进程；
   - 文件传输优先走 **Google 官方 Colab 运行时代理**（`skills/frameforge-director/scripts/official_proxy_runner.py`），禁止依赖不稳定的第三方临时隧道；且 `upload` 必须在 Step A 克隆 `/content/ComfyUI` 之后执行；
   - 模型下载清单必须直接以 `skills/frameforge-director/scripts/remote_bootstrap.py` 中的 `H3_L4_MODELS` 为准，禁止手写文件名。

---

## 3. 音视频后期与字幕规范

1. **零音画漂移原则**：
   - 硬切拼接（`transition_out == "cut"`）严禁对音频使用会缩短总时长的 `acrossfade`；必须先将每段音频 `apad` + `atrim` 精确对齐至视频帧时长，再在首尾原地做 `25ms` 微淡入淡出（`afade`）消除爆音，最后 `concat=v=1:a=1` 音画同步拼接。
2. **字幕可选与纯净母版保留**：
   - 支持 `audio.subtitle_mode` 三档：`bilingual`（双语硬字幕）、`single`（单语硬字幕）、`none`（无字幕）；
   - 开启硬字幕时，必须同时保留无字幕母版 `output/final_clean.mp4`、外挂 `subtitles.srt` 与 `subtitles.ass`；
   - Windows 下调用 FFmpeg `ass=` 滤镜时，必须以 `cwd=ass_path.parent` 并传入相对文件名 `ass=subtitles.ass`，规避盘符冒号转义问题；
   - 本地 `faster-whisper` 对齐为**可选增强能力**，未安装或无语音时必须优雅降级回 `script` 时间轴，不得阻塞测试或基础出片；解码统一通过 FFmpeg 输出 16kHz float32 PCM 给 numpy，避免 PyAV 版本差异报错。

---

## 4. 代码风格、目录与安全规范

1. **安全与隐私（开源底线）**：
   - 严禁在仓库代码、文档、测试、示例配置中写入任何真实的 OAuth `clientId` / `clientSecret`、Colab Proxy Token、API Key、个人邮箱或本地绝对用户名路径；
   - 所有本地作品目录（`works/`）、离线模型权重（`assets/models/`）与临时日志均通过 `.gitignore` 排除，不提交大体积二进制产物；
   - 每次准备提交或发布前，必须运行 `gitleaks dir . --verbose`（或 `gitleaks detect`）确认 `0 leaks`。
2. **编码约定**：
   - Python 代码统一使用 `# -*- coding: utf-8 -*-`、`from __future__ import annotations`、清晰类型注解与 `pathlib.Path`；
   - `skills/frameforge-director/scripts/` 内脚本必须保持**完全自包含**（只使用同目录相对导入与 `Path(__file__).resolve().parents[1]` 定位 `references/` 与 `assets/`），确保脱离主仓库拷贝到任意目录均可独立执行。
3. **测试与提交前验证（Verification Before Completion）**：
   - 修改 `skills/frameforge-director/` 下任何文件后，必须运行全套本地回归测试（含 Skill 独立拷贝运行测试）并确认全部通过：
     ```powershell
     python -m unittest discover -s tests -p "test_*.py" -v
     ```
   - 新增核心能力时，必须在 `tests/` 补充对应的 0 CU 本地单元测试（使用合成测试媒体，不依赖外网与 GPU）。

---

## 5. 多 Agent 协作原则

- 当任务涉及多镜头复杂精剪（`edit_prompt`）、HyperFrames / Remotion 动效制作需要派生并行子 Agent 时，**必须先向用户列出各子任务清单并征得明确同意**后再启动。
- 子 Agent 严格限定在各自负责的 `works/<work_id>/shots/shot_XX/` 目录内读写，避免跨镜竞争。
