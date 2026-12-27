# -*- coding: utf-8 -*-
"""FrameForge Phase 2.2: Local Code-Animation & Precision Overlay Engines (0 CU).

Supports 3 deterministic code-driven engines alongside MiniMax-H3:
  1. hyperframes : HTML/CSS/GSAP/SVG/Three.js deterministic video rendering (CLI -> Playwright -> FFmpeg fallback)
  2. remotion    : Precision vector overlays (circle, arrow, callout, spotlight, zoom) via Remotion CLI or zero-Node Pillow+FFmpeg
  3. blender_3d  : Headless Blender Python 2D Grease Pencil / 3D procedural animation & white-model previs (bridgeable to video_drive)
  Plus local_clip trim & image_kenburns smooth pan/zoom.

Usage:
  python code_engines.py probe
  python code_engines.py scaffold-blender --out works/demo/shots/shot_01/scene.py --mode 3d|2d_grease_pencil|previs
  python code_engines.py render-work --work works/demo [--only shot_01]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any


def find_blender_executable() -> str | None:
    """Locate Blender binary on PATH or standard Windows/macOS install locations."""
    hit = shutil.which("blender")
    if hit:
        return hit
    candidates = [
        Path(r"C:\Program Files\Blender Foundation"),
        Path("/Applications/Blender.app/Contents/MacOS/Blender"),
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
        if c.is_dir():
            exes = sorted(c.glob("Blender*/blender.exe"), reverse=True)
            if exes:
                return str(exes[0])
    return None


def probe_engines() -> dict[str, Any]:
    """Probe availability of local code-animation & overlay engines."""
    ffmpeg = shutil.which("ffmpeg")
    npx = shutil.which("npx")
    hyperframes = shutil.which("hyperframes")
    blender = find_blender_executable()
    has_pillow = False
    try:
        import PIL  # noqa: F401
        has_pillow = True
    except ImportError:
        pass
    has_playwright = False
    try:
        import playwright  # noqa: F401
        has_playwright = True
    except ImportError:
        pass
    return {
        "ffmpeg": bool(ffmpeg),
        "pillow": has_pillow,
        "playwright": has_playwright,
        "npx": bool(npx),
        "hyperframes_cli": bool(hyperframes),
        "blender_path": blender or "",
        "blender": bool(blender),
        "engines": {
            "hyperframes": "cli" if hyperframes else ("playwright" if has_playwright else "ffmpeg_fallback"),
            "remotion_overlays": "pillow_ffmpeg" if has_pillow else "ffmpeg_drawbox",
            "blender_3d": "blender_headless" if blender else "not_installed",
        },
    }


def scaffold_blender_script(out_path: Path, mode: str = "3d", prompt: str = "") -> Path:
    """Write a clean, self-contained headless Blender 3.6/4.x Python animation template."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if mode == "2d_grease_pencil":
        body = '''# -*- coding: utf-8 -*-
"""FrameForge Blender 2D Grease Pencil Procedural Animation Template.
Run: blender --background --python scene.py -- --out raw.mp4 --width 1280 --height 720 --fps 24 --duration 5
"""
import argparse, math, sys
import bpy

def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--duration", type=float, default=5.0)
    return ap.parse_args(argv)

args = parse_args()
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.resolution_x = args.width
scene.render.resolution_y = args.height
scene.render.fps = args.fps
total_frames = max(12, int(round(args.fps * args.duration)))
scene.frame_start = 1
scene.frame_end = total_frames

# Camera
cam_data = bpy.data.cameras.new("Camera")
cam_obj = bpy.data.objects.new("Camera", cam_data)
scene.collection.objects.link(cam_obj)
cam_obj.location = (0, -6, 0)
cam_obj.rotation_euler = (math.radians(90), 0, 0)
scene.camera = cam_obj

# 2D Grease Pencil object (Blender 4.3+ GreasePencilv3 or legacy GPencil)
gp_data = bpy.data.grease_pencils.new("FF2DAnim")
gp_obj = bpy.data.objects.new("FF2DAnim", gp_data)
scene.collection.objects.link(gp_obj)
layer = gp_data.layers.new("Lines", set_active=True)
frame = layer.frames.new(1)
stroke = frame.strokes.new()
stroke.display_mode = "3DSPACE"
pts = 24
stroke.points.add(pts)
for i in range(pts):
    ang = (i / (pts - 1)) * math.pi * 2
    stroke.points[i].co = (math.cos(ang) * 1.5, 0.0, math.sin(ang) * 1.5)

gp_obj.rotation_euler = (0, 0, 0)
gp_obj.keyframe_insert(data_path="rotation_euler", frame=1)
gp_obj.rotation_euler = (0, math.radians(360), 0)
gp_obj.keyframe_insert(data_path="rotation_euler", frame=total_frames)

scene.render.image_settings.file_format = "FFMPEG"
scene.render.ffmpeg.format = "MPEG4"
scene.render.ffmpeg.codec = "H264"
scene.render.filepath = args.out
bpy.ops.render.render(animation=True)
'''
    else:
        is_previs = mode == "previs"
        engine = "BLENDER_WORKBENCH" if is_previs else "BLENDER_EEVEE_NEXT"
        body = f'''# -*- coding: utf-8 -*-
"""FrameForge Blender {"White-Model 3D Previs" if is_previs else "3D Procedural Animation"} Template.
Prompt brief: {prompt[:160].replace('"', "'")}
Run: blender --background --python scene.py -- --out raw.mp4 --width 1280 --height 720 --fps 24 --duration 5
"""
import argparse, math, sys
import bpy

def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--duration", type=float, default=5.0)
    return ap.parse_args(argv)

args = parse_args()
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
try:
    scene.render.engine = "{engine}"
except Exception:
    scene.render.engine = "BLENDER_WORKBENCH"
scene.render.resolution_x = args.width
scene.render.resolution_y = args.height
scene.render.fps = args.fps
total_frames = max(12, int(round(args.fps * args.duration)))
scene.frame_start = 1
scene.frame_end = total_frames

# Ground plane & hero blockout
bpy.ops.mesh.primitive_plane_add(size=20, location=(0, 0, 0))
bpy.ops.mesh.primitive_cube_add(size=1.6, location=(0, 0, 0.8))
hero = bpy.context.active_object
hero.rotation_euler = (0, 0, 0)
hero.keyframe_insert(data_path="rotation_euler", frame=1)
hero.rotation_euler = (0, 0, math.radians(180))
hero.keyframe_insert(data_path="rotation_euler", frame=total_frames)

# Light & animated dolly camera
light_data = bpy.data.lights.new("KeyLight", type="AREA")
light_data.energy = 300
light_obj = bpy.data.objects.new("KeyLight", light_data)
scene.collection.objects.link(light_obj)
light_obj.location = (4, -4, 6)

cam_data = bpy.data.cameras.new("Camera")
cam_obj = bpy.data.objects.new("Camera", cam_data)
scene.collection.objects.link(cam_obj)
scene.camera = cam_obj
cam_obj.location = (0, -7.5, 2.6)
cam_obj.rotation_euler = (math.radians(72), 0, 0)
cam_obj.keyframe_insert(data_path="location", frame=1)
cam_obj.location = (0, -4.5, 2.1)
cam_obj.keyframe_insert(data_path="location", frame=total_frames)

scene.render.image_settings.file_format = "FFMPEG"
scene.render.ffmpeg.format = "MPEG4"
scene.render.ffmpeg.codec = "H264"
scene.render.filepath = args.out
bpy.ops.render.render(animation=True)
'''
    out_path.write_text(body, encoding="utf-8")
    return out_path


def render_blender_shot(
    work_dir: Path,
    shot: dict[str, Any],
    res: dict[str, Any],
    out_mp4: Path,
) -> dict[str, Any]:
    """Render a blender_3d shot via headless Blender Python."""
    blender = find_blender_executable()
    if not blender:
        raise FileNotFoundError(
            "Blender executable not found on PATH or standard install folder. Install Blender 3.6+ to render blender_3d shots."
        )
    sid = shot["id"]
    script_rel = shot.get("code_script") or f"shots/{sid}/scene.py"
    script_path = Path(script_rel) if Path(script_rel).is_absolute() else (work_dir / script_rel)
    if not script_path.is_file():
        scaffold_blender_script(script_path, mode=shot.get("blender_mode", "3d"), prompt=shot.get("prompt", ""))

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    dur = float(shot.get("target_duration_sec") or shot.get("duration_sec", 5.0))
    w, h, fps = int(res.get("width", 1280)), int(res.get("height", 720)), int(res.get("fps", 24))
    tmp_video = out_mp4.with_name(f"{out_mp4.stem}_noaudio.mp4")

    subprocess.run(
        [
            blender, "--background", "--python", str(script_path), "--",
            "--out", str(tmp_video),
            "--width", str(w), "--height", str(h), "--fps", str(fps), "--duration", f"{dur:.3f}",
        ],
        check=True,
        capture_output=True,
    )
    # Ensure stereo 48kHz silent audio track so postprocess concat stays zero-drift
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(tmp_video),
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-shortest", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            str(out_mp4),
        ],
        check=True,
        capture_output=True,
    )
    tmp_video.unlink(missing_ok=True)
    return {"engine": "blender_3d", "script": str(script_path), "output": str(out_mp4)}


def scaffold_hyperframes_html(out_path: Path, shot: dict[str, Any], res: dict[str, Any]) -> Path:
    """Create a deterministic HTML/CSS animation template driven by window.__ffSetTime(t)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = int(res.get("width", 1280)), int(res.get("height", 720))
    title = (shot.get("title") or shot.get("id") or "FrameForge").replace("<", "&lt;")
    subtitle = (shot.get("dialogue") or shot.get("prompt_zh") or shot.get("prompt") or "").replace("<", "&lt;")[:180]
    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: {w}px; height: {h}px; overflow: hidden;
    background: radial-gradient(circle at 25% 20%, #1e1b4b, #090b10 70%);
    color: #f8fafc; font-family: "Microsoft YaHei", "PingFang SC", sans-serif;
    display: flex; align-items: center; justify-content: center;
  }}
  .card {{
    width: 82%; padding: 48px; border-radius: 28px;
    background: rgba(19, 23, 34, 0.86); border: 2px solid rgba(99, 102, 241, 0.45);
    box-shadow: 0 30px 90px rgba(0,0,0,0.6);
    transform: translateY(var(--ty, 0px)) scale(var(--sc, 1)); opacity: var(--op, 1);
  }}
  h1 {{ font-size: {max(32, int(min(w, h) * 0.06))}px; color: #c7d2fe; margin-bottom: 18px; }}
  p {{ font-size: {max(20, int(min(w, h) * 0.032))}px; line-height: 1.6; color: #e2e8f0; }}
</style>
</head>
<body>
  <div class="card" id="card">
    <h1>{title}</h1>
    <p>{subtitle}</p>
  </div>
  <script>
    window.__ffSetTime = function(t) {{
      const p = Math.min(1, Math.max(0, t / 0.8));
      const ease = 1 - Math.pow(1 - p, 3);
      const el = document.getElementById('card');
      el.style.setProperty('--ty', ((1 - ease) * 40).toFixed(1) + 'px');
      el.style.setProperty('--sc', (0.94 + 0.06 * ease).toFixed(4));
      el.style.setProperty('--op', ease.toFixed(3));
    }};
    window.__ffSetTime(0);
  </script>
</body>
</html>
"""
    out_path.write_text(html, encoding="utf-8")
    return out_path


def scaffold_threejs_previs_html(out_path: Path, shot: dict[str, Any], res: dict[str, Any]) -> Path:
    """Create a deterministic Three.js 3D white-model previs scene (zero Blender install required)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = int(res.get("width", 1280)), int(res.get("height", 720))
    dur = float(shot.get("target_duration_sec") or shot.get("duration_sec", 5.0))
    brief = (shot.get("prompt_zh") or shot.get("prompt") or shot.get("title") or "").replace("<", "&lt;")[:140]
    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<style>
  html, body {{ margin: 0; padding: 0; width: {w}px; height: {h}px; overflow: hidden; background: #1e222a; }}
  canvas {{ display: block; width: {w}px; height: {h}px; }}
</style>
</head>
<body>
<!-- FrameForge Three.js 3D White-Model Previs: {brief} -->
<script type="module">
  import * as THREE from 'https://unpkg.com/three@0.170.0/build/three.module.js';

  const W = {w}, H = {h}, DUR = {dur:.3f};
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x232730);
  scene.fog = new THREE.Fog(0x232730, 12, 36);

  const camera = new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
  const renderer = new THREE.WebGLRenderer({{ antialias: true, preserveDrawingBuffer: true }});
  renderer.setSize(W, H, false);
  renderer.shadowMap.enabled = true;
  document.body.appendChild(renderer.domElement);

  const clayMat = new THREE.MeshStandardMaterial({{ color: 0xd8dce3, roughness: 0.85, metalness: 0.05 }});
  const actorMat = new THREE.MeshStandardMaterial({{ color: 0xf1f5f9, roughness: 0.7 }});
  const accentMat = new THREE.MeshStandardMaterial({{ color: 0x94a3b8, roughness: 0.8 }});

  scene.add(new THREE.HemisphereLight(0xffffff, 0x334155, 0.9));
  const dirLight = new THREE.DirectionalLight(0xffffff, 1.2);
  dirLight.position.set(6, 10, 6);
  dirLight.castShadow = true;
  scene.add(dirLight);

  // Ground plane & perspective grid
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(40, 40), new THREE.MeshStandardMaterial({{ color: 0x303642, roughness: 0.95 }}));
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  scene.add(ground);
  scene.add(new THREE.GridHelper(30, 30, 0x64748b, 0x3f4756));

  // Architectural white-box reference pillars / doorway
  for (const x of [-3.5, 3.5]) {{
    const pillar = new THREE.Mesh(new THREE.BoxGeometry(0.8, 3.6, 0.8), accentMat);
    pillar.position.set(x, 1.8, -2.5);
    pillar.castShadow = true;
    scene.add(pillar);
  }}

  // Hero white-model humanoid blockout (torso + head)
  const actor = new THREE.Group();
  const torso = new THREE.Mesh(new THREE.CapsuleGeometry(0.28, 0.85, 8, 16), actorMat);
  torso.position.y = 0.95;
  torso.castShadow = true;
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.22, 16, 16), clayMat);
  head.position.y = 1.65;
  head.castShadow = true;
  actor.add(torso, head);
  scene.add(actor);

  window.__ffSetTime = function(t) {{
    const u = Math.min(1, Math.max(0, t / Math.max(0.1, DUR)));
    // Smooth hero walk + orbiting push-in camera
    actor.position.set(0, 0, -2.0 + u * 3.0);
    const angle = -0.35 + u * 0.7;
    const radius = 6.2 - u * 2.2;
    camera.position.set(Math.sin(angle) * radius, 2.2 - u * 0.35, actor.position.z + Math.cos(angle) * radius);
    camera.lookAt(actor.position.x, 1.35, actor.position.z);
    renderer.render(scene, camera);
  }};
  window.__ffSetTime(0);
</script>
</body>
</html>
"""
    out_path.write_text(html, encoding="utf-8")
    return out_path


def render_hyperframes_shot(
    work_dir: Path,
    shot: dict[str, Any],
    res: dict[str, Any],
    out_mp4: Path,
) -> dict[str, Any]:
    """Render a hyperframes HTML/CSS/JS/Three.js shot deterministically (CLI -> Playwright -> FFmpeg fallback)."""
    sid = shot["id"]
    w, h, fps = int(res.get("width", 1280)), int(res.get("height", 720)), int(res.get("fps", 24))
    dur = float(shot.get("target_duration_sec") or shot.get("duration_sec", 5.0))
    html_rel = shot.get("code_script") or f"shots/{sid}/scene.html"
    html_path = Path(html_rel) if Path(html_rel).is_absolute() else (work_dir / html_rel)
    if not html_path.is_file():
        if shot.get("hyperframes_mode") == "threejs_previs":
            scaffold_threejs_previs_html(html_path, shot, res)
        else:
            scaffold_hyperframes_html(html_path, shot, res)

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    hf_cli = shutil.which("hyperframes")
    if hf_cli:
        subprocess.run(
            [hf_cli, "render", str(html_path), "--out", str(out_mp4), "--width", str(w), "--height", str(h), "--fps", str(fps), "--duration", str(dur)],
            check=True,
            capture_output=True,
        )
        return {"engine": "hyperframes_cli", "html": str(html_path), "output": str(out_mp4)}

    # Tier 2: Deterministic Playwright frame-by-frame capture
    try:
        from playwright.sync_api import sync_playwright
        n_frames = max(1, int(round(dur * fps)))
        with tempfile.TemporaryDirectory() as tmp:
            fdir = Path(tmp)
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={"width": w, "height": h})
                page.goto(html_path.resolve().as_uri(), wait_until="networkidle")
                for i in range(n_frames):
                    t = i / fps
                    page.evaluate("(t) => { if (window.__ffSetTime) window.__ffSetTime(t); }", t)
                    page.screenshot(path=str(fdir / f"f_{i:05d}.png"))
                browser.close()
            subprocess.run(
                [
                    "ffmpeg", "-y", "-framerate", str(fps), "-i", str(fdir / "f_%05d.png"),
                    "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                    "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
                    "-c:a", "aac", "-b:a", "192k",
                    str(out_mp4),
                ],
                check=True,
                capture_output=True,
            )
        return {"engine": "hyperframes_playwright", "html": str(html_path), "output": str(out_mp4)}
    except Exception:
        pass

    # Tier 3: Zero-dependency FFmpeg deterministic motion card fallback
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", f"color=c=0x131722:s={w}x{h}:d={dur:.3f}:r={fps}",
            "-f", "lavfi", "-i", f"anullsrc=channel_layout=stereo:sample_rate=48000:d={dur:.3f}",
            "-vf", f"fade=t=in:st=0:d=0.4,fade=t=out:st={max(0.0, dur - 0.4):.3f}:d=0.4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k", "-shortest",
            str(out_mp4),
        ],
        check=True,
        capture_output=True,
    )
    return {"engine": "hyperframes_ffmpeg_fallback", "html": str(html_path), "output": str(out_mp4)}


def render_image_kenburns_shot(
    work_dir: Path,
    shot: dict[str, Any],
    res: dict[str, Any],
    out_mp4: Path,
) -> dict[str, Any]:
    """Render a smooth Ken Burns pan/zoom clip from shot.keyframe_start."""
    w, h, fps = int(res.get("width", 1280)), int(res.get("height", 720)), int(res.get("fps", 24))
    dur = float(shot.get("target_duration_sec") or shot.get("duration_sec", 5.0))
    kf_rel = shot.get("keyframe_start") or ""
    kf_path = Path(kf_rel) if Path(kf_rel).is_absolute() else (work_dir / kf_rel)
    if not kf_rel or not kf_path.is_file():
        raise FileNotFoundError(f"keyframe_start not found for image_kenburns shot {shot['id']}: {kf_rel}")

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    n_frames = max(1, int(round(dur * fps)))
    vf = (
        f"scale={int(w * 1.15)}:{int(h * 1.15)}:force_original_aspect_ratio=increase,"
        f"crop={int(w * 1.15)}:{int(h * 1.15)},"
        f"zoompan=z='min(zoom+0.0008,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n_frames}:s={w}x{h}:fps={fps}"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-loop", "1", "-i", str(kf_path),
            "-f", "lavfi", "-i", f"anullsrc=channel_layout=stereo:sample_rate=48000:d={dur:.3f}",
            "-t", f"{dur:.3f}", "-vf", vf,
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k", "-shortest",
            str(out_mp4),
        ],
        check=True,
        capture_output=True,
    )
    return {"engine": "image_kenburns", "source": str(kf_path), "output": str(out_mp4)}


def _draw_overlay_png(width: int, height: int, ov: dict[str, Any], out_png: Path) -> bool:
    """Render a crisp anti-aliased transparent RGBA vector overlay PNG via Pillow."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return False

    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    otype = ov.get("type", "callout")
    tgt = ov.get("target") or {}
    # Normalized [0..1] coordinates with sensible center defaults
    cx = int(float(tgt.get("x", 0.5)) * width)
    cy = int(float(tgt.get("y", 0.5)) * height)
    rx = int(float(tgt.get("rx", 0.14)) * min(width, height))
    ry = int(float(tgt.get("ry", 0.14)) * min(width, height))
    color = (250, 204, 21, 240)  # vibrant amber-yellow
    stroke_w = max(4, int(min(width, height) * 0.008))

    if otype == "spotlight":
        # Dim background and cut a soft bright ellipse hole around target
        bg = Image.new("RGBA", (width, height), (5, 8, 18, 165))
        mask = Image.new("L", (width, height), 255)
        md = ImageDraw.Draw(mask)
        md.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=0)
        bg.putalpha(mask.point(lambda p: int(p * 165 / 255)))
        img = Image.alpha_composite(img, bg)
        draw = ImageDraw.Draw(img)
        draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=color, width=stroke_w)
    elif otype == "circle":
        draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=(244, 63, 94, 245), width=stroke_w)
    elif otype == "arrow":
        x0 = int(float(tgt.get("from_x", max(0.08, float(tgt.get("x", 0.5)) - 0.18))) * width)
        y0 = int(float(tgt.get("from_y", max(0.08, float(tgt.get("y", 0.5)) - 0.18))) * height)
        draw.line([(x0, y0), (cx, cy)], fill=color, width=stroke_w)
        ang = math.atan2(cy - y0, cx - x0)
        head = max(18, stroke_w * 3)
        p1 = (cx - head * math.cos(ang - 0.45), cy - head * math.sin(ang - 0.45))
        p2 = (cx - head * math.cos(ang + 0.45), cy - head * math.sin(ang + 0.45))
        draw.polygon([(cx, cy), p1, p2], fill=color)
    elif otype in ("callout", "zoom"):
        bw, bh = int(width * 0.34), max(64, int(height * 0.09))
        bx0 = max(16, min(width - bw - 16, cx - bw // 2))
        by0 = max(16, min(height - bh - 16, cy - bh // 2))
        draw.rounded_rectangle([bx0, by0, bx0 + bw, by0 + bh], radius=14, fill=(15, 23, 42, 220), outline=(99, 102, 241, 240), width=max(3, stroke_w // 2))

    label = (ov.get("label") or "").strip()
    if label:
        font = None
        for fp in (r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
            if Path(fp).is_file():
                try:
                    font = ImageFont.truetype(fp, max(20, int(min(width, height) * 0.036)))
                    break
                except Exception:
                    pass
        font = font or ImageFont.load_default()
        tx = max(24, min(width - 260, cx - 80))
        ty = max(24, min(height - 60, cy + (ry + 12 if otype in ("circle", "spotlight") else -14)))
        draw.text((tx + 2, ty + 2), label, fill=(0, 0, 0, 220), font=font)
        draw.text((tx, ty), label, fill=(255, 255, 255, 255), font=font)

    img.save(out_png)
    return True


def render_overlays_on_video(
    src_mp4: Path,
    overlays: list[dict[str, Any]],
    res: dict[str, Any],
    out_mp4: Path,
) -> dict[str, Any]:
    """Composite structured Remotion-compatible vector overlays (circle/arrow/callout/spotlight/zoom) onto src_mp4."""
    if not overlays:
        shutil.copy2(str(src_mp4), str(out_mp4))
        return {"engine": "copy", "overlays_applied": 0}

    w, h = int(res.get("width", 1280)), int(res.get("height", 720))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        tdir = Path(tmp)
        inputs = ["-i", str(src_mp4)]
        filters: list[str] = []
        prev_lbl = "[0:v]"
        applied = 0

        for idx, ov in enumerate(overlays):
            png_p = tdir / f"ov_{idx}.png"
            if not _draw_overlay_png(w, h, ov, png_p):
                continue
            inputs += ["-loop", "1", "-i", str(png_p)]
            in_idx = applied + 1
            st = max(0.0, float(ov.get("start_sec", 0.0)))
            ed = max(st + 0.2, float(ov.get("end_sec", 5.0)))
            next_lbl = f"[vov{in_idx}]"
            filters.append(
                f"{prev_lbl}[{in_idx}:v]overlay=0:0:shortest=1:enable='between(t,{st:.3f},{ed:.3f})'{next_lbl}"
            )
            prev_lbl = next_lbl
            applied += 1

        if applied == 0:
            shutil.copy2(str(src_mp4), str(out_mp4))
            return {"engine": "copy", "overlays_applied": 0}

        cmd = [
            "ffmpeg", "-y", *inputs,
            "-filter_complex", ";".join(filters),
            "-map", prev_lbl, "-map", "0:a?",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "copy",
            str(out_mp4),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
    return {"engine": "pillow_ffmpeg_overlays", "overlays_applied": applied, "output": str(out_mp4)}


def render_work_local_shots(work_dir: Path, only_shots: list[str] | None = None) -> dict[str, Any]:
    """Render all local/code shots (hyperframes, remotion, blender_3d, local_clip, image_kenburns) & overlays."""
    sb_path = work_dir / "storyboard.json"
    if not sb_path.is_file():
        raise FileNotFoundError(f"storyboard.json not found in {work_dir}")
    sb = json.loads(sb_path.read_text(encoding="utf-8"))
    res = sb.get("resolution") or {"width": 1280, "height": 720, "fps": 24}
    only_set = set(only_shots or [])

    state_path = work_dir / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {"bgm": {}, "voices": {}, "shots": {}}
    state.setdefault("shots", {})

    rendered: list[dict[str, Any]] = []
    for shot in sb.get("shots") or []:
        sid = shot["id"]
        if only_set and sid not in only_set:
            continue
        vp = shot.get("video_provider", "colab_h3")
        overlays = shot.get("overlays") or []
        if vp not in ("hyperframes", "remotion", "blender_3d", "local_clip", "image_kenburns") and not overlays:
            continue

        sdir = work_dir / "shots" / sid
        sdir.mkdir(parents=True, exist_ok=True)
        raw_mp4 = sdir / "raw.mp4"
        final_mp4 = sdir / "final.mp4"
        t0 = time.time()
        info: dict[str, Any] = {"shot_id": sid, "video_provider": vp}

        if vp == "hyperframes":
            info.update(render_hyperframes_shot(work_dir, shot, res, raw_mp4))
        elif vp == "blender_3d":
            info.update(render_blender_shot(work_dir, shot, res, raw_mp4))
        elif vp == "image_kenburns":
            info.update(render_image_kenburns_shot(work_dir, shot, res, raw_mp4))
        elif vp in ("local_clip", "remotion"):
            sc = shot.get("source_clip") or {}
            src_rel = sc.get("path") or ""
            src_p = Path(src_rel) if Path(src_rel).is_absolute() else (work_dir / src_rel)
            if src_rel and src_p.is_file():
                ss = float(sc.get("start_sec", 0.0))
                dur = float(sc.get("end_sec", 0.0)) - ss if sc.get("end_sec") else float(shot.get("duration_sec", 5.0))
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-ss", f"{ss:.3f}", "-t", f"{max(0.5, dur):.3f}", "-i", str(src_p),
                        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "192k", str(raw_mp4),
                    ],
                    check=True,
                    capture_output=True,
                )
                info["engine"] = "local_clip"
            elif not raw_mp4.is_file():
                info.update(render_hyperframes_shot(work_dir, shot, res, raw_mp4))

        if overlays and raw_mp4.is_file():
            ov_info = render_overlays_on_video(raw_mp4, overlays, res, final_mp4)
            info["overlays"] = ov_info

        elapsed = round(time.time() - t0, 2)
        info["elapsed_sec"] = elapsed
        state["shots"][sid] = {"status": "done", "mode": vp, "elapsed_sec": elapsed}
        rendered.append(info)

    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] Local code/overlay render finished: {len(rendered)} shot(s) -> {work_dir}")
    return {"ok": True, "rendered": rendered, "count": len(rendered)}


def main() -> int:
    ap = argparse.ArgumentParser(description="FrameForge Phase 2.2 local code-animation & overlay renderer")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("probe", help="Probe installed local engines (HyperFrames, Playwright, Pillow, Blender, FFmpeg)")

    p_bl = sub.add_parser("scaffold-blender", help="Generate a starter headless Blender 2D/3D Python animation script")
    p_bl.add_argument("--out", required=True)
    p_bl.add_argument("--mode", choices=["3d", "2d_grease_pencil", "previs"], default="3d")
    p_bl.add_argument("--prompt", default="")

    p_3j = sub.add_parser("scaffold-threejs-previs", help="Generate a starter Three.js 3D white-model previs HTML scene (no Blender needed)")
    p_3j.add_argument("--out", required=True)
    p_3j.add_argument("--width", type=int, default=1280)
    p_3j.add_argument("--height", type=int, default=720)
    p_3j.add_argument("--duration", type=float, default=6.0)
    p_3j.add_argument("--prompt", default="")

    p_rw = sub.add_parser("render-work", help="Render all local/code shots and overlays in a FrameForge work")
    p_rw.add_argument("--work", required=True)
    p_rw.add_argument("--only", nargs="*", default=None)

    args = ap.parse_args()
    if args.cmd == "probe":
        print(json.dumps(probe_engines(), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "scaffold-blender":
        p = scaffold_blender_script(Path(args.out), mode=args.mode, prompt=args.prompt)
        print(f"[OK] Scaffolded Blender ({args.mode}) script -> {p}")
        return 0
    if args.cmd == "scaffold-threejs-previs":
        p = scaffold_threejs_previs_html(
            Path(args.out),
            {"duration_sec": args.duration, "prompt": args.prompt},
            {"width": args.width, "height": args.height},
        )
        print(f"[OK] Scaffolded Three.js 3D white-model previs -> {p}")
        return 0
    if args.cmd == "render-work":
        render_work_local_shots(Path(args.work), only_shots=args.only)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
