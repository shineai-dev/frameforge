import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  BGM_PROVIDER_LABELS,
  H3_MODE_LABELS,
  STATUS_LABELS,
  TRANSITION_ICONS,
  TRANSITION_LABELS,
  labelOf,
} from './labels';

function fileUrl(workId, relPath) {
  if (!relPath) return '';
  return `/api/works/${encodeURIComponent(workId)}/files/${relPath.split('/').map(encodeURIComponent).join('/')}`;
}

export default function TimelineView({
  workId,
  storyboard,
  state,
  assets,
  feedback,
  onSaveStoryboard,
  onResetItem,
  onAnnotate,
  onTriggerPostprocess,
  showToast,
}) {
  const shots = storyboard?.shots || [];
  const bgmSegments = storyboard?.bgm_segments || [];
  const castMap = useMemo(() => {
    const m = {};
    for (const c of storyboard?.cast || []) m[c.id] = c;
    return m;
  }, [storyboard]);

  // Compute exact timeline offsets for every shot
  const shotSpans = useMemo(() => {
    let cursor = 0;
    return shots.map((s, idx) => {
      const baseDur = Number(s.target_duration_sec || s.duration_sec || 6);
      const tIn = s.trim_start_sec != null ? Number(s.trim_start_sec) : 0;
      const tOut = s.trim_end_sec != null ? Number(s.trim_end_sec) : baseDur;
      const effDur = Math.max(0.5, tOut - tIn);
      const span = {
        shot: s,
        idx,
        start: cursor,
        end: cursor + effDur,
        dur: effDur,
        tIn,
        tOut,
        videoUrl: assets?.shot_videos?.[s.id] ? fileUrl(workId, assets.shot_videos[s.id]) : '',
        kfUrl: assets?.shot_keyframes?.[s.id] ? fileUrl(workId, assets.shot_keyframes[s.id]) : '',
        status: state?.shots?.[s.id]?.status || (assets?.shot_videos?.[s.id] ? 'done' : 'pending'),
        pendingFb: (feedback || []).filter((f) => f.target === s.id && f.status !== 'resolved').length,
      };
      cursor += effDur;
      return span;
    });
  }, [shots, assets, state, feedback, workId]);

  const totalDur = useMemo(() => (shotSpans.length ? shotSpans[shotSpans.length - 1].end : 0), [shotSpans]);
  const playableSpans = useMemo(() => shotSpans.filter((sp) => Boolean(sp.videoUrl)), [shotSpans]);

  // Playback state
  const videoRef = useRef(null);
  const preloadRef = useRef(null);
  const bgmAudioRef = useRef(null);
  const [activeIdx, setActiveIdx] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [localTime, setLocalTime] = useState(0);
  const isSourceAudio = Boolean(storyboard?.audio?.mode === 'source_audio' && assets?.has_source_audio);
  const [showLiveSub, setShowLiveSub] = useState(true);
  const [bgmEnabled, setBgmEnabled] = useState(true);
  const [bgmVol, setBgmVol] = useState(() => (isSourceAudio ? 0.85 : 0.25));
  const [videoVol, setVideoVol] = useState(() => (isSourceAudio ? 0.35 : 1.0));
  const [zoom, setZoom] = useState(1.0); // px scale

  // Inspector selection: { kind: 'shot' | 'bgm' | 'seam', id, idx }
  const [selected, setSelected] = useState(() => (shots[0] ? { kind: 'shot', id: shots[0].id, idx: 0 } : null));
  const [editDraft, setEditDraft] = useState(null);

  const curSpan = shotSpans[activeIdx] || shotSpans[0] || null;
  const globalTime = curSpan ? curSpan.start + Math.max(0, localTime - curSpan.tIn) : 0;

  // Find active BGM track (either full source_audio OR segmented bgm_segments)
  const activeBgm = useMemo(() => {
    if (isSourceAudio) {
      return { url: `/api/works/${encodeURIComponent(workId)}/source-audio`, segStart: 0, isSource: true, label: '整曲原音轨' };
    }
    if (!curSpan) return null;
    const seg = bgmSegments.find((b) => (b.shots || []).includes(curSpan.shot.id));
    if (seg && assets?.bgm_files?.[seg.id]) {
      const covered = shotSpans.filter((sp) => (seg.shots || []).includes(sp.shot.id));
      const segStart = covered.length ? covered[0].start : 0;
      return { url: fileUrl(workId, assets.bgm_files[seg.id]), segStart, isSource: false, label: seg.id };
    }
    return null;
  }, [isSourceAudio, curSpan, bgmSegments, assets, workId, shotSpans]);
  const activeBgmUrl = activeBgm?.url || '';

  const syncBgmAudio = (targetGlobalSec, shouldPlay) => {
    const a = bgmAudioRef.current;
    if (!a || !activeBgmUrl) return;
    a.volume = bgmEnabled ? bgmVol : 0;
    const rawOffset = Math.max(0, targetGlobalSec - (activeBgm?.segStart || 0));
    const applySeekAndPlay = () => {
      try {
        const dur = Number.isFinite(a.duration) && a.duration > 0 ? a.duration : 0;
        const target = dur > 0 ? (activeBgm?.isSource ? Math.min(rawOffset, Math.max(0, dur - 0.1)) : rawOffset % dur) : rawOffset;
        if (Math.abs(a.currentTime - target) > 0.25) {
          a.currentTime = target;
        }
      } catch { /* ignore */ }
      if (shouldPlay && bgmEnabled) {
        a.play().catch(() => {});
      } else {
        a.pause();
      }
    };
    if (a.readyState >= 1) {
      applySeekAndPlay();
    } else {
      a.addEventListener('loadedmetadata', applySeekAndPlay, { once: true });
    }
  };

  // Compute live CSS subtitle overlay text for current playback time
  const liveSubtitle = useMemo(() => {
    if (!curSpan) return null;
    const s = curSpan.shot;
    if (Array.isArray(s.subtitles) && s.subtitles.length > 0) {
      const hit = s.subtitles.find((c) => localTime >= Number(c.start || 0) && localTime <= Number(c.end || curSpan.dur));
      if (hit) {
        return {
          en: hit.en || '',
          zh: (hit.zh || hit.text || '').replace(/\\N/g, '\n'),
          emphasis: hit.style === 'emphasis',
        };
      }
      return null;
    }
    if (s.dialogue) {
      return { en: '', zh: s.dialogue, emphasis: false };
    }
    return null;
  }, [curSpan, localTime]);

  // Sync inspector draft when selection or storyboard changes
  useEffect(() => {
    if (!selected) return;
    if (selected.kind === 'shot' || selected.kind === 'seam') {
      const s = shots[selected.idx];
      if (s) setEditDraft(structuredClone(s));
    } else if (selected.kind === 'bgm') {
      const b = bgmSegments[selected.idx];
      if (b) setEditDraft(structuredClone(b));
    }
  }, [selected, storyboard]);

  // Sync BGM & video volumes live
  useEffect(() => {
    if (bgmAudioRef.current) {
      bgmAudioRef.current.volume = bgmEnabled ? bgmVol : 0;
      if (!bgmEnabled) bgmAudioRef.current.pause();
      else if (isPlaying && activeBgmUrl) syncBgmAudio(globalTime, true);
    }
  }, [bgmEnabled, bgmVol]);

  useEffect(() => {
    if (videoRef.current) {
      videoRef.current.volume = videoVol;
    }
  }, [videoVol, activeIdx]);

  // Preload next playable shot video for near-zero gap switching
  const nextPlayableSpan = useMemo(() => {
    for (let i = activeIdx + 1; i < shotSpans.length; i += 1) {
      if (shotSpans[i].videoUrl) return shotSpans[i];
    }
    return null;
  }, [activeIdx, shotSpans]);

  // Jump to specific shot index & optionally play
  const jumpToShot = (idx, autoPlay = true) => {
    const sp = shotSpans[idx];
    if (!sp) return;
    setActiveIdx(idx);
    setSelected({ kind: 'shot', id: sp.shot.id, idx });
    setLocalTime(sp.tIn);
    if (sp.videoUrl && autoPlay) {
      setIsPlaying(true);
    } else {
      setIsPlaying(false);
    }
  };

  // Load video source when activeIdx changes
  useEffect(() => {
    const v = videoRef.current;
    if (!v || !curSpan || !curSpan.videoUrl) return;
    const onLoaded = () => {
      v.volume = videoVol;
      if (curSpan.tIn > 0) {
        try { v.currentTime = curSpan.tIn; } catch { /* ignore */ }
      }
      if (isPlaying) {
        v.play().catch(() => {});
        syncBgmAudio(curSpan.start, true);
      } else {
        syncBgmAudio(curSpan.start, false);
      }
    };
    v.addEventListener('loadedmetadata', onLoaded, { once: true });
    v.load();
    return () => v.removeEventListener('loadedmetadata', onLoaded);
  }, [activeIdx, curSpan?.videoUrl]);

  const togglePlay = () => {
    const v = videoRef.current;
    if (!curSpan?.videoUrl) {
      if (playableSpans.length > 0) {
        jumpToShot(playableSpans[0].idx, true);
      } else {
        showToast('尚无已渲染的分镜视频可连播');
      }
      return;
    }
    if (isPlaying) {
      v?.pause();
      bgmAudioRef.current?.pause();
      setIsPlaying(false);
    } else {
      if (v) v.volume = videoVol;
      v?.play().catch(() => {});
      syncBgmAudio(globalTime, true);
      setIsPlaying(true);
    }
  };

  const advanceToNextPlayable = () => {
    if (nextPlayableSpan) {
      setActiveIdx(nextPlayableSpan.idx);
      setLocalTime(nextPlayableSpan.tIn);
      setIsPlaying(true);
    } else {
      setIsPlaying(false);
      bgmAudioRef.current?.pause();
    }
  };

  const handleTimeUpdate = () => {
    const v = videoRef.current;
    if (!v || !curSpan) return;
    setLocalTime(v.currentTime);
    if (curSpan.shot.trim_end_sec != null && v.currentTime >= curSpan.tOut - 0.04) {
      v.pause();
      advanceToNextPlayable();
    }
  };

  const saveInspectorEdit = async () => {
    if (!selected || !editDraft) return;
    const nextSb = structuredClone(storyboard);
    if (selected.kind === 'shot' || selected.kind === 'seam') {
      nextSb.shots[selected.idx] = editDraft;
    } else if (selected.kind === 'bgm') {
      nextSb.bgm_segments[selected.idx] = editDraft;
    }
    await onSaveStoryboard(nextSb);
    showToast('属性修改已保存到服务端！');
  };

  const pxPerSec = 42 * zoom;
  const trackWidthPx = Math.max(680, Math.round(totalDur * pxPerSec) + 40);

  return (
    <div className="space-y-4">
      {/* TOP SPLIT: Left Live Continuous Monitor + Right Context Inspector */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* LEFT: Instant Continuous Multi-Shot Monitor (NO FFmpeg needed!) */}
        <div className="lg:col-span-7 rounded-2xl bg-[#131722] border border-slate-800 p-4 flex flex-col gap-3">
          <div className="flex items-center justify-between gap-2 flex-wrap text-xs">
            <div className="flex items-center gap-2">
              <span className="font-semibold text-white">实时无缝连播监视器</span>
              <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                {playableSpans.length}/{shotSpans.length} 镜可连播（无需 FFmpeg）
              </span>
            </div>
            <div className="flex items-center gap-3 text-slate-300">
              <label className="flex items-center gap-1 cursor-pointer">
                <input type="checkbox" checked={showLiveSub} onChange={(e) => setShowLiveSub(e.target.checked)} />
                <span>模拟字幕</span>
              </label>
              {activeBgmUrl && (
                <label className="flex items-center gap-1 cursor-pointer">
                  <input type="checkbox" checked={bgmEnabled} onChange={(e) => setBgmEnabled(e.target.checked)} />
                  <span>叠播 BGM</span>
                </label>
              )}
            </div>
          </div>

          {/* Monitor Screen */}
          <div className="relative h-[320px] sm:h-[360px] rounded-xl bg-black border border-slate-800 flex items-center justify-center overflow-hidden">
            {curSpan?.videoUrl ? (
              <video
                ref={videoRef}
                src={curSpan.videoUrl}
                onTimeUpdate={handleTimeUpdate}
                onEnded={advanceToNextPlayable}
                onClick={togglePlay}
                className="w-full h-full object-contain cursor-pointer"
              />
            ) : curSpan?.kfUrl ? (
              <div className="relative w-full h-full flex items-center justify-center">
                <img src={curSpan.kfUrl} alt={curSpan.shot.id} className="w-full h-full object-contain opacity-80" />
                <span className="absolute top-3 left-3 px-2.5 py-1 rounded-full bg-black/75 text-xs text-amber-300 border border-amber-500/40">
                  {curSpan.shot.id} 尚未渲染视频（当前预览首帧）
                </span>
              </div>
            ) : (
              <span className="text-xs text-slate-500">当前分镜暂无可预览画面</span>
            )}

            {/* Live CSS Subtitle Overlay */}
            {showLiveSub && liveSubtitle && (
              <div className="pointer-events-none absolute bottom-4 inset-x-4 flex flex-col items-center text-center">
                {liveSubtitle.en && (
                  <div className="px-2.5 py-0.5 rounded bg-black/65 text-[11px] text-slate-200 mb-0.5 max-w-[90%]">
                    {liveSubtitle.en}
                  </div>
                )}
                {liveSubtitle.zh && (
                  <div
                    className={`px-3 py-1 rounded bg-black/70 whitespace-pre-line max-w-[92%] font-semibold ${
                      liveSubtitle.emphasis ? 'text-amber-300 text-base' : 'text-white text-sm'
                    }`}
                  >
                    {liveSubtitle.zh}
                  </div>
                )}
              </div>
            )}

            {/* Hidden Preloader + Synced BGM Audio */}
            {nextPlayableSpan && (
              <video ref={preloadRef} src={nextPlayableSpan.videoUrl} preload="auto" muted className="hidden" />
            )}
            {activeBgmUrl && <audio ref={bgmAudioRef} src={activeBgmUrl} loop={!activeBgm?.isSource} preload="auto" className="hidden" />}
          </div>

          {/* Transport Bar */}
          <div className="flex items-center justify-between gap-3 flex-wrap">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => jumpToShot(Math.max(0, activeIdx - 1), isPlaying)}
                className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 cursor-pointer"
              >
                ⏮ 上一镜
              </button>
              <button
                type="button"
                onClick={togglePlay}
                className="px-4 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white cursor-pointer"
              >
                {isPlaying ? '⏸ 暂停连播' : '▶ 从当前镜连播'}
              </button>
              <button
                type="button"
                onClick={() => jumpToShot(Math.min(shotSpans.length - 1, activeIdx + 1), isPlaying)}
                className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 cursor-pointer"
              >
                下一镜 ⏭
              </button>
            </div>
            <div className="flex items-center gap-3 text-xs text-slate-300 font-mono flex-wrap">
              <span>{curSpan?.shot?.id || '—'}</span>
              <span>{globalTime.toFixed(1)}s / {totalDur.toFixed(1)}s</span>
              <label className="flex items-center gap-1 font-sans text-[11px] text-slate-400">
                <span>原声</span>
                <input
                  type="range"
                  min="0"
                  max="1"
                  step="0.05"
                  value={videoVol}
                  onChange={(e) => setVideoVol(Number(e.target.value))}
                  className="w-14"
                />
              </label>
              {activeBgmUrl && bgmEnabled && (
                <label className="flex items-center gap-1 font-sans text-[11px] text-emerald-300">
                  <span>BGM</span>
                  <input
                    type="range"
                    min="0"
                    max="1"
                    step="0.05"
                    value={bgmVol}
                    onChange={(e) => setBgmVol(Number(e.target.value))}
                    className="w-14"
                  />
                </label>
              )}
            </div>
          </div>
        </div>

        {/* RIGHT: Context-Aware Inspector Panel (CapCut / DaVinci style) */}
        <div className="lg:col-span-5 rounded-2xl bg-[#131722] border border-slate-800 p-4 flex flex-col gap-3 max-h-[470px] overflow-y-auto">
          {!selected || !editDraft ? (
            <div className="text-xs text-slate-500 py-16 text-center">点击下方时间轴中的任意分镜、转场图标或 BGM 块，在此直接查看并编辑属性</div>
          ) : selected.kind === 'bgm' ? (
            <div className="space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-emerald-300">🎵 属性检查器 · {editDraft.id}</h3>
                {assets?.bgm_files?.[editDraft.id] && (
                  <button
                    type="button"
                    onClick={() => onResetItem('bgm', editDraft.id)}
                    className="px-2 py-1 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30 cursor-pointer"
                  >
                    标记重生成
                  </button>
                )}
              </div>
              {assets?.bgm_files?.[editDraft.id] ? (
                <audio controls className="w-full h-9" src={fileUrl(workId, assets.bgm_files[editDraft.id])} />
              ) : (
                <div className="rounded-lg bg-slate-900 border border-slate-800 p-2.5 text-slate-400">
                  {editDraft.provider === 'colab_acestep'
                    ? '此段 BGM 将在云端渲染阶段（阶段 1）自动生成。'
                    : '尚未生成音频文件。'}
                </div>
              )}
              <div>
                <label className="block text-slate-400 mb-1">配乐方案</label>
                <select
                  value={editDraft.provider || 'local_catalog'}
                  onChange={(e) => setEditDraft({ ...editDraft, provider: e.target.value })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                >
                  {Object.entries(BGM_PROVIDER_LABELS).filter(([k]) => k !== 'none').map(([k, v]) => (
                    <option key={k} value={k}>{v}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-slate-400 mb-1">音量：{Math.round((editDraft.volume ?? 0.18) * 100)}%</label>
                <input
                  type="range"
                  min="0"
                  max="1"
                  step="0.02"
                  value={editDraft.volume ?? 0.18}
                  onChange={(e) => setEditDraft({ ...editDraft, volume: Number(e.target.value) })}
                  className="w-full"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">风格描述</label>
                <textarea
                  rows={3}
                  value={editDraft.description || ''}
                  onChange={(e) => setEditDraft({ ...editDraft, description: e.target.value })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                />
              </div>
              <div className="flex gap-2">
                <button type="button" onClick={saveInspectorEdit} className="flex-1 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-semibold cursor-pointer">
                  保存 BGM 修改
                </button>
                <button type="button" onClick={() => onAnnotate(editDraft.id)} className="px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-indigo-300 border border-slate-700 cursor-pointer">
                  批注
                </button>
              </div>
            </div>
          ) : (
            <div className="space-y-3 text-xs">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-indigo-300 truncate">
                  {selected.kind === 'seam' ? `⚡ 切点转场 · ${editDraft.id} 之后` : `🎬 属性检查器 · ${editDraft.id}`}
                </h3>
                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => onAnnotate(editDraft.id)}
                    className="px-2 py-1 rounded bg-indigo-600/20 text-indigo-300 border border-indigo-500/30 cursor-pointer"
                  >
                    批注重抽
                  </button>
                  {assets?.shot_videos?.[editDraft.id] && (
                    <button
                      type="button"
                      onClick={() => onResetItem('shots', editDraft.id)}
                      className="px-2 py-1 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30 cursor-pointer"
                    >
                      标待重抽
                    </button>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-slate-400 mb-1">出镜转场方式</label>
                  <select
                    value={editDraft.transition_out || 'cut'}
                    onChange={(e) => setEditDraft({ ...editDraft, transition_out: e.target.value })}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2 py-1.5 text-slate-100"
                  >
                    {Object.entries(TRANSITION_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">H3 驱动模式</label>
                  <select
                    value={editDraft.h3_mode || 'ref2va'}
                    onChange={(e) => setEditDraft({ ...editDraft, h3_mode: e.target.value })}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2 py-1.5 text-slate-100"
                  >
                    {Object.entries(H3_MODE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-slate-400 mb-1">裁切入点 (秒)</label>
                  <input
                    type="number"
                    step="0.1"
                    min="0"
                    value={editDraft.trim_start_sec ?? ''}
                    placeholder="0.0"
                    onChange={(e) => setEditDraft({ ...editDraft, trim_start_sec: e.target.value === '' ? undefined : Number(e.target.value) })}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">裁切出点 (秒 · 切在收势帧)</label>
                  <input
                    type="number"
                    step="0.1"
                    min="0.1"
                    value={editDraft.trim_end_sec ?? ''}
                    placeholder={`${editDraft.duration_sec}`}
                    onChange={(e) => setEditDraft({ ...editDraft, trim_end_sec: e.target.value === '' ? undefined : Number(e.target.value) })}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                  />
                </div>
              </div>

              <div>
                <label className="block text-slate-400 mb-1">台词 / 字幕</label>
                <input
                  value={editDraft.dialogue || ''}
                  onChange={(e) => setEditDraft({ ...editDraft, dialogue: e.target.value })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                />
              </div>

              <div>
                <label className="block text-slate-400 mb-1">机位与运镜</label>
                <input
                  value={editDraft.camera || ''}
                  onChange={(e) => setEditDraft({ ...editDraft, camera: e.target.value })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                />
              </div>

              <div>
                <label className="block text-slate-400 mb-1">导演提示词（Prompt）</label>
                <textarea
                  rows={3}
                  value={editDraft.prompt || ''}
                  onChange={(e) => setEditDraft({ ...editDraft, prompt: e.target.value })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                />
              </div>

              <div className="flex gap-2">
                <button type="button" onClick={saveInspectorEdit} className="flex-1 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-semibold cursor-pointer">
                  保存分镜修改
                </button>
                {selected.kind === 'seam' && onTriggerPostprocess && (
                  <button
                    type="button"
                    onClick={async () => {
                      await saveInspectorEdit();
                      onTriggerPostprocess();
                    }}
                    className="px-3 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-medium cursor-pointer"
                  >
                    保存并 0 CU 重合成
                  </button>
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* BOTTOM: 5-Track NLE Multi-Track Timeline */}
      <div className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-3">
        <div className="flex items-center justify-between gap-2 flex-wrap text-xs">
          <div className="flex items-center gap-3">
            <strong className="text-white text-sm">多轨全景时间轴（NLE Timeline）</strong>
            <span className="flex items-center gap-1 text-emerald-300"><span className="w-2 h-2 rounded-full bg-emerald-400 inline-block" />已完成</span>
            <span className="flex items-center gap-1 text-sky-300"><span className="w-2 h-2 rounded-full bg-sky-400 inline-block" />渲染中</span>
            <span className="flex items-center gap-1 text-slate-400"><span className="w-2 h-2 rounded-full bg-slate-600 inline-block" />待生成</span>
          </div>
          <div className="flex items-center gap-2 text-slate-400">
            <span>缩放</span>
            <input type="range" min="0.6" max="2.4" step="0.2" value={zoom} onChange={(e) => setZoom(Number(e.target.value))} className="w-24" />
            <span className="font-mono text-slate-200">{zoom.toFixed(1)}x</span>
          </div>
        </div>

        <div className="overflow-x-auto pb-2">
          <div className="relative select-none" style={{ width: `${trackWidthPx + 96}px` }}>
            {/* Playhead vertical red line */}
            <div
              className="pointer-events-none absolute top-0 bottom-0 w-0.5 bg-rose-500 z-30"
              style={{ left: `${96 + Math.round(globalTime * pxPerSec)}px` }}
            >
              <div className="w-2.5 h-2.5 -ml-1 rounded-full bg-rose-500" />
            </div>

            {/* Ruler */}
            <div className="flex items-center h-6 border-b border-slate-800 text-[10px] text-slate-500 font-mono">
              <div className="w-24 shrink-0 px-2">时间标尺</div>
              <div className="relative flex-1 h-full">
                {Array.from({ length: Math.ceil(totalDur / 5) + 1 }, (_, i) => i * 5).map((sec) => (
                  <span key={sec} className="absolute top-1 border-l border-slate-700 pl-1" style={{ left: `${sec * pxPerSec}px` }}>
                    {sec}s
                  </span>
                ))}
              </div>
            </div>

            {/* Track 1: Highlights / Moments */}
            <div className="flex items-center h-9 border-b border-slate-800/70">
              <div className="w-24 shrink-0 px-2 text-[11px] text-amber-300 font-medium">★ 高光轨</div>
              <div className="relative flex-1 h-full">
                {(storyboard?.moments || []).map((m, i) => {
                  const sp = shotSpans.find((x) => x.shot.id === m.shot_id);
                  if (!sp) return null;
                  return (
                    <button
                      key={i}
                      type="button"
                      onClick={() => jumpToShot(sp.idx, false)}
                      title={m.description || m.label}
                      className="absolute top-1.5 px-2 py-0.5 rounded-full bg-amber-500/20 border border-amber-500/50 text-[10px] text-amber-200 truncate max-w-[140px] cursor-pointer"
                      style={{ left: `${sp.start * pxPerSec + 4}px` }}
                    >
                      ★ {m.label}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Track 2: Video Shots + Seam Transition Buttons */}
            <div className="flex items-center h-20 border-b border-slate-800/70 bg-slate-950/40">
              <div className="w-24 shrink-0 px-2 text-[11px] text-indigo-300 font-medium">🎬 视频轨</div>
              <div className="relative flex-1 h-full">
                {shotSpans.map((sp) => {
                  const w = Math.max(54, Math.round(sp.dur * pxPerSec) - 4);
                  const isSel = selected?.id === sp.shot.id && selected?.kind === 'shot';
                  const isActive = activeIdx === sp.idx;
                  const statusBorder =
                    sp.status === 'done' || sp.status === 'skipped_resume'
                      ? 'border-emerald-500/60'
                      : sp.status === 'running'
                        ? 'border-sky-400 animate-pulse'
                        : 'border-slate-700';
                  return (
                    <React.Fragment key={sp.shot.id}>
                      <div
                        onClick={() => jumpToShot(sp.idx, false)}
                        className={`absolute top-1.5 h-[68px] rounded-xl overflow-hidden border-2 cursor-pointer transition flex flex-col justify-between p-1.5 ${
                          isSel || isActive ? 'border-indigo-400 ring-2 ring-indigo-500/40 bg-indigo-950/50' : `${statusBorder} bg-slate-900/90 hover:border-indigo-400/70`
                        }`}
                        style={{ left: `${sp.start * pxPerSec}px`, width: `${w}px` }}
                      >
                        {sp.kfUrl && (
                          <img src={sp.kfUrl} alt="" className="absolute inset-0 w-full h-full object-cover opacity-25 pointer-events-none" />
                        )}
                        <div className="relative z-10 flex items-center justify-between gap-1 text-[10px]">
                          <span className="font-mono font-bold text-white truncate">
                            {sp.shot.id}{sp.shot.representative ? ' ⭐' : ''}{(sp.shot.audio_guide || (sp.shot.audio_guide_mode && sp.shot.audio_guide_mode !== 'none')) ? ' 🎤' : ''}
                          </span>
                          <span className="px-1 rounded bg-black/70 text-slate-200 shrink-0">{sp.dur.toFixed(1)}s</span>
                        </div>
                        <div className="relative z-10 flex items-center justify-between gap-1 text-[10px]">
                          <span className="text-slate-200 truncate">{sp.shot.title}</span>
                          <span
                            className={`px-1 rounded shrink-0 ${
                              sp.status === 'done' || sp.status === 'skipped_resume'
                                ? 'bg-emerald-600/80 text-white'
                                : sp.status === 'running'
                                  ? 'bg-sky-500 text-black'
                                  : 'bg-slate-800 text-slate-400'
                            }`}
                          >
                            {labelOf(STATUS_LABELS, sp.status)}
                          </span>
                        </div>
                        {sp.pendingFb > 0 && (
                          <span className="absolute top-1 right-1 z-20 px-1 rounded-full bg-amber-400 text-black text-[9px] font-bold">
                            {sp.pendingFb}
                          </span>
                        )}
                      </div>

                      {/* Clickable Transition Seam Square between Shot i and Shot i+1 */}
                      {sp.idx < shotSpans.length - 1 && (
                        <button
                          type="button"
                          title={`切点转场：${labelOf(TRANSITION_LABELS, sp.shot.transition_out || 'cut')}（点击修改）`}
                          onClick={(e) => {
                            e.stopPropagation();
                            setSelected({ kind: 'seam', id: sp.shot.id, idx: sp.idx });
                          }}
                          className={`absolute top-6 z-20 w-5 h-5 -ml-2.5 rounded-md border text-[10px] font-bold flex items-center justify-center cursor-pointer transition ${
                            selected?.kind === 'seam' && selected?.idx === sp.idx
                              ? 'bg-indigo-500 border-white text-white scale-110'
                              : 'bg-slate-900 border-slate-600 text-slate-200 hover:border-indigo-400'
                          }`}
                          style={{ left: `${sp.end * pxPerSec}px` }}
                        >
                          {TRANSITION_ICONS[sp.shot.transition_out || 'cut'] || '|'}
                        </button>
                      )}
                    </React.Fragment>
                  );
                })}
              </div>
            </div>

            {/* Track 3: Voices / Cast Locks */}
            <div className="flex items-center h-10 border-b border-slate-800/70">
              <div className="w-24 shrink-0 px-2 text-[11px] text-sky-300 font-medium">🎙 声纹轨</div>
              <div className="relative flex-1 h-full">
                {shotSpans.map((sp) => {
                  const w = Math.max(54, Math.round(sp.dur * pxPerSec) - 4);
                  const refs = sp.shot.cast_refs || [];
                  return (
                    <div
                      key={sp.shot.id}
                      onClick={() => jumpToShot(sp.idx, false)}
                      className="absolute top-1.5 h-7 rounded-lg bg-sky-950/40 border border-sky-800/50 px-1.5 flex items-center gap-1 overflow-hidden cursor-pointer"
                      style={{ left: `${sp.start * pxPerSec}px`, width: `${w}px` }}
                    >
                      {refs.length === 0 ? (
                        <span className="text-[10px] text-slate-600">无绑定角色</span>
                      ) : (
                        refs.map((cid) => {
                          const hasV = Boolean(assets?.cast_voices?.[cid]);
                          return (
                            <span
                              key={cid}
                              className={`text-[10px] px-1.5 py-0.5 rounded truncate ${
                                hasV ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-800 text-slate-300'
                              }`}
                            >
                              {castMap[cid]?.name || cid}{hasV ? ' ✓' : ''}
                            </span>
                          );
                        })
                      )}
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Track 4: Subtitles / Dialogue */}
            <div className="flex items-center h-10 border-b border-slate-800/70">
              <div className="w-24 shrink-0 px-2 text-[11px] text-slate-300 font-medium">💬 字幕轨</div>
              <div className="relative flex-1 h-full">
                {shotSpans.map((sp) => {
                  const w = Math.max(54, Math.round(sp.dur * pxPerSec) - 4);
                  const txt = sp.shot.dialogue || (sp.shot.subtitles?.[0]?.zh) || (sp.shot.subtitles?.[0]?.text) || '';
                  return (
                    <div
                      key={sp.shot.id}
                      onClick={() => jumpToShot(sp.idx, false)}
                      title={txt}
                      className="absolute top-1.5 h-7 rounded-lg bg-slate-900/80 border border-slate-800 px-2 flex items-center text-[10px] text-slate-300 truncate cursor-pointer"
                      style={{ left: `${sp.start * pxPerSec}px`, width: `${w}px` }}
                    >
                      {txt || <span className="text-slate-600">（无台词）</span>}
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Track 5: Segmented BGM */}
            <div className="flex items-center h-11">
              <div className="w-24 shrink-0 px-2 text-[11px] text-emerald-300 font-medium">🎵 BGM 轨</div>
              <div className="relative flex-1 h-full">
                {bgmSegments.length === 0 ? (
                  <div className="h-full flex items-center px-2 text-[11px] text-slate-500">
                    {storyboard?.audio?.mode === 'source_audio'
                      ? '保留参考片原音轨（source_audio）'
                      : '无额外背景音乐（仅使用原生人声与环境音效）'}
                  </div>
                ) : (
                  bgmSegments.map((b, bIdx) => {
                    const covered = shotSpans.filter((sp) => (b.shots || []).includes(sp.shot.id));
                    if (covered.length === 0) return null;
                    const st = covered[0].start;
                    const ed = covered[covered.length - 1].end;
                    const w = Math.max(70, Math.round((ed - st) * pxPerSec) - 4);
                    const ready = Boolean(assets?.bgm_files?.[b.id]);
                    const isSel = selected?.kind === 'bgm' && selected?.id === b.id;
                    return (
                      <div
                        key={b.id}
                        onClick={() => setSelected({ kind: 'bgm', id: b.id, idx: bIdx })}
                        className={`absolute top-1.5 h-8 rounded-lg px-2.5 flex items-center justify-between gap-2 text-[10px] border cursor-pointer transition ${
                          isSel
                            ? 'bg-emerald-600/30 border-emerald-400 text-white'
                            : ready
                              ? 'bg-emerald-950/60 border-emerald-600/50 text-emerald-200 hover:border-emerald-400'
                              : 'bg-slate-900 border-slate-700 text-slate-300 hover:border-indigo-400'
                        }`}
                        style={{ left: `${st * pxPerSec}px`, width: `${w}px` }}
                      >
                        <span className="truncate font-medium">
                          🎵 {b.id} · {labelOf(BGM_PROVIDER_LABELS, b.provider)}
                        </span>
                        <span className="shrink-0">
                          {ready ? '✓ 已就绪' : b.provider === 'colab_acestep' ? '云端阶段生成' : '待生成'}
                        </span>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
