import React, { useEffect, useState } from 'react';
import {
  AUDIO_MODE_LABELS,
  BGM_PROVIDER_LABELS,
  H3_MODE_LABELS,
  IMAGE_PROVIDER_LABELS,
  RESOLUTION_PRESETS,
  SUBTITLE_ALIGN_LABELS,
  SUBTITLE_MODE_LABELS,
  TRANSITION_LABELS,
  VIDEO_PROVIDER_LABELS,
  VOICE_PROVIDER_LABELS,
  labelOf,
} from './labels';

function fileUrl(workId, relPath) {
  if (!relPath) return '';
  return `/api/works/${encodeURIComponent(workId)}/files/${relPath.split('/').map(encodeURIComponent).join('/')}`;
}

export default function BlueprintEditor({
  workId,
  storyboard,
  assets,
  reference,
  recipes,
  onSave,
  onResetItem,
  onAnnotate,
  showToast,
}) {
  const [draft, setDraft] = useState(() => structuredClone(storyboard));
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [rawMode, setRawMode] = useState(false);
  const [rawText, setRawText] = useState('');
  const [rawError, setRawError] = useState('');
  const [expandedShots, setExpandedShots] = useState(() => ({ [storyboard?.shots?.[0]?.id]: true }));
  const [showRefMd, setShowRefMd] = useState(false);

  useEffect(() => {
    setDraft(structuredClone(storyboard));
    setDirty(false);
    setRawError('');
  }, [storyboard]);

  const mutate = (updater) => {
    setDraft((prev) => {
      const next = structuredClone(prev);
      updater(next);
      return next;
    });
    setDirty(true);
  };

  const handleSave = async () => {
    setSaving(true);
    setRawError('');
    try {
      let payload = draft;
      if (rawMode) {
        payload = JSON.parse(rawText);
      }
      await onSave(payload);
      setDirty(false);
      showToast('蓝图已保存到服务端，Agent 下次执行将直接按最新方案运行！');
    } catch (err) {
      setRawError(err.message);
      showToast(`保存失败：${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  const toggleRawMode = () => {
    if (!rawMode) {
      setRawText(JSON.stringify(draft, null, 2));
      setRawError('');
      setRawMode(true);
    } else {
      try {
        const parsed = JSON.parse(rawText);
        setDraft(parsed);
        setRawError('');
        setRawMode(false);
      } catch (err) {
        setRawError(`JSON 格式错误：${err.message}`);
      }
    }
  };

  const res = draft.resolution || { width: 1280, height: 720, fps: 24 };
  const audio = draft.audio || { mode: 'native_h3', subtitles: true, subtitle_mode: 'bilingual', subtitle_align: 'whisper' };
  const rhythm = draft.rhythm || {};
  const moments = draft.moments || [];
  const cast = draft.cast || [];
  const bgmSegments = draft.bgm_segments || [];
  const shots = draft.shots || [];
  const repGate = draft.render_options?.representative_gate !== false;

  const matchedPreset = RESOLUTION_PRESETS.find((p) => p.width === Number(res.width) && p.height === Number(res.height));

  const addCast = () => {
    const idx = cast.length + 1;
    mutate((d) => {
      d.cast = d.cast || [];
      d.cast.push({
        id: `char_${idx}`,
        name: `新角色 ${idx}`,
        image_provider: 'agent_image',
        voice_provider: 'bootstrap_first',
        voice_prompt: '',
        description: '',
      });
    });
  };

  const addBgm = () => {
    const idx = bgmSegments.length + 1;
    mutate((d) => {
      d.bgm_segments = d.bgm_segments || [];
      d.bgm_segments.push({
        id: `bgm_${String(idx).padStart(2, '0')}`,
        shots: shots.map((s) => s.id),
        provider: 'colab_acestep',
        mood: ['epic'],
        description: '',
        volume: 0.18,
        ducking: true,
      });
    });
  };

  const addMoment = () => {
    mutate((d) => {
      d.moments = d.moments || [];
      d.moments.push({
        shot_id: shots[0]?.id || 'shot_01',
        time_hint: '',
        label: '高光亮点',
        description: '',
      });
    });
  };

  const addShot = () => {
    const nextNum = shots.length + 1;
    const newId = `shot_${String(nextNum).padStart(2, '0')}`;
    mutate((d) => {
      d.shots = d.shots || [];
      d.shots.push({
        id: newId,
        title: `第 ${nextNum} 镜`,
        duration_sec: 6,
        video_provider: 'colab_h3',
        h3_mode: 'ref2va',
        cast_refs: [],
        camera: '',
        lighting: '',
        action_beats: { start: '', peak: '', end: '' },
        sound_cues: '',
        continuity: '',
        dialogue: '',
        prompt: '',
        transition_out: 'cut',
      });
    });
    setExpandedShots((prev) => ({ ...prev, [newId]: true }));
  };

  const toggleCastRef = (shotIdx, cid) => {
    mutate((d) => {
      const refs = d.shots[shotIdx].cast_refs || [];
      const pos = refs.indexOf(cid);
      if (pos >= 0) refs.splice(pos, 1);
      else refs.push(cid);
      d.shots[shotIdx].cast_refs = refs;
    });
  };

  return (
    <div className="space-y-5">
      {/* Top Save & Mode Bar */}
      <div className="sticky top-14 z-20 rounded-2xl bg-[#131722]/95 backdrop-blur-md border border-slate-800 px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-xs">
          <span className="font-semibold text-white">导演蓝图总控台</span>
          {dirty ? (
            <span className="px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/40">有未保存修改</span>
          ) : (
            <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">已与服务端同步</span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={toggleRawMode}
            className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700 cursor-pointer"
          >
            {rawMode ? '切回可视化表单' : '高级 JSON 源码'}
          </button>
          {dirty && (
            <button
              type="button"
              onClick={() => {
                setDraft(structuredClone(storyboard));
                setRawText(JSON.stringify(storyboard, null, 2));
                setDirty(false);
                setRawError('');
              }}
              className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-300 border border-slate-700 cursor-pointer"
            >
              放弃修改
            </button>
          )}
          <button
            type="button"
            disabled={!dirty || saving}
            onClick={handleSave}
            className={`px-4 py-1.5 rounded-lg text-xs font-semibold transition cursor-pointer ${
              dirty ? 'bg-indigo-600 hover:bg-indigo-500 text-white' : 'bg-slate-800 text-slate-500 cursor-not-allowed'
            }`}
          >
            {saving ? '保存中…' : '保存全部修改'}
          </button>
        </div>
      </div>

      {rawError && (
        <div className="rounded-xl bg-rose-950/60 border border-rose-500/50 p-3 text-xs text-rose-200">{rawError}</div>
      )}

      {rawMode ? (
        <div className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-2">
          <div className="text-xs text-slate-400">直接编辑完整标准 JSON（保存时会自动执行 Schema 校验）：</div>
          <textarea
            rows={26}
            value={rawText}
            onChange={(e) => {
              setRawText(e.target.value);
              setDirty(true);
            }}
            className="w-full bg-[#090b10] border border-slate-700 rounded-xl p-3 text-xs font-mono text-emerald-200 leading-relaxed"
          />
        </div>
      ) : (
        <>
          {/* Section 1: Global Production Settings (Human-readable Chinese labels!) */}
          <section className="rounded-2xl bg-[#131722] border border-slate-800 p-5 space-y-4">
            <h2 className="text-sm font-semibold text-white border-l-2 border-indigo-500 pl-2.5">一、全局制片方案（中文可视化配置，可随时切换）</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5 text-xs">
              <div>
                <label className="block text-slate-400 mb-1">作品标题</label>
                <input
                  value={draft.title || ''}
                  onChange={(e) => mutate((d) => { d.title = e.target.value; })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">采用导演配方</label>
                <select
                  value={draft.recipe || ''}
                  onChange={(e) => mutate((d) => { d.recipe = e.target.value; })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
                >
                  <option value="">自定义（不绑定配方）</option>
                  {(recipes || []).map((r) => (
                    <option key={r.name} value={r.name}>{r.title}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-slate-400 mb-1">画幅与分辨率预设</label>
                <select
                  value={matchedPreset ? matchedPreset.id : 'custom'}
                  onChange={(e) => {
                    const hit = RESOLUTION_PRESETS.find((p) => p.id === e.target.value);
                    if (hit) {
                      mutate((d) => {
                        d.resolution = { ...(d.resolution || { fps: 24 }), width: hit.width, height: hit.height };
                      });
                    }
                  }}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
                >
                  {RESOLUTION_PRESETS.map((p) => (
                    <option key={p.id} value={p.id}>{p.label}</option>
                  ))}
                  {!matchedPreset && <option value="custom">自定义 ({res.width}×{res.height})</option>}
                </select>
              </div>

              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="block text-slate-400 mb-1">宽度</label>
                  <input
                    type="number"
                    value={res.width}
                    onChange={(e) => mutate((d) => { d.resolution = { ...res, width: Number(e.target.value) || 720 }; })}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">高度</label>
                  <input
                    type="number"
                    value={res.height}
                    onChange={(e) => mutate((d) => { d.resolution = { ...res, height: Number(e.target.value) || 1280 }; })}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">帧率</label>
                  <input
                    type="number"
                    value={res.fps}
                    onChange={(e) => mutate((d) => { d.resolution = { ...res, fps: Number(e.target.value) || 24 }; })}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-slate-100"
                  />
                </div>
              </div>

              <div>
                <label className="block text-slate-400 mb-1">音频主模式</label>
                <select
                  value={audio.mode || 'native_h3'}
                  onChange={(e) => mutate((d) => { d.audio = { ...audio, mode: e.target.value }; })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
                >
                  {Object.entries(AUDIO_MODE_LABELS).map(([k, v]) => (
                    <option key={k} value={k}>{v}</option>
                  ))}
                </select>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-slate-400 mb-1">字幕模式</label>
                  <select
                    value={audio.subtitle_mode || (audio.subtitles === false ? 'none' : 'bilingual')}
                    onChange={(e) => mutate((d) => {
                      const val = e.target.value;
                      d.audio = { ...audio, subtitle_mode: val, subtitles: val !== 'none' };
                    })}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-slate-100"
                  >
                    {Object.entries(SUBTITLE_MODE_LABELS).map(([k, v]) => (
                      <option key={k} value={k}>{v}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">字幕打轴方式</label>
                  <select
                    value={audio.subtitle_align || 'whisper'}
                    onChange={(e) => mutate((d) => { d.audio = { ...audio, subtitle_align: e.target.value }; })}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-slate-100"
                  >
                    {Object.entries(SUBTITLE_ALIGN_LABELS).map(([k, v]) => (
                      <option key={k} value={k}>{v}</option>
                    ))}
                  </select>
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5 text-xs">
              <div>
                <label className="block text-slate-400 mb-1">故事梗概</label>
                <textarea
                  rows={2}
                  value={draft.logline || ''}
                  onChange={(e) => mutate((d) => { d.logline = e.target.value; })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">视觉画风定义</label>
                <textarea
                  rows={2}
                  value={draft.style || ''}
                  onChange={(e) => mutate((d) => { d.style = e.target.value; })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
                />
              </div>
            </div>

            <label className="flex items-center gap-2.5 text-xs text-slate-200 bg-indigo-950/30 border border-indigo-500/30 rounded-xl px-3.5 py-2.5 cursor-pointer">
              <input
                type="checkbox"
                checked={repGate}
                onChange={(e) => mutate((d) => {
                  d.render_options = { ...(d.render_options || {}), representative_gate: e.target.checked };
                })}
              />
              <span>
                <strong>开启单镜先验试看（Gate 3.3，默认推荐）</strong>：批跑全片前，先单独渲染标星 ⭐ 的代表性难点镜并拉回预览 2 分钟，确认画风与动作无跑偏后再批跑其余镜头。
              </span>
            </label>
          </section>

          {/* Section 2: rea-video Reference & Traceability (if linked or user wants to attach) */}
          {(draft.remake?.rea_dir || reference) && (
            <section className="rounded-2xl bg-[#131722] border border-violet-500/40 p-5 space-y-3">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <h2 className="text-sm font-semibold text-violet-300 border-l-2 border-violet-500 pl-2.5">
                  二、参考片 / rea-video 溯源与原片对照（检查模仿还原度）
                </h2>
                {reference?.video_md_preview && (
                  <button
                    type="button"
                    onClick={() => setShowRefMd((v) => !v)}
                    className="px-2.5 py-1 rounded-lg bg-violet-600/20 hover:bg-violet-600/35 text-violet-200 border border-violet-500/30 text-xs cursor-pointer"
                  >
                    {showRefMd ? '收起原始拆解摘要' : '查看原始 rea-video 拆解摘要'}
                  </button>
                )}
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                <div>
                  <label className="block text-slate-400 mb-1">原始 rea-video 输出目录</label>
                  <input
                    value={draft.remake?.rea_dir || ''}
                    onChange={(e) => mutate((d) => { d.remake = { ...(d.remake || { mode: 'rea_high_fidelity' }), rea_dir: e.target.value }; })}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 font-mono text-slate-200"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">改编要求 / 备注</label>
                  <input
                    value={draft.remake?.notes || ''}
                    onChange={(e) => mutate((d) => { d.remake = { ...(d.remake || { mode: 'rea_high_fidelity' }), notes: e.target.value }; })}
                    placeholder="例如：主角换成雪王，保留原打斗节奏与原 BGM"
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-200"
                  />
                </div>
              </div>
              {(reference?.frames || []).length > 0 && (
                <div>
                  <div className="text-xs text-slate-400 mb-2">原片参考帧快照（已留存至当前作品，局域网设备也可直接对照）：</div>
                  <div className="flex gap-2 overflow-x-auto pb-2">
                    {reference.frames.map((fr, idx) => (
                      <div key={idx} className="shrink-0 w-36 rounded-lg bg-[#090b10] border border-slate-800 overflow-hidden">
                        <img src={fileUrl(workId, fr.path)} alt={fr.label} className="w-full h-20 object-cover" />
                        <div className="px-2 py-1 text-[10px] text-slate-400 truncate">{fr.label}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
              {showRefMd && reference?.video_md_preview && (
                <pre className="max-h-64 overflow-y-auto rounded-xl bg-[#090b10] border border-slate-800 p-3 text-[11px] text-slate-300 whitespace-pre-wrap">
                  {reference.video_md_preview}
                </pre>
              )}
            </section>
          )}

          {/* Section 3: Rhythm & Moments (rea-video Director Pacing Layer) */}
          <section className="rounded-2xl bg-[#131722] border border-slate-800 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white border-l-2 border-indigo-500 pl-2.5">节奏曲线与高光时刻（Moments）</h2>
              <button type="button" onClick={addMoment} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-indigo-300 border border-slate-700 cursor-pointer">
                + 添加高光锚点
              </button>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
              <div className="md:col-span-2">
                <label className="block text-slate-400 mb-1">整体节奏规划</label>
                <input
                  value={rhythm.pacing || ''}
                  onChange={(e) => mutate((d) => { d.rhythm = { ...(d.rhythm || {}), pacing: e.target.value }; })}
                  placeholder="例如：前 5s 强冲突钩子 → 中段反差登场 → 10s 一镜高潮爆发 → 反转收尾"
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">镜头时长曲线 / BPM</label>
                <input
                  value={rhythm.shot_length_curve || ''}
                  onChange={(e) => mutate((d) => { d.rhythm = { ...(d.rhythm || {}), shot_length_curve: e.target.value }; })}
                  placeholder="如 6s - 6s - 10s(高潮) - 8s"
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
                />
              </div>
            </div>
            {moments.length > 0 && (
              <div className="space-y-2">
                {moments.map((m, idx) => (
                  <div key={idx} className="grid grid-cols-1 md:grid-cols-12 gap-2 items-center bg-slate-900/70 border border-slate-800 rounded-xl p-2.5 text-xs">
                    <select
                      value={m.shot_id || ''}
                      onChange={(e) => mutate((d) => { d.moments[idx].shot_id = e.target.value; })}
                      className="md:col-span-2 bg-slate-950 border border-slate-700 rounded-lg px-2 py-1.5"
                    >
                      {shots.map((s) => <option key={s.id} value={s.id}>{s.id}</option>)}
                    </select>
                    <input
                      value={m.label || ''}
                      onChange={(e) => mutate((d) => { d.moments[idx].label = e.target.value; })}
                      placeholder="锚点标签（如 黄金钩子/音波反转）"
                      className="md:col-span-3 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5"
                    />
                    <input
                      value={m.time_hint || ''}
                      onChange={(e) => mutate((d) => { d.moments[idx].time_hint = e.target.value; })}
                      placeholder="时间点（如 14.5s）"
                      className="md:col-span-2 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5"
                    />
                    <input
                      value={m.description || ''}
                      onChange={(e) => mutate((d) => { d.moments[idx].description = e.target.value; })}
                      placeholder="视觉/听觉冲击说明"
                      className="md:col-span-4 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5"
                    />
                    <button
                      type="button"
                      onClick={() => mutate((d) => { d.moments.splice(idx, 1); })}
                      className="md:col-span-1 text-rose-400 hover:text-rose-300 text-center cursor-pointer"
                    >
                      删除
                    </button>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Section 4: Cast & Voice Strategy Table */}
          <section className="rounded-2xl bg-[#131722] border border-slate-800 p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white border-l-2 border-indigo-500 pl-2.5">角色定妆与定音方案（随时可切换生成方式）</h2>
              <button type="button" onClick={addCast} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-indigo-300 border border-slate-700 cursor-pointer">
                + 新增角色
              </button>
            </div>
            {cast.length === 0 ? (
              <div className="text-xs text-slate-500 py-3">暂无角色定义，点击右上角「+ 新增角色」添加。</div>
            ) : (
              <div className="space-y-3">
                {cast.map((c, idx) => (
                  <div key={c.id || idx} className="rounded-xl bg-slate-900/70 border border-slate-800 p-3.5 space-y-2.5 text-xs">
                    <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5 items-center">
                      <input
                        value={c.name || ''}
                        onChange={(e) => mutate((d) => { d.cast[idx].name = e.target.value; })}
                        placeholder="角色名"
                        className="md:col-span-2 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 font-semibold text-white"
                      />
                      <select
                        value={c.image_provider || 'agent_image'}
                        onChange={(e) => mutate((d) => { d.cast[idx].image_provider = e.target.value; })}
                        className="md:col-span-3 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5"
                      >
                        {Object.entries(IMAGE_PROVIDER_LABELS).map(([k, v]) => <option key={k} value={k}>定妆：{v}</option>)}
                      </select>
                      <select
                        value={c.voice_provider || 'bootstrap_first'}
                        onChange={(e) => mutate((d) => { d.cast[idx].voice_provider = e.target.value; })}
                        className="md:col-span-4 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5"
                      >
                        {Object.entries(VOICE_PROVIDER_LABELS).map(([k, v]) => <option key={k} value={k}>定音：{v}</option>)}
                      </select>
                      <div className="md:col-span-3 flex items-center justify-end gap-2">
                        {assets?.cast_voices?.[c.id] && (
                          <button
                            type="button"
                            onClick={() => onResetItem('voices', c.id)}
                            className="px-2 py-1 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30 hover:bg-amber-500/30 cursor-pointer"
                          >
                            标记重录
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => mutate((d) => { d.cast.splice(idx, 1); })}
                          className="text-rose-400 hover:text-rose-300 cursor-pointer"
                        >
                          删除
                        </button>
                      </div>
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                      <input
                        value={c.description || ''}
                        onChange={(e) => mutate((d) => { d.cast[idx].description = e.target.value; })}
                        placeholder="外貌、服装与辨识特征描述"
                        className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200"
                      />
                      <input
                        value={c.voice_prompt || ''}
                        onChange={(e) => mutate((d) => { d.cast[idx].voice_prompt = e.target.value; })}
                        placeholder="声线描述（如：低沉磁性中年男声、语速沉稳带威压感）"
                        className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200"
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Section 5: Segmented BGM Plan */}
          <section className="rounded-2xl bg-[#131722] border border-slate-800 p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white border-l-2 border-indigo-500 pl-2.5">配乐（BGM）分段规划</h2>
              <button type="button" onClick={addBgm} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-indigo-300 border border-slate-700 cursor-pointer">
                + 新增配乐段
              </button>
            </div>
            {bgmSegments.length === 0 ? (
              <div className="text-xs text-slate-400 bg-slate-900/60 border border-slate-800 rounded-xl px-3.5 py-2.5">
                当前未配置额外背景音乐（仅使用视频原生人声与环境音效，或在上方选择「保留参考片原音轨」）。
              </div>
            ) : (
              <div className="space-y-2.5">
                {bgmSegments.map((b, idx) => (
                  <div key={b.id || idx} className="rounded-xl bg-slate-900/70 border border-slate-800 p-3.5 space-y-2.5 text-xs">
                    <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5 items-center">
                      <span className="md:col-span-2 font-mono text-indigo-300 font-semibold">{b.id}</span>
                      <select
                        value={b.provider || 'local_catalog'}
                        onChange={(e) => mutate((d) => { d.bgm_segments[idx].provider = e.target.value; })}
                        className="md:col-span-4 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5"
                      >
                        {Object.entries(BGM_PROVIDER_LABELS).filter(([k]) => k !== 'none').map(([k, v]) => (
                          <option key={k} value={k}>{v}</option>
                        ))}
                      </select>
                      <div className="md:col-span-3 flex items-center gap-2">
                        <span className="text-slate-400 shrink-0">音量 {Math.round((b.volume ?? 0.18) * 100)}%</span>
                        <input
                          type="range"
                          min="0"
                          max="1"
                          step="0.02"
                          value={b.volume ?? 0.18}
                          onChange={(e) => mutate((d) => { d.bgm_segments[idx].volume = Number(e.target.value); })}
                          className="w-full"
                        />
                      </div>
                      <div className="md:col-span-3 flex items-center justify-end gap-2">
                        {assets?.bgm_files?.[b.id] && (
                          <button
                            type="button"
                            onClick={() => onResetItem('bgm', b.id)}
                            className="px-2 py-1 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30 cursor-pointer"
                          >
                            标记重生成
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => mutate((d) => { d.bgm_segments.splice(idx, 1); })}
                          className="text-rose-400 hover:text-rose-300 cursor-pointer"
                        >
                          删除
                        </button>
                      </div>
                    </div>
                    <input
                      value={b.description || ''}
                      onChange={(e) => mutate((d) => { d.bgm_segments[idx].description = e.target.value; })}
                      placeholder="配乐风格与乐器描述（如：史诗交响乐弦乐铺底，紧张压迫感，无主唱人声）"
                      className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200"
                    />
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Section 6: Director-Grade Detailed Shot Cards (Full rea-video depth!) */}
          <section className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white border-l-2 border-indigo-500 pl-2.5">
                导演级分镜明细（共 {shots.length} 镜 · 完整展开运镜 / 光影 / 三拍动作 / 音效 / 连贯性 / 提示词）
              </h2>
              <button type="button" onClick={addShot} className="px-3 py-1.5 rounded-lg bg-indigo-600/25 hover:bg-indigo-600/40 text-xs text-indigo-200 border border-indigo-500/40 cursor-pointer">
                + 新增分镜
              </button>
            </div>

            <div className="space-y-3">
              {shots.map((s, idx) => {
                const isOpen = Boolean(expandedShots[s.id]);
                const beats = s.action_beats || {};
                return (
                  <div key={s.id || idx} className="rounded-2xl bg-[#131722] border border-slate-800 overflow-hidden">
                    {/* Collapsed Header Summary */}
                    <div
                      onClick={() => setExpandedShots((prev) => ({ ...prev, [s.id]: !prev[s.id] }))}
                      className="px-4 py-3 flex items-center justify-between gap-3 cursor-pointer hover:bg-slate-900/60 transition"
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <span className="font-mono text-xs px-2 py-0.5 rounded bg-indigo-600/20 text-indigo-300 border border-indigo-500/30 shrink-0">
                          {s.id}
                        </span>
                        {s.representative && (
                          <span className="text-[11px] px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/40 shrink-0">
                            ⭐ 先验代表镜
                          </span>
                        )}
                        <strong className="text-sm text-white truncate">{s.title || '未命名分镜'}</strong>
                      </div>
                      <div className="flex items-center gap-2 text-xs text-slate-400 shrink-0">
                        <span>{s.target_duration_sec || s.duration_sec}秒</span>
                        <span>·</span>
                        <span>{labelOf(H3_MODE_LABELS, s.h3_mode || 'ref2va')}</span>
                        <span>·</span>
                        <span>出镜：{labelOf(TRANSITION_LABELS, s.transition_out || 'cut')}</span>
                        <span className="text-indigo-400 ml-1">{isOpen ? '▲ 收起' : '▼ 展开编辑'}</span>
                      </div>
                    </div>

                    {/* Quick Preview Strip when collapsed */}
                    {!isOpen && (
                      <div className="px-4 pb-3 text-xs text-slate-400 grid grid-cols-1 md:grid-cols-3 gap-2 border-t border-slate-800/60 pt-2">
                        <div className="truncate"><strong className="text-slate-300">运镜：</strong>{s.camera || '—'}</div>
                        <div className="truncate"><strong className="text-slate-300">台词：</strong>{s.dialogue || '（无对白）'}</div>
                        <div className="truncate"><strong className="text-slate-300">收势/连贯：</strong>{beats.end || s.continuity || '—'}</div>
                      </div>
                    )}

                    {/* Expanded Full Editor */}
                    {isOpen && (
                      <div className="p-4 border-t border-slate-800 space-y-3.5 text-xs bg-[#0f131d]">
                        <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
                          <div className="md:col-span-4">
                            <label className="block text-slate-400 mb-1">分镜标题</label>
                            <input
                              value={s.title || ''}
                              onChange={(e) => mutate((d) => { d.shots[idx].title = e.target.value; })}
                              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            />
                          </div>
                          <div className="md:col-span-2">
                            <label className="block text-slate-400 mb-1">时长（秒）</label>
                            <input
                              type="number"
                              step="0.5"
                              min="1"
                              max="60"
                              value={s.duration_sec}
                              onChange={(e) => mutate((d) => { d.shots[idx].duration_sec = Number(e.target.value) || 6; })}
                              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            />
                          </div>
                          <div className="md:col-span-3">
                            <label className="block text-slate-400 mb-1">视频生成引擎</label>
                            <select
                              value={s.video_provider || 'colab_h3'}
                              onChange={(e) => mutate((d) => { d.shots[idx].video_provider = e.target.value; })}
                              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            >
                              {Object.entries(VIDEO_PROVIDER_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                            </select>
                          </div>
                          <div className="md:col-span-3">
                            <label className="block text-slate-400 mb-1">H3 驱动模式</label>
                            <select
                              value={s.h3_mode || 'ref2va'}
                              onChange={(e) => mutate((d) => { d.shots[idx].h3_mode = e.target.value; })}
                              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            >
                              {Object.entries(H3_MODE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                            </select>
                          </div>
                        </div>

                        {/* Cast Chips Binding (LTX Studio style!) */}
                        {cast.length > 0 && (
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-slate-400">出场角色与声纹顺序：</span>
                            {cast.map((c) => {
                              const order = (s.cast_refs || []).indexOf(c.id);
                              const active = order >= 0;
                              return (
                                <button
                                  key={c.id}
                                  type="button"
                                  onClick={() => toggleCastRef(idx, c.id)}
                                  className={`flex items-center gap-1.5 px-2.5 py-1 rounded-full border transition cursor-pointer ${
                                    active
                                      ? 'bg-indigo-600/30 border-indigo-400 text-white'
                                      : 'bg-slate-900 border-slate-700 text-slate-400 hover:text-slate-200'
                                  }`}
                                >
                                  {assets?.cast_images?.[c.id] && (
                                    <img src={fileUrl(workId, assets.cast_images[c.id])} alt={c.name} className="w-4 h-4 rounded-full object-cover" />
                                  )}
                                  <span>{c.name}</span>
                                  {active && <span className="text-[10px] px-1 rounded bg-indigo-500 text-white">声纹{order + 1}</span>}
                                </button>
                              );
                            })}
                          </div>
                        )}

                        {/* Transition + Trim + Representative Switch */}
                        <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5 items-end">
                          <div className="md:col-span-3">
                            <label className="block text-slate-400 mb-1">出镜转场方式</label>
                            <select
                              value={s.transition_out || 'cut'}
                              onChange={(e) => mutate((d) => { d.shots[idx].transition_out = e.target.value; })}
                              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            >
                              {Object.entries(TRANSITION_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                            </select>
                          </div>
                          <div className="md:col-span-2">
                            <label className="block text-slate-400 mb-1">本地裁切入点(秒)</label>
                            <input
                              type="number"
                              step="0.1"
                              min="0"
                              value={s.trim_start_sec ?? ''}
                              placeholder="0.0"
                              onChange={(e) => mutate((d) => {
                                d.shots[idx].trim_start_sec = e.target.value === '' ? undefined : Number(e.target.value);
                              })}
                              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            />
                          </div>
                          <div className="md:col-span-2">
                            <label className="block text-slate-400 mb-1">本地裁切出点(秒)</label>
                            <input
                              type="number"
                              step="0.1"
                              min="0.1"
                              value={s.trim_end_sec ?? ''}
                              placeholder="结尾"
                              onChange={(e) => mutate((d) => {
                                d.shots[idx].trim_end_sec = e.target.value === '' ? undefined : Number(e.target.value);
                              })}
                              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            />
                          </div>
                          <label className="md:col-span-3 flex items-center gap-2 pb-1.5 text-slate-200 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={Boolean(s.representative)}
                              onChange={(e) => mutate((d) => { d.shots[idx].representative = e.target.checked; })}
                            />
                            <span>设为 ⭐ 代表性先验镜</span>
                          </label>
                          <div className="md:col-span-2 flex items-center justify-end gap-1.5 pb-1">
                            <button
                              type="button"
                              onClick={() => onAnnotate(s.id)}
                              className="px-2 py-1 rounded bg-indigo-600/20 text-indigo-300 border border-indigo-500/30 cursor-pointer"
                            >
                              批注
                            </button>
                            {assets?.shot_videos?.[s.id] && (
                              <button
                                type="button"
                                onClick={() => onResetItem('shots', s.id)}
                                className="px-2 py-1 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30 cursor-pointer"
                              >
                                标重抽
                              </button>
                            )}
                            {shots.length > 1 && (
                              <button
                                type="button"
                                onClick={() => mutate((d) => { d.shots.splice(idx, 1); })}
                                className="px-2 py-1 rounded text-rose-400 hover:bg-rose-950/60 cursor-pointer"
                              >
                                删
                              </button>
                            )}
                          </div>
                        </div>

                        {/* First & Last Frame Continuity Binding (Patterns 1 / 2 / 3) */}
                        <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5 items-end bg-slate-900/60 border border-slate-800/80 rounded-xl p-2.5">
                          <div className="md:col-span-4">
                            <label className="block text-slate-400 mb-1">首帧路径（keyframe_start）</label>
                            <input
                              value={s.keyframe_start || ''}
                              onChange={(e) => mutate((d) => { d.shots[idx].keyframe_start = e.target.value; })}
                              placeholder={s.h3_mode === 'motion_extend' ? '动态接力模式（自动抽上一镜真实尾帧）' : `shots/${s.id}/keyframe_start.jpg`}
                              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-200"
                            />
                          </div>
                          <div className="md:col-span-5">
                            <label className="block text-slate-400 mb-1">尾帧锁路径（keyframe_end · 可选独立尾帧或桥接下一镜首帧）</label>
                            <input
                              value={s.keyframe_end || ''}
                              onChange={(e) => mutate((d) => {
                                const v = e.target.value.trim();
                                if (v) d.shots[idx].keyframe_end = v;
                                else delete d.shots[idx].keyframe_end;
                              })}
                              placeholder="留空则不锁尾帧；填写后自动启用首尾帧锁"
                              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-200"
                            />
                          </div>
                          <div className="md:col-span-3 flex items-center justify-end gap-1.5 pb-0.5">
                            {idx < shots.length - 1 && (
                              <button
                                type="button"
                                onClick={() => mutate((d) => {
                                  const nextShot = d.shots[idx + 1];
                                  d.shots[idx].keyframe_end = nextShot.keyframe_start || `shots/${nextShot.id}/keyframe_start.jpg`;
                                })}
                                className="px-2.5 py-1.5 rounded-lg bg-indigo-600/25 hover:bg-indigo-600/40 text-indigo-200 border border-indigo-500/40 text-[11px] cursor-pointer"
                              >
                                用下一镜首帧作尾帧
                              </button>
                            )}
                            {s.keyframe_end && (
                              <button
                                type="button"
                                onClick={() => mutate((d) => { delete d.shots[idx].keyframe_end; })}
                                className="px-2 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-[11px] cursor-pointer"
                              >
                                清空
                              </button>
                            )}
                          </div>
                        </div>

                        {/* Director Grammar: Camera, Lighting, Sound Cues, Continuity */}
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                          <div>
                            <label className="block text-slate-400 mb-1">机位与运镜（Camera）</label>
                            <input
                              value={s.camera || ''}
                              onChange={(e) => mutate((d) => { d.shots[idx].camera = e.target.value; })}
                              placeholder="景别、焦段、机位高度、推拉摇移轨迹"
                              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            />
                          </div>
                          <div>
                            <label className="block text-slate-400 mb-1">布光与色调氛围（Lighting）</label>
                            <input
                              value={s.lighting || ''}
                              onChange={(e) => mutate((d) => { d.shots[idx].lighting = e.target.value; })}
                              placeholder="色温、主光/轮廓光方向、环境光氛围"
                              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            />
                          </div>
                        </div>

                        {/* Action Beats: Start / Peak / End */}
                        <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                          <div>
                            <label className="block text-slate-400 mb-1">起势动作（Start · 0.0s）</label>
                            <input
                              value={beats.start || ''}
                              onChange={(e) => mutate((d) => {
                                d.shots[idx].action_beats = { ...(d.shots[idx].action_beats || {}), start: e.target.value };
                              })}
                              placeholder="与首帧完全一致的起始姿态"
                              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            />
                          </div>
                          <div>
                            <label className="block text-slate-400 mb-1">高潮爆点（Peak）</label>
                            <input
                              value={beats.peak || ''}
                              onChange={(e) => mutate((d) => {
                                d.shots[idx].action_beats = { ...(d.shots[idx].action_beats || {}), peak: e.target.value };
                              })}
                              placeholder="核心情绪、动作或反转瞬间"
                              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            />
                          </div>
                          <div>
                            <label className="block text-slate-400 mb-1">收势落地（End · 最后 0.8s）</label>
                            <input
                              value={beats.end || ''}
                              onChange={(e) => mutate((d) => {
                                d.shots[idx].action_beats = { ...(d.shots[idx].action_beats || {}), end: e.target.value };
                              })}
                              placeholder="闭嘴定格 / 动作落地，防硬切突兀"
                              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            />
                          </div>
                        </div>

                        <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                          <div>
                            <label className="block text-slate-400 mb-1">音效与拟音设计（Sound Cues）</label>
                            <input
                              value={s.sound_cues || ''}
                              onChange={(e) => mutate((d) => { d.shots[idx].sound_cues = e.target.value; })}
                              placeholder="环境底噪、脚步/碰撞音效、静默停顿"
                              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            />
                          </div>
                          <div>
                            <label className="block text-slate-400 mb-1">跨镜连贯性锚点（Continuity）</label>
                            <input
                              value={s.continuity || ''}
                              onChange={(e) => mutate((d) => { d.shots[idx].continuity = e.target.value; })}
                              placeholder="人数、站位、服装道具与上一镜的衔接要求"
                              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            />
                          </div>
                        </div>

                        <div>
                          <label className="block text-slate-400 mb-1">台词 / 字幕文本</label>
                          <input
                            value={s.dialogue || ''}
                            onChange={(e) => mutate((d) => { d.shots[idx].dialogue = e.target.value; })}
                            placeholder="本镜角色对白（建议不超过本镜时长 80%，留出收势时间）"
                            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                          />
                        </div>

                        <div>
                          <label className="block text-slate-400 mb-1">完整生视频导演提示词（Prompt）</label>
                          <textarea
                            rows={3}
                            value={s.prompt || ''}
                            onChange={(e) => mutate((d) => { d.shots[idx].prompt = e.target.value; })}
                            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100 leading-relaxed"
                          />
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
