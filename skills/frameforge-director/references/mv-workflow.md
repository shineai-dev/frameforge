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
