# FrameForge 开发计划与演进路线（Development Plan & Roadmap）

> 更新日期：2026-12-27 · 当前状态：**Phase 1（v1.0）及 Phase 2 核心模块（2.1 / 2.2 / 2.3 / 2.6 / MV 音频驱动 / 多 Agent 门铃协作 / 分镜组一镜到底）已完成开发与自动化单测，待用户实战验收后逐项勾选**

---

## 一、Phase 1（v1.0）完成总览 ✅

| 里程碑 | 状态 | 核心交付与实测结果 |
| :--- | :---: | :--- |
| **M1｜协议、编译与本地后期骨架** | ✅ 已完成 | 落地 `storyboard.schema.json`、`video_md.py`、ComfyUI 双工作流（`h3_ref2va.json` / `h3_motion_extend.json`）、`bgm_matcher.py`、`postprocess.py`、`preview.py` 与本地 0 CU 端到端测试。 |
| **M2｜Colab L4 全自动云端冒烟** | ✅ 已完成 | 零浏览器打通 `agy-colab-panel-sniper` + Google 官方 `colab` MCP：建机 → 3 步引导 → 渲染 5s 片段 → 拉回 → 释放 L4 核验 `0 CU/h`（实耗 `0.27 CU`）。 |
| **M3｜微短剧端到端实战（v1 & v2）** | ✅ 已完成 | 跑通《奶蛙与牛来》两代验证（v1 47s `1.13 CU` → v2 合并高潮镜 + 官方代理直连 42.4s `1.10 CU`），验证 9:16 审片台与断点续传。 |
| **M4｜跨场景声纹锁、四页签审片台与 5-Gate 导演 Skill** | ✅ 已完成 | 落地 Phase 0 棚录声纹锚点 + `Audio 1~3` 跨场景注入、四页签统一 `studio.html`、标准化 `cu_report.json` 与 `frameforge-director` 导演技能；完整验收旗舰片 `boss-sonic-laugh`（16:9 42.833s 英文原声 + 中英双语字幕，实耗 `1.0053 CU`）。 |
| **v1.0 精修｜零漂移拼接 & 可选 Whisper 自动打轴** | ✅ 已完成 | 修复硬切音频 `acrossfade` 累计漂移（实测 `0.000s` 误差）、新增 `bilingual / single / none` 三档可选 ASS 硬字幕与无字母版保留、接入可选本地离线 `faster-whisper` 毫秒级自动打轴、回归测试全绿。 |
| **v1.1｜自包含可发布 Skill & 双云端驱动（`colab-cli` + 双 MCP）** | ✅ 已完成 | 唯一源码直落 `skills/frameforge-director/`（零构建支持 `npx skills add` + `.agents/skills.json` 本地自动发现）；新增 `colab_cli_driver.py`（排队抢卡 + 4 分钟心跳保活 + `colab usage` CU 核验）与 Gate 0 双驱动自动探测/交互选型；补充 GitHub Actions CI（测试 + Gitleaks）。 |
| **Phase 2.1｜导演级强化蓝图、`recipes/` 配方与 `rea-video` 锁动作重制** | ✅ 已完成 | 强化 `storyboard.json`（`recipe`/`rhythm`/`moments`/`remake` + 逐镜 `camera`/`lighting`/`action_beats`/`sound_cues`/`continuity`/`representative`）并落地 2 套实战配方；打通 `h3_mode="video_drive"`（`LoadVideo→GetVideoComponents→ref_videos.ref_video_0`）与 `type=="output"` 严格过滤；新增 `video_remake.py`（4–9s 驱动切片 + `import-rea` 混合编译器）；升级 `postprocess.py` 支持 `setpts` 毫秒卡点、`source_audio` 原 BGM 混音、并排对比 `compare.mp4` 与 Release QA 质检。 |
| **Phase 2.2–2.3 & 2.6｜代码动画/3D白模、多供应方TTS、连续剧项目与多Agent门铃** | 🧪 已开发待实战验收 | 落地 `code_engines.py`（HyperFrames / Three.js 3D 白模 / Blender 2D/3D / 矢量叠层）、`tts_engine.py`（Edge/Google Gemini/Google Cloud/OpenAI 兼容可配置 TTS）、`audio_guide` MV 对口型与重拍切镜、全量中英双语提示词与多角度角色设定卡、5-Tab 项目/作品双模式升格（第 1 集 vs 样片 Pilot）、`shot_groups[]` 分镜组母白模一键切片、以及独立 `frameforge-worker` MCP + 持久化门铃断点游标与零 token 后台哨兵 `doorbell_watch.py`。 |

---

## 二、Phase 2 待完成功能与技术路线（Roadmap）

一期架构已在 `storyboard.schema.json` 中预留全部多引擎插槽，二期所有能力均可**零重构增量接入**：

### 2.1 视频解析与重制管线（Video Reverse & Remake）
- **目标**：输入任意参考 MP4 视频，自动完成镜头切分、音轨剥离、逐镜画面与运镜分析，直接反向生成标准 `storyboard.json` + `VIDEO.md`，支持一键换主角、换画风重制并保留原片卡点节奏与原音轨（`audio.mode = source_audio`）。
- **参考仓库**：`JuneYaooo/rea-video`、`gnipbao/minimax-h3-video-reverse-skill`（基线 Commit 见 [REFERENCES.md](REFERENCES.md)）。
- **Phase 2.1 实测调研结论（2026-12-23，基于 70 秒无对白纯 BGM 2D 热血动画样片 A/B 对比）**：
  - **1. 纯确定性算法不可单独依赖**：`rea-video` 在未接入有效 VLM 时（如低吞吐本地模型在 `survey/whole` 多图大图上下文下触发 180s 超时降级），仅靠像素统计会把 100% AI 动画误判为“AI 68% + 实拍 18% + 3D 11% + 代码 3%”（置信度 44.2%），无法直接投产。
  - **2. 满血 `rea-video`（Agent-as-VLM 闭环）验证跑通**：采用 **`rea-video decompose --no-vlm`（本地切镜 + 物理音轨分轨）→ `rea-video review` → 5 路并行视觉子 Agent 逐镜看图 → `rea-video apply-review`** 路线，约 4–6 分钟（0 GPU CU、0 外部 VLM API 费用）完成 70/70 镜复核，自动改判 24 镜，结论跃升至 **AI 生成 97% + 2D 动画 2% + 代码 1%（实拍误判归零，置信度 71.5%）**；且其工程编排能力极强（自动聚合 MiniMax H3 多镜生成单元 `G1–G8`、30 张首帧基准锚点依赖表、16 段打斗动作驱动切分、21 处毫秒级转场与 `stems/` 物理分轨）。
  - **3. 原生多模态视频理解 vs 满血 `rea-video` 定位互补**：
    - **原生多模态直接看片听音**（约 15–20 秒）：全局剧情、文化梗、角色与杂帧排雷（如自动识别并剔除录屏 UI / 自动连播尾帧）极强，适合**快速二创、换主角/换画风并直接生成 FrameForge `storyboard.json`**；
    - **满血 `rea-video` + 并行视觉子 Agent**（约 4–6 分钟）：毫秒级切镜、转场曲线、物理音轨分轨与动作驱动规划无敌，适合**1:1 高保真复刻、强卡点混剪与商业级拆解**。
  - **4. 安装与集成注意**：官方仓库须从 `git+https://github.com/JuneYaooo/rea-video.git` 安装（避免与 PyPI 同名无关包冲突）；`apply-review` 融合权重偶有过度信任像素统计的情况（如末尾录屏杂帧仍保留工具原判），编译为 `storyboard.json` 前需由导演 Agent 做一次语义清洗。
  - **5. Colab L4 MiniMax-H3 原生「视频锁动作」实锤验证（2026-12-24 实战验收）**：
    - **无需外部商业视频驱动 API（Seedance / 可灵）**：ComfyUI 的 `MiniMaxH3ReferenceToVideo` 节点原生支持 `ref_videos.ref_video_0..2`（接收 24fps、2–15s 的 `IMAGE` 帧批次），只需接入 **`LoadVideo → GetVideoComponents (output 0: IMAGE) → MiniMaxH3ReferenceToVideo.ref_videos.ref_video_0`**，同时在 `ref_images` 传入新主角定妆照/重绘首帧，即可实现**动作轨迹、运镜、切点与黑白冲击帧 100% 锁原片 + 主角/兵器彻底换血**。
    - **全片连续驱动切分最佳实践**：针对 1 秒一刀的高速打斗片，无需切碎为 70 个极短片段再强行变速；可直接将正片连续切分为 **4–9 秒/段** 的无声驱动切片（精确落入 H3 训练区间），每段挂 `ref_videos.ref_video_0` + 角色定妆照批量渲染，最后按各段原片毫秒时长做轻微 `setpts` 精确对齐并挂回 `rea-video` 分离出的 `stems/music.wav` 原 BGM + 混入 `0.35` 音量 H3 原生音效。
    - **工程避坑点**：ComfyUI `/history/{prompt_id}` 返回 `outputs` 时，`LoadVideo` 节点也会回传一条 `type="input"` 的源视频预览记录；拉取成品时必须严格校验 `type == "output"` 与目标 `subfolder`，防止误把输入驱动视频当成成品拷贝。
- **待办任务**：
  - [ ] 落地双档拉片模式：**快速二创档**（原生多模态 15 秒直出 `storyboard.json`）与 **高精度复刻档**（`rea-video decompose --no-vlm` → `review` → 并行视觉子 Agent → `apply-review` → `drive` 驱动切片 → 转换器导入 `storyboard.json`）；
  - [ ] 升级 `storyboard.schema.json`、`h3_ref2va.json` 与 `official_proxy_runner.py`，正式接通 `LoadVideo → GetVideoComponents → MiniMaxH3ReferenceToVideo.ref_videos.ref_video_0` 槽位与成品 `type == "output"` 过滤；
  - [ ] 实现 `rea_out/VIDEO.md` + `stems/music.wav` 到 FrameForge `storyboard.json`（`audio.mode = source_audio`）的自动编译、杂帧裁切与分镜精确 `setpts` 对齐；
  - [ ] 在 `studio.html` 增加「原片 vs 重制片」并排对比视频（`compare.mp4`）验收模式。

### 2.2 H5 / 代码视频、精准标注与 Blender 2D/3D 代码动画引擎（HyperFrames + Remotion + Blender Python）
- **目标**：解决 AI 视频模型不擅长精确文字、公式、UI 界面、数据图表、精准圈选标注以及确定性 2D/3D 程序化动画的痛点，覆盖技术科普、产品演示、2D/3D 代码动画与混剪视频。
- **待办任务**：
  - [ ] 实现 `scripts/code_engines.py` `hyperframes`：基于 HTML/CSS/GSAP/Three.js（CLI → Playwright 确定性步进 → FFmpeg 兜底）将分镜渲染为确定性 MP4；
  - [ ] 实现 `scripts/code_engines.py` `remotion` / 零 Node 矢量叠层：渲染结构化 `overlays`（圈选、箭头、聚光灯、标注卡片、缩放高亮）并透明叠加到现有视频片段上；
  - [ ] 实现 `scripts/code_engines.py` `blender_3d`：由 Agent 生成 Blender Python 脚本无头渲染 **2D Grease Pencil 动画 / 3D 程序化动画 / 3D 白模预演**（可直接桥接 `video_drive`）；
  - [ ] 打通 `shots[].edit_prompt` 驱动的多子 Agent 并行单镜精剪工作流（执行前征求用户同意）。

### 2.3 本地零 GPU 配音与云端 AI 定制分段 BGM
- **目标**：补全“纯科普/解说零 GPU 成本”以及“短剧无版权定制配乐”两大音频拼图。
- **待办任务**：
  - [ ] 实现 `audio.mode = local_tts` 与 `cast[].voice_provider = local_tts`（支持 Edge-TTS / CosyVoice / Kokoro 本地预生成配音并按时长自动反推分镜秒数）；
  - [ ] 实现 `bgm_segments[].provider = colab_acestep`：在 Colab L4 上调用 `ace-step/ACE-Step-1.5` 按每段 `mood` + `description` 自动生成无版权定制 BGM。

### 2.4 原生 3D 建模视频引擎与多模型云端扩展
- **目标**：扩展更多渲染后端，降低单镜算力成本并提升复杂空间运镜可控性。
- **待办任务**：
  - [ ] 实现 `engines/blender_3d/`：由 Agent 生成 Blender Python 场景脚本并无头渲染 3D 运镜片段；
  - [ ] **[待研究] Blender 长白模预演（3D Previs / Greybox）→ 切片驱动视频模型重绘**：先用大模型生成 Blender 脚本搭建完整 3D 白模场景、角色走位与连续长运镜（可支持很长时长，空间与机位 100% 确定性不漂移），再将白模预演视频按 4–9s 切分为连续驱动片段，直接接入 FrameForge 已有的 `video_drive`（如 MiniMax-H3 `ref_videos` / ControlNet / V2V）结合角色定妆照做写实或动画重绘，实现长视频级全局空间/动作/运镜一致性；
  - [ ] 云端引擎抽象扩展：除 MiniMax-H3 外，支持按分镜选择 Wan 2.2 / LTX-2 等模型配方，以及一键切换 L4 / A100 规格。

### 2.5 跨客户端兼容与开源生态完善
- **待办任务**：
  - [ ] 提供独立的轻量 CLI 封装与非 Antigravity 客户端（Claude Code / Cursor / Codex）的算力监控替代脚本，降低对单一插件客户端的耦合；
  - [ ] 提供 1~2 个不含大体积视频的最小示例 `storyboard.json` 模板（`examples/`）。

### 2.6 连续剧横向扩展、共享资产库与 Studio 二期（Series Bible & Shared Asset Library）
- **目标**：在纵向「配方（`recipes/`，复用拍法与管线规范）」的基础上，补齐横向「连续剧（`series/`，同一世界观多集连载 / 短视频升级成长视频）」能力，形成**纵向配方 + 横向剧集**的正交体系。
- **核心设计**：
  - `series/<series_id>/series.json`（**Series Bible 全剧圣经**）：记录全局世界观、总大纲、分集剧情规划、剧情状态账本（出场人物、道具变化、未解伏笔与悬念），**支持随时动态修改后续分集剧本**；
  - `series/<series_id>/assets/`（**全剧共享资产库**）：集中托管跨集复用的角色定妆照、锁定音色 `.wav`、固定场景图与关键道具图，续拍新集时零重复定妆定音；
  - `episodes: [work_id_1, work_id_2, ...]`：每一集依然是一个标准 FrameForge `Work`，保持单集独立渲染与审片能力。
- **待办任务**：
  - [ ] 支持**单条作品一键升级为连续剧（第 1 集）**：自动从已有 `works/<work_id>/` 提取角色定妆照、锁好的 `.wav` 声纹与尾帧沉淀为 `series/assets/`，无缝续拍第 2 集；
  - [ ] 支持**从零创建全局剧本连续剧**：按全剧圣经拆解分集，每拍完一集自动回写剧情状态与尾帧锚点，供下一集生成 `storyboard.json` 时继承，同时允许随时调整后续集大纲；
  - [ ] 扩展 `frameforge-studio` Web 工作台与 MCP：新增「剧集（Series）」与「资产库（Assets）」视图及对应 `studio_series_*` / `studio_asset_*` 工具；
  - [ ] 在 `SKILL.md` Gate 4 收官阶段增加「验收满意后主动询问是否沉淀为新配方 / 追加 `lessons` / 升级为连续剧」闭环提示。
