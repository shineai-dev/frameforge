# FrameForge Code-Driven Animation & Precision Overlay Workflow (0 CU)

> Read this document **only when a work uses `hyperframes`, `remotion`, `blender_3d`, `image_kenburns`, or structured `overlays[]`** (keeps standard AI-drama sessions lean with 0 extra token overhead).

---

## 1. Probe Available Local Engines
```powershell
python <SKILL_DIR>/scripts/code_engines.py probe
```

## 2. Three Code-Driven Engines (0 CU)

### A. HyperFrames (`video_provider: "hyperframes"`) — Exact Text, UI, Charts, Formulas & Three.js 3D White-Model Previs
- Author a deterministic HTML/CSS/SVG/GSAP/Three.js scene at `works/<id>/shots/<sid>/scene.html` (set `shots[].code_script` if using a custom path).
- **Zero-Blender Three.js 3D White-Model Previs**: Set `hyperframes_mode: "threejs_previs"` (or run `code_engines.py scaffold-threejs-previs --out works/<id>/shots/<sid>/scene.html`) to generate a browser-rendered 3D clay/white-model long-take previs without installing Blender, then slice via `video_remake.py slice-drive` for MiniMax-H3 `video_drive`!
- Implement `window.__ffSetTime(t)` (where `t` is seconds from `0.0` to `duration_sec`) so frame-by-frame capture is 100% deterministic at exact `fps` (never rely on wall-clock `requestAnimationFrame` alone).
- Runner automatically uses `hyperframes` CLI → Playwright deterministic capture → FFmpeg fallback.

### B. Precision Overlays (`video_provider: "remotion"` or `shots[].overlays[]` on ANY shot)
- Add structured `overlays[]` to any shot (`local_clip`, `colab_h3`, or `hyperframes`) for crisp circles, arrows, callout boxes, spotlights, and zooms with normalized `[0..1]` `target: { x, y, rx, ry }` and `[start_sec, end_sec]`:
  ```json
  "overlays": [
    { "type": "circle", "start_sec": 1.0, "end_sec": 3.5, "target": { "x": 0.62, "y": 0.44, "rx": 0.12, "ry": 0.12 }, "label": "关键参数" }
  ]
  ```
- Rendered locally at 0 CU into `shots/<sid>/final.mp4` via zero-Node Pillow + FFmpeg RGBA vector compositing (picked up automatically by `postprocess.py` ahead of `raw.mp4`).

### C. Blender Python 2D Grease Pencil & 3D Procedural Animation (`video_provider: "blender_3d"`)
- Scaffold a starter headless Blender 3.6/4.x script (`3d`, `2d_grease_pencil`, or `previs` white-model):
  ```powershell
  python <SKILL_DIR>/scripts/code_engines.py scaffold-blender --out works/<id>/shots/<sid>/scene.py --mode 2d_grease_pencil
  ```
- Edit `scene.py` to build 2D Grease Pencil drawings or 3D procedural geometry/cameras/lights, keeping `--out`, `--width`, `--height`, `--fps`, `--duration` CLI args intact.
- **3D White-Model Previs → `video_drive` Bridge**: Render a long continuous white-model previs clip with `mode="previs"`, slice it into 4–9s segments with `video_remake.py slice-drive`, and feed into MiniMax-H3 `h3_mode: "video_drive"` for 100% consistent camera & spatial choreography!

## 3. Render All Local Code & Overlay Shots
```powershell
python <SKILL_DIR>/scripts/code_engines.py render-work --work works/<id> [--only shot_01]
```
Or click **「💻 本地 0 算力渲染代码/标注镜头」** in FrameForge Studio Tab ③.
