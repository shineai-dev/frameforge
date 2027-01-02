# FrameForge MV & Audio-Driven Lip-Sync / Beat-Sync Workflow

> Read this document **only when creating an MV, singing performance, or beat-synced music video** (keeps non-MV sessions lightweight with 0 extra context overhead).

---

## 1. Pre-Planning: Beat-Snapped & Phrase-Safe Shot Cutting (0 CU)

Never cut an MV shot in the middle of a sung word or phrase. Before authoring `storyboard.json` shot durations:

1. Place the song in `works/<work_id>/` (e.g., `song.mp3` or `song.wav`) and set:
   ```json
   "audio": {
     "mode": "source_audio",
     "source_file": "song.mp3",
     "source_sfx_volume": 0.25,
     "subtitle_mode": "single",
     "subtitle_align": "whisper"
   }
   ```
2. Optional clean vocal stem (improves lip-sync accuracy): if you already have `works/<work_id>/stems/vocals.wav` (e.g., from `rea-video` ONNX UVR MDX-Net separation), `analyze-audio` and `slice-audio-guides` automatically prefer it for singing shots.
3. Run the lightweight local analyzer (0 CU, zero PyTorch — uses cached `faster-whisper` word timestamps + pure-NumPy BPM/beat onset detection):
   ```powershell
   python <SKILL_DIR>/scripts/video_remake.py analyze-audio --work works/<work_id> --audio works/<work_id>/song.mp3 --min-sec 4 --prefer-sec 7 --max-sec 9
   ```
   - Inspect `works/<work_id>/audio_analysis.json`:
     - **Vocal sections**: cut strictly at inter-phrase breathing gaps snapped to the nearest strong beat within ±150ms, with `recommended_audio_guide_mode: "slice_vocals"` and extracted `lyrics`.
     - **Instrumental intro / interlude / outro**: cut cleanly on bar/beat peaks (4–9s) with `recommended_audio_guide_mode: "slice_source_audio"` (or `"none"` for pure atmospheric shots).
4. Write the exact millisecond durations into both `shots[].duration_sec` and `shots[].target_duration_sec` (or pass `--apply` to update existing shots & slice automatically).

---

## 2. Per-Shot Audio Guide Slicing (`audio_guide`)

- Choose per-shot `audio_guide_mode`:
  - `slice_vocals`: singing / close-up lip-sync shots (prefers `stems/vocals.wav`, falls back to `audio.source_file`).
  - `slice_source_audio`: dance / rhythmic beat-sync shots.
  - `none`: pure B-roll / scenic / back-view shots where the model should act freely without audio lock.
  - `local_file`: custom per-shot audio clip.
- Run `python <SKILL_DIR>/scripts/video_remake.py slice-audio-guides --work works/<work_id>` (or click **"✂️ 仅拆分已开启的镜头"** / **"⚡ 全部开启并一键拆分"** in Studio Web UI) to generate 24kHz mono WAVs in `shots/<sid>/audio_guide.wav`.
- Cloud `official_proxy_runner.py` automatically uploads `{sid}_audio_guide.wav` and chains `LoadAudio` (node `97`) → `MiniMaxH3AddGuide(frame_idx=0, audio_vae=["4",0], audio=["97",0])` (node `98`) ahead of any end-frame lock (`frame_idx=-1`, node `96`) into `KSampler` (node `54`).

---

## 3. Gate 4 Final Assembly (Zero-Drift Full-Track Overlay)

- Regardless of which individual shots enabled `audio_guide`, `postprocess.py` always:
  1. Applies `setpts` exact millisecond alignment to `target_duration_sec` on each shot (zero cumulative drift across the entire song);
  2. Overlays the full studio-quality `audio.source_file` seamlessly across the entire MV;
  3. Runs `faster-whisper` **once** against the full `audio.source_file` (when `subtitle_align == "whisper"`) to align lyric subtitles cleanly.

---

## 4. Three MV Music Modes (`parody-cover-mv` Recipe)

Every MV project falls into one of **3 modes** (`audio.vocal_remix.mv_music_mode`):

1. **Mode 1 — `reuse_original`（完全复用原曲）**:
   - `vocal_remix.enabled = false`. Run `analyze-audio` locally (0 CU) on the original track to split shots cleanly on phrase gaps + beats, then proceed directly to keyframes & video rendering.
2. **Mode 2 — `remake_from_original`（基于原曲重新制曲，保留原曲节奏）**:
   - **Pre-split locally first (0 CU)**: Because melody-locked remaking preserves the original song's tempo & beat structure, you can still run `analyze-audio` on the original song locally to lock shot durations and design keyframes BEFORE booting Colab L4!
   - **3 Orthogonal Options → Automatic Engine Routing**:
     - `change_lyrics=true, change_voice=false, change_instrumental=false` → **🏆 S-Tier Default `colab_acemusic_flash_orig_inst`**: ACE-Music-V1-Flash `--cover` → `acemusic stop` (free ~20 GB VRAM) → `Mel-Band RoFormer Karaoke` (or `BS-RoFormer`) separates full-bodied original instrumental → `htdemucs_ft` extracts studio-clean Flash dry vocals → pure-NumPy 10ms onset cross-correlation auto-aligns offset/drift → FFmpeg `amix=normalize=0,alimiter=limit=0.96` full-level mix!
     - `change_voice=true, change_instrumental=false` → **`colab_soulx_singer_cover`**: SoulX-Singer note-level lyric/voice synthesis (`--control melody`, clones original singer or `cast/<id>_voice.wav`) + full-level `normalize=0` mix onto original instrumental.
     - `change_instrumental=true` → **`colab_acemusic_flash_cover`**: ACE-Music-V1-Flash 48kHz full-band re-arranged cover + `htdemucs_ft` dry vocals for lip-sync.
   - **Gate 3.2 Hot-Review on L4 (`--phase audio`)**: Audition Original vs New Cover vs Dry Vocals live in Studio Tab ③ before rendering video shots; once approved, `cover_song.wav` & `cover_vocals.wav` replace the audio track automatically for `--phase shots`.
3. **Mode 3 — `create_original_song`（从零自造原创歌曲）**:
   - **Boot GPU FIRST**: Because there is no existing beat grid yet, run Gate 3.2 `--phase audio` (`provider: "colab_acemusic_flash_song"`, `target_duration_sec`) to generate the 48kHz original song + dry vocals and confirm via Hot-Review **BEFORE** running `analyze-audio` to split shots and design keyframes!

---

## 7. High-Craft MV Karaoke & Animated Lyric Subtitles Reference (`ai_subtitle_enhance`)

When producing an MV that needs broadcast/anime-OP grade animated lyric subtitles (metallic gold gradients, thick outlines, outer glow, per-character karaoke sweep, beat-synced bounce, stardust particles, and optional pinyin/ruby sub-lines without re-rendering video shots), reference the companion repository **`onedollor/ai_subtitle_enhance`** (cloned locally alongside this repo at `../ai_subtitle_enhance`, upstream: https://github.com/onedollor/ai_subtitle_enhance):
1. **`tools/align_lyrics.py`**: Pinyin dynamic-programming alignment from raw `lyrics.txt` + ASR word timestamps → millisecond word-level JSON (supports `--fix '错词->正词'` overrides).
2. **`tools/build_hook.py`**: Converts word-level JSON into a `kara-templater` shader hook (styled CJK lyrics + optional pinyin sub-line + sweep/particles).
3. **`tools/render_hook.sh`**: Burns the karaoke shader onto `output/final_clean.mp4` via FFmpeg `libplacebo` (GPU or `CPU=1` Vulkan lavapipe), leaving untouched segments lossless.
4. **`docs/subtitles_kara_templater.md`**: Design notes and pitfall checklist for MV lyric timing and font installation.
