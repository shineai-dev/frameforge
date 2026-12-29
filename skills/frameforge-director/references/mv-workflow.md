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

## 4. Parody / Cover Vocal Remix MV (Keep Melody, Rewrite Lyrics via ACE-Step 1.5)

When the user wants to keep an original song's melody/arrangement while rewriting the lyrics (recipe `parody-cover-mv`):

1. **Step 1 — Separate & Rewrite Lyrics (0 CU, Local)**:
   - Run `video_remake.py separate-audio --work works/<wid> --mode local_onnx` (or choose `cloud_demucs` for 95-score L4 GPU separation during Gate 3.2).
   - Run `analyze-audio` on the original vocals to get per-phrase character counts & timestamps, then rewrite new lyrics (`audio.vocal_remix.lyrics`) matching each phrase's syllable/character count and rhyme scheme.
2. **Step 2 — Gate 3.2 Cloud L4 Hot-Review Confirmation (BEFORE rendering video shots!)**:
   - Upload & run with `--phase audio`: Colab L4 runs **ACE-Step 1.5 Cover/Repaint** (~15–20s) → `audio/cover_song.wav` + L4 Demucs stem extraction (~3–5s) → `audio/cover_vocals.wav`.
   - Enter the standard **2-min Hot-Review (`studio_start_review` + `doorbell_watch.py --once`)**: the user auditions **Original vs Cover Song vs New Vocals** live in Tab ③ (`🎤 原曲改词翻唱实时试听与热机确认`), and can click **🔁 标重唱** (`--phase audio --only-cover [--seed N]`) or set `repaint_start/repaint_end` for localized line fixes while the L4 GPU stays warm.
3. **Step 3 — Lip-Sync MV Shots**:
   - Once the cover song is approved, `sync_loop` has already wired `audio.source_audio_path = "audio/cover_song.wav"` and `audio.vocals_path = "audio/cover_vocals.wav"`. Run `analyze-audio --apply` + `slice-audio-guides`, bind singing shots to `h3_digital_human_lipsync`, and proceed to `--phase shots`!

---

## 7. High-Craft MV Karaoke & Animated Lyric Subtitles Reference (`ai_subtitle_enhance`)

When producing an MV that needs broadcast/anime-OP grade animated lyric subtitles (metallic gold gradients, thick outlines, outer glow, per-character karaoke sweep, beat-synced bounce, stardust particles, and optional pinyin/ruby sub-lines without re-rendering video shots), reference the companion repository **`onedollor/ai_subtitle_enhance`** (cloned locally alongside this repo at `../ai_subtitle_enhance`, upstream: https://github.com/onedollor/ai_subtitle_enhance):
1. **`tools/align_lyrics.py`**: Pinyin dynamic-programming alignment from raw `lyrics.txt` + ASR word timestamps → millisecond word-level JSON (supports `--fix '错词->正词'` overrides).
2. **`tools/build_hook.py`**: Converts word-level JSON into a `kara-templater` shader hook (styled CJK lyrics + optional pinyin sub-line + sweep/particles).
3. **`tools/render_hook.sh`**: Burns the karaoke shader onto `output/final_clean.mp4` via FFmpeg `libplacebo` (GPU or `CPU=1` Vulkan lavapipe), leaving untouched segments lossless.
4. **`docs/subtitles_kara_templater.md`**: Design notes and pitfall checklist for MV lyric timing and font installation.
