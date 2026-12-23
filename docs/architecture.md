# FrameForge 系统架构与技术实现

> 当前已落地版本：**Phase 1 (v1.0)** — 全自动 Colab L4 AI 短片制片流水线 + 本地零漂移后期与 Whisper 自动字幕。

---

## 一、总体架构图

**唯一事实源（`storyboard.json`） + 四大可插拔 Provider + 单镜目录隔离 + 官方 Colab 代理直连 + 统一后期合成**

```text
      [ 统一蓝图：storyboard.json (SSOT) ──► VIDEO.md (人审) / output/studio.html (4-Tab 审片台) ]
                                                 │
         ┌───────────────────┬───────────────────┼───────────────────┬───────────────────┐
         ▼                   ▼                   ▼                   ▼                   │
   [图片 Provider]     [视频 Provider]     [配音/声纹 Provider]  [分段 BGM Provider]     │
   · agent_image ✅    · colab_h3 ✅       · native_h3 ✅        · local_catalog ✅      │
   · local_file ✅     · local_clip ⏳     · bootstrap_first ✅  · local_file ✅         │
   · colab_image ⏳    · hyperframes ⏳    · local_tts ⏳        · colab_acestep ⏳      │
                       · remotion ⏳       · source_audio ⏳                             │
                       · blender_3d ⏳                                                   │
         └───────────────────┴───────────────────┴───────────────────┴───────────────────┘
                                                 │
      [ 云端 Colab L4 执行层：Google 官方 Colab MCP + agy-colab-panel-sniper MCP ]
        · 3 步防超时引导 (Step A 装环境 / Step B1 下 37GB 量化四件套 / Step B2 起无头 ComfyUI)
        · 官方代理直传素材 (PUT /api/contents/...) & 实时拉片 (GET /files/...)，免第三方隧道
        · Phase 0 棚录声纹锚点 (megapixels=0.1, 4s) 提前拉回 Tab 3 试听
        · Phase 1 逐镜渲染：多角色 ref_images + LoadAudio -> ref_audios.ref_audio_0..2 跨场景声纹锁
                                                 │
      [ 本地后期与质检层：FFmpeg + faster-whisper (可选离线) ]
        · 零漂移硬切拼接（apad/atrim 精确对齐视频帧长 + 首尾 25ms 原位微淡入淡出 + concat v=1:a=1）
        · 分段 BGM 交叉淡化与 sidechaincompress 人声闪避
        · 三档可选字幕 (bilingual / single / none)：ASS 电影级硬压 + 保留 final_clean.mp4 + SRT/ASS
        · 可选本地 faster-whisper (FFmpeg 16kHz PCM 直解码) 毫秒级口型自动打轴
        · 强制释放 L4 + agy-colab-panel 核验 0 活跃实例 / 0 CU/h + 生成 cu_report.json
```

---

## 二、核心技术实现细节（v1.0 已落地）

### 1. 数据协议与四页签统一审片台
- **`schemas/storyboard.schema.json` & `pipeline/video_md.py`**：
  - `storyboard.json` 是唯一事实源，强校验分辨率、角色表（含 `voice_provider`、`voice_sample_line`）、分段 BGM、分镜参数与字幕模式（`subtitle_mode` / `subtitle_align`）。
  - `pipeline/preview.py` 将全部 4 个阶段整合进单一 HTML 文件 `output/studio.html`：
    - **Tab 1（设计拍板）**：展示题材、画幅、配音/字幕策略、分段 BGM 规划；
    - **Tab 2（定妆与关键帧）**：分步展示 Step 2A 角色定妆照与 Step 2B 分镜关键帧（`object-fit: contain` 完整适配 `9:16` / `16:9`）；
    - **Tab 3（制作进度）**：10 秒自动刷新，Phase 0 声纹锚点一下载即出现 `<audio>` 播放器可现场试听，每镜出片实时可播；
    - **Tab 4（成片与账单）**：最终视频播放器 + 精确 CU 消耗、云端引导/渲染耗时与释放状态汇总。

### 2. Colab L4 低成本全自动推理配方
- **硬件与依赖**：要求 GPU Compute Capability ≥ 8.0（L4 为 8.9，T4 7.5 不兼容）、NVIDIA 驱动 ≥ 580、CUDA 13 (`cu130`) PyTorch、`hf_xet` 加速下载。
- **量化四件套（~37 GB，L4 22GB VRAM 实测稳定）**：
  - Diffusion：`OliviaRossi/Minimax-h3_Singularity-x-10Eros-Max_PRISM` → `Minimax-h3_Singularity_x_10Eros-Max_PRISM_int8.safetensors`（6 steps, `cfg=1`）
  - Text Encoder：`Comfy-Org/MiniMax-H3` → `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors`
  - Video VAE：`minimax_h3_video_vae_int8_convrot.safetensors`
  - Audio VAE：`minimax_h3_audio_vae_fp32.safetensors`
- **3 步防超时引导 & 进程守护**：
  - 将安装、模型下载、启动 ComfyUI 拆为 3 个独立 `execute_code` 调用（单次均 < 2.5 分钟，远低于 MCP 3 分钟超时）；
  - 云端后台进程（ComfyUI、`run_local.py`）一律传 `start_new_session=True`，防止 Jupyter kernel 中断误杀服务。
- **Google 官方 Colab 代理直连（`engines/colab_comfyui/official_proxy_runner.py`）**：
  - 彻底弃用易触发 TLS 握手中途断连的第三方临时隧道，直接使用 `create_runtime` 返回的 `connectionInfo.url` + `X-Colab-Runtime-Proxy-Token`；
  - 通过 Jupyter REST API `PUT /api/contents/...` 上传素材与云端批跑脚本，通过 `GET /files/...` 实时拉回生成的声纹 `.wav` 与单镜 `.mp4`，并支持断点跳过与 `--only shot_XX --seed N` 单镜精准重抽。

### 3. Phase 0 棚录声纹锚点 + 跨场景多角色声音锁
- **Phase 0 棚录定音**：对 `voice_provider == "bootstrap_first"` 且本地无现成 `.wav` 的角色，云端批跑器先用极低像素（`megapixels=0.1`、4s 棚录环境）+ 角色定妆照 + `voice_sample_line` 快速生成干声，用 FFmpeg 剥离为 `cast/<id>_voice.wav` 并立刻同步回本地 Tab 3 供试听。
- **Phase 1 声纹注入**：每个镜头渲染时，按 `shot.cast_refs` 顺序动态挂载 `LoadAudio` 节点接入 `MiniMaxH3ReferenceToVideo` 的 `ref_audios.ref_audio_0..2`（对应提示词中的 `Audio 1` / `Audio 2` / `Audio 3`），彻底解决跨镜头换声线问题。

### 4. 本地零漂移后期合成与可选 Whisper 毫秒对齐
- **零音画漂移拼接（`pipeline/postprocess.py`）**：
  - 硬切拼接时先对每段音频做 `apad` + `atrim=0:<exact_video_dur>` 精确对齐视频帧时长，并在首尾原地做 `25ms` 微淡入淡出（`afade`）消除切点爆音，再用 `concat=n=N:v=1:a=1` 音画同步合流，实测 5 镜成片视频/音频误差 `0.000s`。
  - 淡入淡出转场（`dissolve` / `fade_black`）走 `xfade` + `acrossfade` 同步偏移图。
- **三档可选字幕 + 离线 `faster-whisper` 对齐（`pipeline/subtitle_aligner.py`）**：
  - 支持 `bilingual`（上英小字下中加粗厚黑边，高潮台词支持 `emphasis` 金字强调）、`single`、`none` 三档；硬压时保留无字幕母版 `output/final_clean.mp4` 及外挂 `.srt` / `.ass`。
  - 可选开启 `subtitle_align: "whisper"`：通过 FFmpeg 直接解码 16kHz float32 PCM 送入本地 `faster-whisper`（绕过 PyAV 版本兼容问题），逐镜提取真实词级时间戳并保留剧本精准双语译文与拟声词。

---

## 三、作品目录规范（`works/<work_id>/`，已加入 `.gitignore`）

```text
works/<work_id>/
├── storyboard.json           # 唯一事实源（SSOT）
├── VIDEO.md                  # 由 video_md.py 编译的人类可读蓝图
├── state.json                # 云端批跑进度与断点续传状态
├── cu_report.json            # Colab CU 对账与 GPU 释放核验报告
├── cast/                     # 角色定妆照 (<id>.jpg) 与 Phase 0 声纹锚点 (<id>_voice.wav)
├── shots/
│   └── shot_XX/
│       ├── keyframe_start.jpg
│       ├── raw.mp4           # 引擎渲染原始片段
│       └── final.mp4         # （可选）二次精剪/标注后单镜成品
└── output/
    ├── studio.html           # 四页签统一审片台
    ├── final.mp4             # 最终成片（若开启字幕则含 ASS 硬字幕）
    ├── final_clean.mp4       # 无字幕纯净母版
    ├── subtitles.ass / .srt  # 外挂字幕文件
    └── postprocess_report.json
```
