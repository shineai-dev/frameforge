import React, { useState } from 'react';
import BilingualPromptField from './BilingualPromptField';
import SectionHeader from './SectionHeader';
import {
  AUDIO_GUIDE_INTENT_LABELS,
  AUDIO_GUIDE_MODE_LABELS,
  AUDIO_GUIDE_SOURCE_LABELS,
  AUDIO_MODE_LABELS,
  BGM_PROVIDER_LABELS,
  CAST_SHEET_MODE_LABELS,
  H3_MODE_LABELS,
  IMAGE_PROVIDER_LABELS,
  KEYFRAME_END_MODE_LABELS,
  KEYFRAME_START_MODE_LABELS,
  RESOLUTION_PRESETS,
  SUBTITLE_ALIGN_LABELS,
  SUBTITLE_MODE_LABELS,
  TIME_OF_DAY_OPTIONS,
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
  draft,
  mutate,
  rawMode,
  rawText,
  onChangeRawText,
  rawError,
  assets,
  reference,
  recipes,
  styleTemplates = { image_styles: [], video_styles: [], quality_presets: [], workflow_templates: [] },
  lintWarnings,
  audioAnalysis,
  onResetItem,
  onOpenRegen,
  onSliceAudioGuides,
  onAnalyzeAudio,
  onSeparateAudio,
  onSliceGroupPrevis,
  onSubmitZhPromptRevision,
  onOpenHistory,
}) {
  const [complexity, setComplexity] = useState(() => {
    try {
      return window.localStorage.getItem('ff_blueprint_view') || 'simple';
    } catch {
      return 'simple';
    }
  });
  const [expandedShots, setExpandedShots] = useState(() => ({ [draft?.shots?.[0]?.id]: true }));
  const [directorLang, setDirectorLang] = useState('zh');
  const [showRefMd, setShowRefMd] = useState(false);

  const switchComplexity = (mode) => {
    setComplexity(mode);
    try {
      window.localStorage.setItem('ff_blueprint_view', mode);
    } catch { /* ignore */ }
  };

  if (!draft) return null;

  const res = draft.resolution || { width: 1280, height: 720, fps: 24 };
  const audio = draft.audio || { mode: 'native_h3', subtitles: true, subtitle_mode: 'bilingual', subtitle_align: 'whisper' };
  const rhythm = draft.rhythm || {};
  const moments = draft.moments || [];
  const cast = draft.cast || [];
  const scenes = draft.scenes || [];
  const propsList = draft.props || [];
  const bgmSegments = draft.bgm_segments || [];
  const shotGroups = draft.shot_groups || [];
  const shots = draft.shots || [];
  const repGate = draft.render_options?.representative_gate !== false;

  const addShotGroup = () => {
    const idx = shotGroups.length + 1;
    mutate((d) => {
      d.shot_groups = d.shot_groups || [];
      d.shot_groups.push({
        id: `grp_${String(idx).padStart(2, '0')}`,
        title: `一镜到底连续组 ${idx}`,
        mode: 'continuous_oner',
        previs_engine: 'threejs_previs',
        previs_master_video: `groups/grp_${String(idx).padStart(2, '0')}/master_previs.mp4`,
        auto_chain_continuity: true,
      });
    });
  };

  const addScene = () => {
    const idx = scenes.length + 1;
    mutate((d) => {
      d.scenes = d.scenes || [];
      d.scenes.push({
        id: `scene_${String(idx).padStart(2, '0')}`,
        name: `新场景 ${idx}`,
        time_of_day: '上午',
        prompt: '',
        prompt_zh: '',
      });
    });
  };

  const addProp = () => {
    const idx = propsList.length + 1;
    mutate((d) => {
      d.props = d.props || [];
      d.props.push({
        id: `prop_${String(idx).padStart(2, '0')}`,
        name: `关键道具 ${idx}`,
        prompt: '',
        prompt_zh: '',
      });
    });
  };

  const addCastVariation = (castIdx) => {
    mutate((d) => {
      const c = d.cast[castIdx];
      c.variations = c.variations || [];
      const n = c.variations.length + 1;
      c.variations.push({
        id: `var_${n}`,
        label: `变体 ${n}`,
        change_reason: '',
        prompt: '',
        prompt_zh: '',
      });
    });
  };

  const togglePropRef = (shotIdx, pid) => {
    mutate((d) => {
      const refs = d.shots[shotIdx].prop_refs || [];
      const pos = refs.indexOf(pid);
      if (pos >= 0) refs.splice(pos, 1);
      else refs.push(pid);
      d.shots[shotIdx].prop_refs = refs;
    });
  };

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

  if (rawMode) {
    return (
      <div className="space-y-3">
        {rawError && (
          <div className="rounded-xl bg-rose-950/60 border border-rose-500/50 p-3 text-xs text-rose-200">{rawError}</div>
        )}
        <div className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-2">
          <div className="text-xs text-slate-400">高级 JSON 源码编辑模式（在右侧顶部「导演蓝图总控台」点击保存即可校验并同步到服务端）：</div>
          <textarea
            rows={28}
            value={rawText}
            onChange={(e) => onChangeRawText(e.target.value)}
            className="w-full bg-[#090b10] border border-slate-700 rounded-xl p-3 text-xs font-mono text-emerald-200 leading-relaxed"
          />
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {rawError && (
        <div className="rounded-xl bg-rose-950/60 border border-rose-500/50 p-3 text-xs text-rose-200">{rawError}</div>
      )}

      {(lintWarnings || []).length > 0 && (
        <div className="rounded-xl bg-amber-950/40 border border-amber-500/40 p-3 text-xs text-amber-200 space-y-1">
          <div className="font-semibold text-amber-300">⚠️ 导演离线质检提示（不阻塞保存，建议优化以防念词鬼畜）：</div>
          {lintWarnings.map((w, i) => (
            <div key={i}>• {w}</div>
          ))}
        </div>
      )}

      {/* Simple vs Pro View Toggle Bar (Point 6!) */}
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="text-xs text-slate-400">
          {complexity === 'simple'
            ? '当前为简化视图（聚焦核心配置、剧情与分镜总览，适合快速审阅）'
            : '当前为导演高级视图（展开全套运镜、光影、三拍动作、高光锚点与首尾帧桥接）'}
        </div>
        <div className="flex items-center rounded-xl bg-slate-900 border border-slate-700 p-0.5 text-xs">
          <button
            type="button"
            onClick={() => switchComplexity('simple')}
            className={`px-3 py-1 rounded-lg font-medium transition cursor-pointer ${
              complexity === 'simple' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-white'
            }`}
          >
            🌱 简化视图
          </button>
          <button
            type="button"
            onClick={() => switchComplexity('pro')}
            className={`px-3 py-1 rounded-lg font-medium transition cursor-pointer ${
              complexity === 'pro' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-white'
            }`}
          >
            🎛️ 导演高级视图
          </button>
        </div>
      </div>

      {/* ==================== SIMPLE VIEW (Unified Plan B + [01] Badges) ==================== */}
      {complexity === 'simple' ? (
        <div className="space-y-5">
          {/* [01] Compact Technical Config */}
          <section className="space-y-2.5">
            <SectionHeader badge="01" title="核心制片配置" subtitle="改完在右侧顶部点「保存全部修改」" className="" />
            <div className="rounded-2xl bg-[#131722] border border-slate-800 p-4 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                <div>
                  <label className="block text-slate-400 mb-1">画幅与分辨率</label>
                  <select
                    value={matchedPreset ? matchedPreset.id : 'custom'}
                    onChange={(e) => {
                      const hit = RESOLUTION_PRESETS.find((p) => p.id === e.target.value);
                      if (hit) mutate((d) => { d.resolution = { ...(d.resolution || { fps: 24 }), width: hit.width, height: hit.height }; });
                    }}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                  >
                    {RESOLUTION_PRESETS.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
                    {!matchedPreset && <option value="custom">自定义 ({res.width}×{res.height})</option>}
                  </select>
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">音频模式</label>
                  <select
                    value={audio.mode || 'native_h3'}
                    onChange={(e) => mutate((d) => { d.audio = { ...audio, mode: e.target.value }; })}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                  >
                    {Object.entries(AUDIO_MODE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">字幕方案</label>
                  <select
                    value={audio.subtitle_mode || (audio.subtitles === false ? 'none' : 'bilingual')}
                    onChange={(e) => mutate((d) => {
                      const val = e.target.value;
                      d.audio = { ...audio, subtitle_mode: val, subtitles: val !== 'none' };
                    })}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                  >
                    {Object.entries(SUBTITLE_MODE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </select>
                </div>
                <label className="flex items-center gap-2 pt-4 text-slate-200 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={repGate}
                    onChange={(e) => mutate((d) => {
                      d.render_options = { ...(d.render_options || {}), representative_gate: e.target.checked };
                    })}
                  />
                  <span>先出 1 镜试看再批跑</span>
                </label>
              </div>
            </div>
          </section>

          {/* [02] Compact Story & Style Summary */}
          <section className="space-y-2.5">
            <SectionHeader
              badge="02"
              title="故事梗概与画风"
              subtitle="剧情主线与视觉基调"
              className=""
              actions={
                <button
                  type="button"
                  onClick={() => onOpenRegen({
                    targetType: 'script',
                    targetId: 'story_style',
                    targetLabel: '故事梗概与画风',
                    currentPrompt: `梗概：${draft.logline || ''}\n画风：${draft.style || ''}`,
                    defaultMode: 'ai_revise',
                  })}
                  className="px-2.5 py-1 rounded-lg bg-indigo-600/20 hover:bg-indigo-600/40 text-xs text-indigo-300 border border-indigo-500/30 cursor-pointer"
                >
                  ✨ AI 修订
                </button>
              }
            />
            <div className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-2 text-xs">
              <div className="text-slate-200 leading-relaxed"><strong className="text-slate-400">梗概：</strong>{draft.logline || '—'}</div>
              <div className="text-slate-300 leading-relaxed"><strong className="text-slate-400">画风：</strong>{draft.style || '—'}</div>
              {rhythm.pacing && (
                <div className="text-slate-300"><strong className="text-slate-400">节奏：</strong>{rhythm.pacing}</div>
              )}
            </div>
          </section>

          {/* [03] Compact Cast & BGM Strip */}
          <section className="space-y-2.5">
            <SectionHeader badge="03" title="角色与配乐概览" subtitle={`${cast.length} 位角色 · ${bgmSegments.length} 段配乐`} className="" />
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              <div className="rounded-2xl bg-[#131722] border border-slate-800 p-3.5 space-y-2">
                <div className="font-semibold text-white">角色列表（{cast.length} 位）</div>
                <div className="flex flex-wrap gap-1.5">
                  {cast.length === 0 ? (
                    <span className="text-slate-500">暂无角色</span>
                  ) : (
                    cast.map((c) => (
                      <span key={c.id} className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-800 text-slate-200">
                        {c.name} · <span className="text-sky-300">{labelOf(VOICE_PROVIDER_LABELS, c.voice_provider)}</span>
                      </span>
                    ))
                  )}
                </div>
              </div>
              <div className="rounded-2xl bg-[#131722] border border-slate-800 p-3.5 space-y-2">
                <div className="font-semibold text-white">配乐规划（{bgmSegments.length} 段）</div>
                {bgmSegments.length === 0 ? (
                  <div className="text-slate-400">
                    {audio.mode === 'source_audio' ? '保留参考片原音轨' : '无额外配乐（仅原生人声与音效）'}
                  </div>
                ) : (
                  <div className="flex flex-wrap gap-1.5">
                    {bgmSegments.map((b) => (
                      <span key={b.id} className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-800 text-emerald-300">
                        {b.id} · {labelOf(BGM_PROVIDER_LABELS, b.provider)}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </section>

          {/* [04] Simple Shot Breakdown Table */}
          <section className="space-y-2.5">
            <SectionHeader badge="04" title="分镜总览" subtitle={`共 ${shots.length} 镜`} className="" />
            <div className="rounded-2xl bg-[#131722] border border-slate-800 overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-900/90 text-slate-400">
                <tr>
                  <th className="p-3">分镜</th>
                  <th className="p-3">标题</th>
                  <th className="p-3">时长</th>
                  <th className="p-3">台词 / 画面要点</th>
                  <th className="p-3 text-right">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {shots.map((s) => (
                  <tr key={s.id} className="hover:bg-slate-900/40">
                    <td className="p-3 font-mono text-indigo-300 whitespace-nowrap">
                      {s.id} {s.representative ? '⭐' : ''}
                    </td>
                    <td className="p-3 text-slate-100 font-medium">{s.title}</td>
                    <td className="p-3 whitespace-nowrap">{s.target_duration_sec || s.duration_sec}秒</td>
                    <td className="p-3 text-slate-300 max-w-md">{s.dialogue || s.camera_zh || s.camera || s.prompt_zh?.slice(0, 80) || s.prompt?.slice(0, 80) || '—'}</td>
                    <td className="p-3 text-right whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => onOpenRegen({
                          targetType: 'shot_video',
                          targetId: s.id,
                          targetLabel: `分镜 · ${s.id} (${s.title || ''})`,
                          currentPrompt: s.prompt || '',
                          currentProvider: s.video_provider || 'colab_h3',
                          providerOptions: VIDEO_PROVIDER_LABELS,
                        })}
                        className="px-2.5 py-1 rounded-lg bg-indigo-600/20 hover:bg-indigo-600/40 text-indigo-300 border border-indigo-500/30 cursor-pointer"
                      >
                        🔄 修订
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          </section>
        </div>
      ) : (
        /* ==================== PRO DIRECTOR VIEW (Unified Plan B: Headers Outside Cards + [01] Badges) ==================== */
        <>
          {/* [01] Technical Production Configuration */}
          <section className="space-y-3">
            <SectionHeader badge="01" title="制片技术配置" subtitle="画幅、音画与渲染策略" className="" />
            <div className="rounded-2xl bg-[#131722] border border-slate-800 p-5 space-y-4">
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
                        if (Math.max(hit.width, hit.height) >= 1920) {
                          const ro = { ...(d.render_options || {}) };
                          if (!ro.cloud_upscale || ro.cloud_upscale === 'none') {
                            ro.cloud_upscale = '1080p_photo';
                          }
                          d.render_options = ro;
                        }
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

            {/* Cloud L4 Post-Render AI 1080p Upscale & RIFE Interpolation */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs bg-sky-950/20 border border-sky-500/30 rounded-xl px-3.5 py-3">
              <div>
                <label className="block text-sky-300 font-medium mb-1">🔍 云端 L4 AI 超分（1080p · 全片出图后释放显存顺手批跑）</label>
                <select
                  value={draft.render_options?.cloud_upscale || 'none'}
                  onChange={(e) => mutate((d) => {
                    d.render_options = { ...(d.render_options || {}), cloud_upscale: e.target.value };
                  })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                >
                  <option value="none">关闭（保持原 720p 分辨率 · 0 额外耗时）</option>
                  <option value="1080p_anime">1080p 动漫/3D 极速超分（realesr-animevideov3 · ~30 秒 / ~0.015 CU）</option>
                  <option value="1080p_photo">1080p 写实精修超分（RealESRGAN_x2plus · ~1.5-2 分钟 / ~0.05 CU）</option>
                </select>
              </div>
              <div>
                <label className="block text-sky-300 font-medium mb-1">🎞️ 云端 L4 AI 光流补帧（RIFE · 逐镜独立处理无跨切鬼影）</label>
                <select
                  value={Number(draft.render_options?.cloud_fps || 24)}
                  onChange={(e) => mutate((d) => {
                    d.render_options = { ...(d.render_options || {}), cloud_fps: Number(e.target.value) };
                  })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                >
                  <option value={24}>保持 24fps（电影/动漫推荐 · 0 额外耗时）</option>
                  <option value={48}>48fps（RIFE 光流补帧 · ~25 秒 / ~0.02 CU）</option>
                  <option value={60}>60fps（RIFE 丝滑补帧 · 打戏/一镜到底推荐 · ~30-50 秒）</option>
                </select>
              </div>
            </div>

            {/* 3-Mode MV Music & Vocal Remix Config (1: Reuse Original | 2: Remake from Original | 3: Create Original Song) */}
            {(() => {
              const vr = audio.vocal_remix || {};
              const mvMode = vr.mv_music_mode || (vr.enabled ? (vr.provider === 'colab_acemusic_flash_song' ? 'create_original_song' : 'remake_from_original') : 'reuse_original');
              const setVr = (patch) => mutate((d) => {
                d.audio = { ...(d.audio || {}), vocal_remix: { ...(d.audio?.vocal_remix || {}), ...patch } };
              });
              const pickRemakeProvider = (cLyr, cVoc, cInst) => {
                if (cInst) return 'colab_acemusic_flash_cover';
                if (cVoc) return 'colab_soulx_singer_cover';
                return 'colab_acemusic_flash_orig_inst';
              };
              const applyMvMode = (nextMode) => {
                if (nextMode === 'reuse_original') {
                  setVr({ mv_music_mode: 'reuse_original', enabled: false });
                } else if (nextMode === 'create_original_song') {
                  setVr({
                    mv_music_mode: 'create_original_song',
                    enabled: true,
                    provider: 'colab_acemusic_flash_song',
                    separator: vr.separator || 'cloud_demucs',
                  });
                } else {
                  const cLyr = vr.change_lyrics ?? true;
                  const cVoc = vr.change_voice ?? false;
                  const cInst = vr.change_instrumental ?? false;
                  setVr({
                    mv_music_mode: 'remake_from_original',
                    enabled: true,
                    change_lyrics: cLyr,
                    change_voice: cVoc,
                    change_instrumental: cInst,
                    roformer_model: vr.roformer_model || 'mel_band_roformer_karaoke',
                    provider: vr.provider && vr.provider !== 'colab_acemusic_flash_song' ? vr.provider : pickRemakeProvider(cLyr, cVoc, cInst),
                    separator: vr.separator || 'cloud_demucs',
                    ref_audio_strength: vr.ref_audio_strength ?? 0.65,
                  });
                }
              };
              return (
                <div className="rounded-xl bg-amber-950/20 border border-amber-500/30 px-3.5 py-3 space-y-2.5 text-xs">
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-amber-200 font-medium">🎵 MV 制曲方案</span>
                      <select
                        value={mvMode}
                        onChange={(e) => applyMvMode(e.target.value)}
                        className="bg-slate-950 border border-amber-500/40 rounded-lg px-2.5 py-1 text-amber-100 font-medium"
                      >
                        <option value="reuse_original">① 完全复用原曲（本地 0 CU 直接拆 Shot）</option>
                        <option value="remake_from_original">② 基于原曲重新制曲（保留节奏，本地仍可先拆 Shot，热机先制曲再拍）</option>
                        <option value="create_original_song">③ 从零自造原创歌曲（需先开机制曲确认，再扒拍拆 Shot）</option>
                      </select>
                    </div>
                    {vr.enabled && mvMode === 'remake_from_original' && onSeparateAudio && (
                      <button
                        type="button"
                        onClick={() => onSeparateAudio(vr.separator || 'local_onnx')}
                        className="px-2.5 py-1 rounded-lg bg-amber-600/80 hover:bg-amber-500 text-white text-[11px] font-medium cursor-pointer"
                      >
                        ✂️ {vr.separator === 'cloud_demucs' ? '标记云端 L4 RoFormer/Demucs 分离' : '立即执行本地词曲分离 (0 CU)'}
                      </button>
                    )}
                  </div>
                  {vr.enabled && (
                    <div className="space-y-2.5 pt-1">
                      {mvMode === 'remake_from_original' && (
                        <div className="flex items-center gap-4 flex-wrap rounded-lg bg-slate-950/60 border border-slate-800 px-3 py-2 text-[11px]">
                          <span className="text-slate-400">制曲定制项（自动匹配最佳引擎）：</span>
                          <label className="flex items-center gap-1.5 text-slate-200 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={vr.change_lyrics ?? true}
                              onChange={(e) => {
                                const cLyr = e.target.checked;
                                setVr({ change_lyrics: cLyr, provider: pickRemakeProvider(cLyr, vr.change_voice ?? false, vr.change_instrumental ?? false) });
                              }}
                            />
                            <span>✍️ 改歌词</span>
                          </label>
                          <label className="flex items-center gap-1.5 text-slate-200 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={vr.change_voice ?? false}
                              onChange={(e) => {
                                const cVoc = e.target.checked;
                                setVr({ change_voice: cVoc, provider: pickRemakeProvider(vr.change_lyrics ?? true, cVoc, vr.change_instrumental ?? false) });
                              }}
                            />
                            <span>🗣️ 改声音/克隆原唱音色</span>
                          </label>
                          <label className="flex items-center gap-1.5 text-slate-200 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={vr.change_instrumental ?? false}
                              onChange={(e) => {
                                const cInst = e.target.checked;
                                setVr({ change_instrumental: cInst, provider: pickRemakeProvider(vr.change_lyrics ?? true, vr.change_voice ?? false, cInst) });
                              }}
                            />
                            <span>🎸 改乐器伴奏（重编乐队）</span>
                          </label>
                        </div>
                      )}
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                        <div>
                          <label className="block text-slate-400 mb-1">云端制曲 / 翻唱引擎</label>
                          <select
                            value={vr.provider || 'colab_acemusic_flash_orig_inst'}
                            onChange={(e) => setVr({ provider: e.target.value })}
                            className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                          >
                            <option value="colab_acemusic_flash_orig_inst">🏆 S级 · Flash 干声 + RoFormer 满血原伴奏（拍点对齐 + 满血混音 · 推荐）</option>
                            <option value="colab_soulx_singer_cover">🎤 方案 1 · SoulX-Singer 纯干声改词换声（克隆原唱/角色音色 + 原伴奏）</option>
                            <option value="colab_acemusic_flash_cover">🎸 方案 3 · ACE-Music-V1-Flash 48kHz 整曲重编直出（同谱换乐队音色）</option>
                            <option value="colab_acemusic_flash_song">✨ 模式 3 · ACE-Music-V1-Flash 从零自造原创歌曲（48kHz）</option>
                            <option value="local_file">📁 直接使用外部翻唱音频（Suno / SynthV 成品）</option>
                          </select>
                        </div>
                        <div>
                          <label className="block text-slate-400 mb-1">
                            {vr.provider === 'colab_acemusic_flash_orig_inst' ? '原曲满血伴奏分离模型 (RoFormer)' : '人声 / 伴奏分离方式'}
                          </label>
                          {vr.provider === 'colab_acemusic_flash_orig_inst' ? (
                            <select
                              value={vr.roformer_model || 'mel_band_roformer_karaoke'}
                              onChange={(e) => setVr({ roformer_model: e.target.value })}
                              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            >
                              <option value="mel_band_roformer_karaoke">🔥 Mel-Band RoFormer Karaoke（保留和声/吉他空气感 · 气势最强）</option>
                              <option value="bs_roformer">🧹 BS-RoFormer SDR-12.97（彻底剥离原词合音 · 最干净伴奏）</option>
                            </select>
                          ) : (
                            <select
                              value={vr.separator || 'cloud_demucs'}
                              onChange={(e) => setVr({ separator: e.target.value })}
                              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                            >
                              <option value="cloud_demucs">☁️ 云端 L4 RoFormer / Demucs 高精分离（0 占本机盘）</option>
                              <option value="local_onnx">🖥️ 本地轻量分离（0 CU · 策划/扒词阶段秒用）</option>
                            </select>
                          )}
                        </div>
                        <div>
                          <label className="block text-slate-400 mb-1">
                            {mvMode === 'create_original_song' ? '自造歌曲目标时长（秒）' : '原曲音频路径（相对作品目录或绝对路径）'}
                          </label>
                          {mvMode === 'create_original_song' ? (
                            <input
                              type="number"
                              min={12}
                              max={240}
                              value={vr.target_duration_sec ?? 45}
                              onChange={(e) => setVr({ target_duration_sec: Number(e.target.value) })}
                              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-amber-200"
                            />
                          ) : (
                            <input
                              value={vr.source_song_path || ''}
                              onChange={(e) => setVr({ source_song_path: e.target.value })}
                              placeholder="如 audio/original.mp3"
                              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100"
                            />
                          )}
                        </div>
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                        <div>
                          <label className="block text-slate-400 mb-1">原曲旋律保留强度（0.3 自由改编 ~ 0.9 紧贴原曲）</label>
                          <input
                            type="number"
                            min={0.2}
                            max={0.95}
                            step={0.05}
                            value={vr.ref_audio_strength ?? 0.65}
                            onChange={(e) => setVr({ ref_audio_strength: Number(e.target.value) })}
                            className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-amber-200"
                          />
                        </div>
                        <div>
                          <label className="block text-slate-400 mb-1">局部 Repaint 起点（秒，留空=整首重唱）</label>
                          <input
                            type="number"
                            step={0.5}
                            value={vr.repaint_start ?? ''}
                            onChange={(e) => setVr({ repaint_start: e.target.value === '' ? null : Number(e.target.value) })}
                            placeholder="可选，如 12.0"
                            className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100"
                          />
                        </div>
                        <div>
                          <label className="block text-slate-400 mb-1">局部 Repaint 终点（秒）</label>
                          <input
                            type="number"
                            step={0.5}
                            value={vr.repaint_end ?? ''}
                            onChange={(e) => setVr({ repaint_end: e.target.value === '' ? null : Number(e.target.value) })}
                            placeholder="可选，如 24.0"
                            className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100"
                          />
                        </div>
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                        <BilingualPromptField
                          label="唱腔 / 人声与编曲风格提示词"
                          rows={2}
                          enValue={vr.style_prompt || ''}
                          zhValue={vr.style_prompt_zh || ''}
                          onChangeEn={(val) => setVr({ style_prompt: val })}
                          onChangeZh={(val) => setVr({ style_prompt_zh: val })}
                        />
                        <div>
                          <label className="block text-slate-400 mb-1">✍️ 改写后的新歌词（建议保持与原句字数/韵脚相近）</label>
                          <textarea
                            rows={4}
                            value={vr.lyrics || ''}
                            onChange={(e) => setVr({ lyrics: e.target.value })}
                            placeholder="[verse]&#10;第一句新歌词...&#10;[chorus]&#10;副歌新歌词..."
                            className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100 leading-relaxed"
                          />
                        </div>
                      </div>
                      {(assets?.stems_vocals || assets?.stems_instrumental) && (
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-2 pt-1">
                          {assets?.stems_vocals && (
                            <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-2 space-y-1">
                              <div className="text-[11px] text-cyan-300">🎙️ 已分离原唱干声 (stems/vocals.wav)</div>
                              <audio controls className="w-full h-8" src={fileUrl(workId, assets.stems_vocals)} />
                            </div>
                          )}
                          {assets?.stems_instrumental && (
                            <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-2 space-y-1">
                              <div className="text-[11px] text-emerald-300">🎼 已分离原曲伴奏 (stems/instrumental.wav)</div>
                              <audio controls className="w-full h-8" src={fileUrl(workId, assets.stems_instrumental)} />
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })()}

            {(audio.mode === 'source_audio' || assets?.has_source_audio || shots.some((s) => s.audio_guide || (s.audio_guide_mode && s.audio_guide_mode !== 'none'))) && onSliceAudioGuides && (
              <div className="space-y-3 text-xs bg-fuchsia-950/25 border border-fuchsia-500/30 rounded-xl px-3.5 py-3">
                <div className="flex items-start justify-between gap-3 flex-wrap">
                  <div className="space-y-1.5 text-slate-200 flex-1 min-w-[260px]">
                    <div>
                      <strong className="text-fuchsia-300">🎤 全局音频驱动设置（生视频对口型 / 动作卡点 · 本地 0 算力）</strong>
                    </div>
                    <div className="text-[11px] text-slate-300 leading-relaxed">
                      可在此设置全片默认的生视频音频驱动方式并一键应用，每个分镜下方仍可单独覆盖。无论开启哪几镜，最终合成成片时都会完整铺上全局音轨。
                    </div>
                    <div className="flex items-center gap-2 flex-wrap pt-1">
                      <span className="text-slate-400">全片默认驱动：</span>
                      <select
                        value={audio.default_audio_guide_intent || 'none'}
                        onChange={(e) => mutate((d) => {
                          d.audio = { ...(d.audio || {}), default_audio_guide_intent: e.target.value };
                        })}
                        className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1 text-slate-100"
                      >
                        {Object.entries(AUDIO_GUIDE_INTENT_LABELS).map(([k, v]) => (
                          <option key={k} value={k}>{v}</option>
                        ))}
                      </select>
                      <button
                        type="button"
                        onClick={() => mutate((d) => {
                          const intent = d.audio?.default_audio_guide_intent || 'none';
                          const hasGlobal = d.audio?.mode === 'source_audio' || Boolean(assets?.has_source_audio);
                          (d.shots || []).forEach((sh) => {
                            sh.audio_guide_intent = intent;
                            if (intent === 'none') {
                              sh.audio_guide_mode = 'none';
                              delete sh.audio_guide;
                            } else if (hasGlobal) {
                              sh.audio_guide_mode = intent === 'lip_sync' ? 'slice_vocals' : 'slice_source_audio';
                              sh.audio_guide = `shots/${sh.id}/audio_guide.wav`;
                            } else {
                              sh.audio_guide_mode = 'local_file';
                            }
                          });
                        })}
                        className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 cursor-pointer"
                      >
                        应用到全部镜头
                      </button>
                      {audio.mode === 'source_audio' && (
                        <label className="flex items-center gap-1.5 text-[11px] text-slate-300 ml-2">
                          <span>H3 音效混入 {Math.round((audio.source_sfx_volume ?? 0.35) * 100)}%</span>
                          <input
                            type="range"
                            min="0"
                            max="1"
                            step="0.05"
                            value={audio.source_sfx_volume ?? 0.35}
                            onChange={(e) => mutate((d) => {
                              d.audio = { ...(d.audio || {}), source_sfx_volume: Number(e.target.value) };
                            })}
                            className="w-20"
                          />
                        </label>
                      )}
                    </div>
                  </div>
                  <div className="flex flex-col gap-2 shrink-0 pt-0.5">
                    {onAnalyzeAudio && (
                      <button
                        type="button"
                        title="本地 0 算力分析歌曲 BPM、歌词句界与重拍切点，并弹出预览方案（可选择直接校准时长或交给 Agent 重拆/合并分镜）"
                        onClick={() => onAnalyzeAudio()}
                        className="w-full px-3 py-1.5 rounded-lg bg-indigo-600/35 hover:bg-indigo-600/55 text-indigo-100 border border-indigo-500/45 font-medium cursor-pointer text-center whitespace-nowrap"
                      >
                        🎼 智能分析歌词句界与重拍
                      </button>
                    )}
                    <button
                      type="button"
                      title="把全局原曲按各已启用分镜的时间区间切分为 24kHz WAV（本地 0 算力）"
                      onClick={() => onSliceAudioGuides(false)}
                      className="w-full px-3 py-1.5 rounded-lg bg-fuchsia-600/30 hover:bg-fuchsia-600/50 text-fuchsia-100 border border-fuchsia-500/40 font-medium cursor-pointer text-center whitespace-nowrap"
                    >
                      ✂️ 切分全局音轨到已启用镜
                    </button>
                  </div>
                </div>
                {audioAnalysis?.ok && (
                  <div className="text-[11px] text-emerald-300/90 bg-emerald-950/30 border border-emerald-500/25 rounded-lg px-2.5 py-1.5">
                    已分析歌曲：BPM ≈ <strong>{audioAnalysis.bpm}</strong> · 规划 <strong>{audioAnalysis.segment_count}</strong> 段不斩歌词切点（引擎：{audioAnalysis.phrase_engine}）
                  </div>
                )}
              </div>
            )}
            </div>
          </section>

          {/* [02] Story & Visual Style */}
          <section className="space-y-3">
            <SectionHeader
              badge="02"
              title="故事梗概与视觉画风"
              subtitle="剧情主线与画面基调"
              className=""
              actions={
                <button
                  type="button"
                  onClick={() => onOpenRegen({
                    targetType: 'script',
                    targetId: 'story_style',
                    targetLabel: '故事梗概与视觉画风',
                    currentPrompt: `梗概：${draft.logline || ''}\n画风：${draft.style || ''}`,
                    defaultMode: 'ai_revise',
                    placeholder: '例如：画风改成更硬核的暗黑赛博朋克，故事节奏更偏反转喜剧…',
                  })}
                  className="px-2.5 py-1 rounded-lg bg-indigo-600/20 hover:bg-indigo-600/40 text-xs text-indigo-300 border border-indigo-500/30 cursor-pointer"
                >
                  ✨ 让 AI 修订梗概/画风
                </button>
              }
            />
            <div className="rounded-2xl bg-[#131722] border border-slate-800 p-5 space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs pb-3 border-b border-slate-800/80">
                <div>
                  <label className="block text-indigo-300 font-medium mb-1">🎨 一键选用生图风格模板（可选，或选「无固定风格」自由发挥）</label>
                  <select
                    value={draft.style_template_id || 'none'}
                    onChange={(e) => {
                      const tid = e.target.value;
                      const hit = (styleTemplates.image_styles || []).find((x) => x.id === tid);
                      mutate((d) => {
                        d.style_template_id = tid;
                        if (hit && tid !== 'none') {
                          d.style = hit.style_anchor_en || '';
                          d.style_anchor = {
                            ...(d.style_anchor || {}),
                            description: hit.style_anchor_en || '',
                            description_zh: hit.style_anchor_zh || '',
                          };
                        }
                      });
                    }}
                    className="w-full bg-slate-900 border border-indigo-500/40 rounded-lg px-2.5 py-2 text-slate-100"
                  >
                    {(styleTemplates.image_styles || [{ id: 'none', name: '无固定风格（由 AI 自由发挥）', category: '通用' }]).map((st) => (
                      <option key={st.id} value={st.id}>
                        [{st.category}] {st.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-cyan-300 font-medium mb-1">🔥 全片默认云端画质 / 采样档位（各分镜可单独覆盖）</label>
                  <select
                    value={draft.render_options?.quality_preset || 'fast_preview'}
                    onChange={(e) => mutate((d) => {
                      d.render_options = { ...(d.render_options || {}), quality_preset: e.target.value };
                    })}
                    className="w-full bg-slate-900 border border-cyan-500/40 rounded-lg px-2.5 py-2 text-slate-100"
                  >
                    {(styleTemplates.quality_presets || [
                      { id: 'fast_preview', name: '⚡ 极速省 CU 档（6 步 · 0.4 MP）' },
                      { id: 'balanced_cinema', name: '🎬 电影均衡档（8 步 er_sde · 0.6 MP）' },
                      { id: 'action_hq', name: '🔥 动作/打戏高清档（10 步 er_sde · 0.75 MP · 关稀疏）' },
                    ]).map((qp) => (
                      <option key={qp.id} value={qp.id}>{qp.name}</option>
                    ))}
                  </select>
                </div>
                {(styleTemplates.workflow_templates || []).length > 0 && (
                  <div className="md:col-span-2">
                    <label className="block text-emerald-300 font-medium mb-1">🧩 全片默认 ComfyUI 节点工作流模板（各分镜可单独切换二采/LoRA/RV2V/变装等）</label>
                    <select
                      value={draft.render_options?.workflow_template_id || ''}
                      onChange={(e) => mutate((d) => {
                        d.render_options = { ...(d.render_options || {}) };
                        if (e.target.value) d.render_options.workflow_template_id = e.target.value;
                        else delete d.render_options.workflow_template_id;
                      })}
                      className="w-full bg-slate-900 border border-emerald-500/35 rounded-lg px-2.5 py-2 text-slate-100"
                    >
                      <option value="">自动（按各分镜 h3_mode 使用标准原生图）</option>
                      {(styleTemplates.workflow_templates || []).map((wt) => (
                        <option key={wt.id} value={wt.id}>[{wt.category}] {wt.name}</option>
                      ))}
                    </select>
                  </div>
                )}
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5 text-xs">
                <div>
                  <label className="block text-slate-400 mb-1">故事梗概</label>
                  <textarea
                    rows={3}
                    value={draft.logline || ''}
                    onChange={(e) => mutate((d) => { d.logline = e.target.value; })}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100 leading-relaxed"
                  />
                </div>
                <div>
                  <BilingualPromptField
                    label="冻结视觉画风定义（去画师名、可观察描述，生资产图自动注入）"
                    rows={3}
                    enValue={draft.style_anchor?.description ?? draft.style ?? ''}
                    zhValue={draft.style_anchor?.description_zh ?? ''}
                    onChangeEn={(val) => mutate((d) => {
                      d.style = val;
                      d.style_anchor = { ...(d.style_anchor || {}), description: val };
                    })}
                    onChangeZh={(val) => mutate((d) => {
                      d.style_anchor = { ...(d.style_anchor || {}), description_zh: val };
                    })}
                    onSubmitZhRevision={onSubmitZhPromptRevision ? (payload) => onSubmitZhPromptRevision('style', 'style_anchor', '全局视觉画风定义', payload) : undefined}
                    onOpenHistory={onOpenHistory}
                  />
                </div>
              </div>
            </div>
          </section>

          {/* Optional [REF]: rea-video Reference & Traceability */}
          {(draft.remake?.rea_dir || reference) && (
            <section id="rea-reference" className="space-y-3">
              <SectionHeader
                badge="REF"
                tone="violet"
                title="参考片与 rea-video 溯源"
                subtitle="原片帧对照与改编说明"
                className=""
                actions={
                  reference?.video_md_preview && (
                    <button
                      type="button"
                      onClick={() => setShowRefMd((v) => !v)}
                      className="px-2.5 py-1 rounded-lg bg-violet-600/20 hover:bg-violet-600/35 text-violet-200 border border-violet-500/30 text-xs cursor-pointer"
                    >
                      {showRefMd ? '收起原始拆解摘要' : '查看原始 rea-video 拆解摘要'}
                    </button>
                  )
                }
              />
              <div className="rounded-2xl bg-[#131722] border border-violet-500/40 p-5 space-y-3">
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
              </div>
            </section>
          )}

          {/* [03] Rhythm & Moments */}
          <section className="space-y-3">
            <SectionHeader
              badge="03"
              title="节奏曲线与高光时刻"
              subtitle="镜头时长分布与情绪锚点"
              className=""
              actions={
                <>
                  <button
                    type="button"
                    onClick={() => onOpenRegen({
                      targetType: 'rhythm',
                      targetId: 'rhythm_moments',
                      targetLabel: '节奏曲线与高光锚点',
                      currentPrompt: JSON.stringify({ rhythm, moments }, null, 2),
                      defaultMode: 'ai_revise',
                      placeholder: '例如：在第 3 镜高潮前加一个 0.5 秒的静默反差停顿，并在结尾加一个金句高光锚点…',
                    })}
                    className="px-2.5 py-1 rounded-lg bg-indigo-600/20 hover:bg-indigo-600/40 text-xs text-indigo-300 border border-indigo-500/30 cursor-pointer"
                  >
                    ✨ 让 AI 修订高光/节奏
                  </button>
                  <button type="button" onClick={addMoment} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700 cursor-pointer">
                    + 手动添加高光锚点
                  </button>
                </>
              }
            />
            <div className="rounded-2xl bg-[#131722] border border-slate-800 p-5 space-y-4">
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
            </div>
          </section>

          {/* [04] Cast & Voice Strategy */}
          <section className="space-y-3">
            <SectionHeader
              badge="04"
              title="角色定妆与定音方案"
              subtitle="外貌设定与声线绑定"
              className=""
              actions={
                <>
                  <button
                    type="button"
                    onClick={() => onOpenRegen({
                      targetType: 'cast_image',
                      targetId: 'cast_all',
                      targetLabel: '角色设定与阵容',
                      currentPrompt: JSON.stringify(cast, null, 2),
                      defaultMode: 'ai_revise',
                      placeholder: '例如：新增一个搞笑配角，或把主角服装改成更醒目的红色外套…',
                    })}
                    className="px-2.5 py-1 rounded-lg bg-indigo-600/20 hover:bg-indigo-600/40 text-xs text-indigo-300 border border-indigo-500/30 cursor-pointer"
                  >
                    ✨ 让 AI 修订角色
                  </button>
                  <button type="button" onClick={addCast} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700 cursor-pointer">
                    + 手动新增角色
                  </button>
                </>
              }
            />
            <div className="rounded-2xl bg-[#131722] border border-slate-800 p-5 space-y-3">
            {cast.length === 0 ? (
              <div className="text-xs text-slate-500 py-3">暂无角色定义，可点击右上角手动新增或让 AI 补全。</div>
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
                        value={c.sheet_mode || 'standard'}
                        onChange={(e) => mutate((d) => { d.cast[idx].sheet_mode = e.target.value; })}
                        className="md:col-span-3 bg-slate-950 border border-slate-700 rounded-lg px-2 py-1.5"
                      >
                        {Object.entries(CAST_SHEET_MODE_LABELS).map(([k, v]) => <option key={k} value={k}>定妆卡：{v}</option>)}
                      </select>
                      <select
                        value={c.image_provider || 'agent_image'}
                        onChange={(e) => mutate((d) => { d.cast[idx].image_provider = e.target.value; })}
                        className="md:col-span-2 bg-slate-950 border border-slate-700 rounded-lg px-2 py-1.5"
                      >
                        {Object.entries(IMAGE_PROVIDER_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                      </select>
                      <select
                        value={c.voice_provider || 'bootstrap_first'}
                        onChange={(e) => mutate((d) => { d.cast[idx].voice_provider = e.target.value; })}
                        className="md:col-span-3 bg-slate-950 border border-slate-700 rounded-lg px-2 py-1.5"
                      >
                        {Object.entries(VOICE_PROVIDER_LABELS).map(([k, v]) => <option key={k} value={k}>定音：{v}</option>)}
                      </select>
                      <div className="md:col-span-2 flex items-center justify-end gap-2">
                        {assets?.cast_voices?.[c.id] && (
                          <button
                            type="button"
                            onClick={() => onResetItem('voices', c.id)}
                            className="px-2 py-1 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30 hover:bg-amber-500/30 cursor-pointer"
                          >
                            标重录
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => mutate((d) => { d.cast.splice(idx, 1); })}
                          className="text-rose-400 hover:text-rose-300 cursor-pointer"
                        >
                          删
                        </button>
                      </div>
                    </div>
                    {(c.sheet_mode === 'deluxe' || c.sheet_mode === 'deluxe_sheet') && (
                      <div className="flex items-center justify-between gap-2 rounded-lg bg-indigo-950/30 border border-indigo-500/30 px-2.5 py-1.5 text-[11px] text-indigo-200">
                        <span>💎 豪华多格设定卡模式：将按 3:4 竖版生成「主形象 + 6角度 + 面部/眼眸/面料/配饰特写 + 4表情 + 色卡 + 3光线测试」</span>
                        <a
                          href="/api/template-media/deluxe_character_sheet_example.jpg"
                          target="_blank"
                          rel="noreferrer"
                          className="px-2 py-0.5 rounded bg-indigo-600/80 hover:bg-indigo-500 text-white shrink-0"
                        >
                          🖼️ 查看排版示例图
                        </a>
                      </div>
                    )}
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                      <BilingualPromptField
                        label="外貌、服装与辨识特征设定"
                        rows={2}
                        enValue={c.description || ''}
                        zhValue={c.description_zh || ''}
                        onChangeEn={(val) => mutate((d) => { d.cast[idx].description = val; })}
                        onChangeZh={(val) => mutate((d) => { d.cast[idx].description_zh = val; })}
                        onSubmitZhRevision={onSubmitZhPromptRevision ? (payload) => onSubmitZhPromptRevision('cast_image', c.id, `角色设定 · ${c.name}`, payload) : undefined}
                      />
                      <BilingualPromptField
                        label="声线与情绪特征描述"
                        rows={2}
                        enValue={c.voice_prompt || ''}
                        zhValue={c.voice_prompt_zh || ''}
                        onChangeEn={(val) => mutate((d) => { d.cast[idx].voice_prompt = val; })}
                        onChangeZh={(val) => mutate((d) => { d.cast[idx].voice_prompt_zh = val; })}
                        onSubmitZhRevision={onSubmitZhPromptRevision ? (payload) => onSubmitZhPromptRevision('cast_voice', c.id, `角色声线 · ${c.name}`, payload) : undefined}
                      />
                    </div>
                    {/* Cast Variations (Wardrobe / Injury states sharing same voice & face) */}
                    <div className="pt-1 border-t border-slate-800/80 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[11px] text-slate-400">形态变体（换装 / 战损 / 淋雨，共享同一声纹与五官）：</span>
                        <button
                          type="button"
                          onClick={() => addCastVariation(idx)}
                          className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-200 border border-slate-700 cursor-pointer"
                        >
                          + 添加形态变体
                        </button>
                      </div>
                      {(c.variations || []).length > 0 && (
                        <div className="space-y-1.5">
                          {c.variations.map((v, vIdx) => (
                            <div key={v.id || vIdx} className="grid grid-cols-1 md:grid-cols-12 gap-2 items-center bg-slate-950/70 border border-slate-800 rounded-lg p-2">
                              <input
                                value={v.label || ''}
                                onChange={(e) => mutate((d) => { d.cast[idx].variations[vIdx].label = e.target.value; })}
                                placeholder="变体名（如 战损版）"
                                className="md:col-span-3 bg-slate-900 border border-slate-700 rounded px-2 py-1 text-slate-100"
                              />
                              <input
                                value={v.change_reason || ''}
                                onChange={(e) => mutate((d) => { d.cast[idx].variations[vIdx].change_reason = e.target.value; })}
                                placeholder="只改动部位（如 脸颊擦伤、左袖破损）"
                                className="md:col-span-8 bg-slate-900 border border-slate-700 rounded px-2 py-1 text-slate-200"
                              />
                              <button
                                type="button"
                                onClick={() => mutate((d) => { d.cast[idx].variations.splice(vIdx, 1); })}
                                className="md:col-span-1 text-rose-400 hover:text-rose-300 text-center cursor-pointer"
                              >
                                删
                              </button>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
            </div>
          </section>

          {/* [05] Unmanned Scenes & Plot-Critical Props */}
          <section className="space-y-3">
            <SectionHeader
              badge="05"
              title="场景空景与关键道具"
              subtitle="无人空景锚定空间轴线 · 仅收录推动剧情的关键物件"
              className=""
              actions={
                <>
                  <button type="button" onClick={addScene} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700 cursor-pointer">
                    + 新增场景空景
                  </button>
                  <button type="button" onClick={addProp} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700 cursor-pointer">
                    + 新增关键道具
                  </button>
                </>
              }
            />
            <div className="rounded-2xl bg-[#131722] border border-slate-800 p-5 space-y-4 text-xs">
              {scenes.length === 0 && propsList.length === 0 ? (
                <div className="text-slate-400">暂无固定场景或关键道具（单镜短片可留空；多镜同场景或后续升级连续剧时推荐补齐）。</div>
              ) : (
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <div className="space-y-2.5">
                    <div className="font-semibold text-slate-200">🏞️ 无人空景场景（{scenes.length}）</div>
                    {scenes.map((sc, sIdx) => (
                      <div key={sc.id || sIdx} className="rounded-xl bg-slate-900/70 border border-slate-800 p-3 space-y-2">
                        <div className="flex items-center gap-2">
                          <input
                            value={sc.name || ''}
                            onChange={(e) => mutate((d) => { d.scenes[sIdx].name = e.target.value; })}
                            placeholder="场景名（如 高空办公室）"
                            className="flex-1 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1 text-white"
                          />
                          <select
                            value={sc.time_of_day || '上午'}
                            onChange={(e) => mutate((d) => { d.scenes[sIdx].time_of_day = e.target.value; })}
                            className="bg-slate-950 border border-slate-700 rounded-lg px-2 py-1 text-slate-200"
                          >
                            {TIME_OF_DAY_OPTIONS.map((t) => <option key={t} value={t}>{t}</option>)}
                          </select>
                          <button type="button" onClick={() => mutate((d) => { d.scenes.splice(sIdx, 1); })} className="text-rose-400 cursor-pointer">删</button>
                        </div>
                        <BilingualPromptField
                          label="空景提示词（无人、无剧情道具）"
                          rows={2}
                          enValue={sc.prompt || ''}
                          zhValue={sc.prompt_zh || ''}
                          onChangeEn={(val) => mutate((d) => { d.scenes[sIdx].prompt = val; })}
                          onChangeZh={(val) => mutate((d) => { d.scenes[sIdx].prompt_zh = val; })}
                          onSubmitZhRevision={onSubmitZhPromptRevision ? (payload) => onSubmitZhPromptRevision('scene', sc.id, `场景空景 · ${sc.name}`, payload) : undefined}
                        />
                      </div>
                    ))}
                  </div>
                  <div className="space-y-2.5">
                    <div className="font-semibold text-slate-200">🔑 剧情关键道具（{propsList.length}）</div>
                    {propsList.map((pr, pIdx) => (
                      <div key={pr.id || pIdx} className="rounded-xl bg-slate-900/70 border border-slate-800 p-3 space-y-2">
                        <div className="flex items-center gap-2">
                          <input
                            value={pr.name || ''}
                            onChange={(e) => mutate((d) => { d.props[pIdx].name = e.target.value; })}
                            placeholder="道具名（如 量子U盘 / 红宝石皇冠）"
                            className="flex-1 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1 text-white"
                          />
                          <button type="button" onClick={() => mutate((d) => { d.props.splice(pIdx, 1); })} className="text-rose-400 cursor-pointer">删</button>
                        </div>
                        <BilingualPromptField
                          label="道具特写提示词（浅底、无手部出镜）"
                          rows={2}
                          enValue={pr.prompt || ''}
                          zhValue={pr.prompt_zh || ''}
                          onChangeEn={(val) => mutate((d) => { d.props[pIdx].prompt = val; })}
                          onChangeZh={(val) => mutate((d) => { d.props[pIdx].prompt_zh = val; })}
                          onSubmitZhRevision={onSubmitZhPromptRevision ? (payload) => onSubmitZhPromptRevision('prop', pr.id, `关键道具 · ${pr.name}`, payload) : undefined}
                        />
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </section>

          {/* [06] Segmented BGM Plan */}
          <section className="space-y-3">
            <SectionHeader
              badge="06"
              title="配乐分段规划"
              subtitle="全局或分段 BGM 策略"
              className=""
              actions={
                <>
                  <button
                    type="button"
                    onClick={() => onOpenRegen({
                      targetType: 'bgm',
                      targetId: 'bgm_all',
                      targetLabel: '整体配乐规划',
                      currentPrompt: JSON.stringify(bgmSegments, null, 2),
                      defaultMode: 'ai_revise',
                      placeholder: '例如：前半段用紧张悬疑电子乐，后半段反转时切欢快圣诞爵士乐…',
                    })}
                    className="px-2.5 py-1 rounded-lg bg-indigo-600/20 hover:bg-indigo-600/40 text-xs text-indigo-300 border border-indigo-500/30 cursor-pointer"
                  >
                    ✨ 让 AI 修订配乐
                  </button>
                  <button type="button" onClick={addBgm} className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700 cursor-pointer">
                    + 手动新增配乐段
                  </button>
                </>
              }
            />
            <div className="rounded-2xl bg-[#131722] border border-slate-800 p-5 space-y-3">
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
                    {/* Scope Selector: by Shots vs by Time Range (start_sec ~ end_sec) */}
                    {(() => {
                      const useTimeRange = b.start_sec != null || b.end_sec != null;
                      return (
                        <div className="space-y-2 pt-1 border-t border-slate-800/80">
                          <div className="flex items-center justify-between gap-2 flex-wrap">
                            <div className="flex items-center gap-2">
                              <span className="text-slate-400">覆盖范围方式：</span>
                              <div className="inline-flex rounded-lg bg-slate-950 border border-slate-700 p-0.5 text-[11px]">
                                <button
                                  type="button"
                                  onClick={() => mutate((d) => {
                                    const seg = d.bgm_segments[idx];
                                    delete seg.start_sec;
                                    delete seg.end_sec;
                                    if (!seg.shots || seg.shots.length === 0) seg.shots = shots.map((sh) => sh.id);
                                  })}
                                  className={`px-2 py-0.5 rounded cursor-pointer ${!useTimeRange ? 'bg-indigo-600 text-white' : 'text-slate-400'}`}
                                >
                                  按分镜关联
                                </button>
                                <button
                                  type="button"
                                  onClick={() => mutate((d) => {
                                    const seg = d.bgm_segments[idx];
                                    seg.start_sec = seg.start_sec ?? 0;
                                    seg.end_sec = seg.end_sec ?? Number(shots.reduce((a, sh) => a + Number(sh.duration_sec || 0), 0).toFixed(1));
                                  })}
                                  className={`px-2 py-0.5 rounded cursor-pointer ${useTimeRange ? 'bg-indigo-600 text-white' : 'text-slate-400'}`}
                                >
                                  按时间段指定
                                </button>
                              </div>
                            </div>
                            {!useTimeRange && (
                              <button
                                type="button"
                                onClick={() => mutate((d) => { d.bgm_segments[idx].shots = shots.map((sh) => sh.id); })}
                                className="text-[11px] text-indigo-300 hover:underline cursor-pointer"
                              >
                                全选整片分镜
                              </button>
                            )}
                          </div>
                          {useTimeRange ? (
                            <div className="flex items-center gap-2 text-[11px]">
                              <span className="text-slate-400">开始(秒)</span>
                              <input
                                type="number"
                                step="0.5"
                                min="0"
                                value={b.start_sec ?? 0}
                                onChange={(e) => mutate((d) => { d.bgm_segments[idx].start_sec = Number(e.target.value) || 0; })}
                                className="w-24 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-slate-100"
                              />
                              <span className="text-slate-400">~ 结束(秒)</span>
                              <input
                                type="number"
                                step="0.5"
                                min="0.5"
                                value={b.end_sec ?? 10}
                                onChange={(e) => mutate((d) => { d.bgm_segments[idx].end_sec = Number(e.target.value) || 1; })}
                                className="w-24 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-slate-100"
                              />
                            </div>
                          ) : (
                            <div className="flex flex-wrap gap-1.5">
                              {shots.map((sh) => {
                                const on = (b.shots || []).includes(sh.id);
                                return (
                                  <button
                                    key={sh.id}
                                    type="button"
                                    onClick={() => mutate((d) => {
                                      const arr = d.bgm_segments[idx].shots || [];
                                      const p = arr.indexOf(sh.id);
                                      if (p >= 0 && arr.length > 1) arr.splice(p, 1);
                                      else if (p < 0) arr.push(sh.id);
                                      d.bgm_segments[idx].shots = arr;
                                    })}
                                    className={`px-2 py-0.5 rounded-full border text-[10px] font-mono cursor-pointer ${
                                      on ? 'bg-emerald-600/25 border-emerald-500/50 text-emerald-200' : 'bg-slate-950 border-slate-700 text-slate-500'
                                    }`}
                                  >
                                    {sh.id}
                                  </button>
                                );
                              })}
                            </div>
                          )}
                        </div>
                      );
                    })()}
                    <BilingualPromptField
                      label="配乐风格与乐器提示词（BGM Prompt）"
                      rows={2}
                      enValue={b.description || ''}
                      zhValue={b.description_zh || ''}
                      onChangeEn={(val) => mutate((d) => { d.bgm_segments[idx].description = val; })}
                      onChangeZh={(val) => mutate((d) => { d.bgm_segments[idx].description_zh = val; })}
                      placeholderZh="配乐风格与乐器中文描述（如：史诗交响乐弦乐铺底，紧张压迫感，无主唱人声）"
                      placeholderEn="English BGM prompt for ACE-Step / music generator"
                      onSubmitZhRevision={onSubmitZhPromptRevision ? (payload) => onSubmitZhPromptRevision({
                        targetType: 'bgm', targetId: b.id, targetLabel: `配乐分段 · ${b.id}`, ...payload,
                      }) : undefined}
                      onOpenHistory={onOpenHistory}
                    />
                  </div>
                ))}
              </div>
            )}
            </div>
          </section>

          {/* [07] Director-Grade Detailed Shot Cards (with Scheme A Nested Composite White-Model Shot Groups) */}
          <section className="space-y-3">
            <SectionHeader
              badge="07"
              title="导演级分镜明细"
              subtitle={`共 ${shots.length} 镜${shotGroups.length > 0 ? ` · 含 ${shotGroups.length} 个白模分镜组` : ''}`}
              className=""
              actions={
                <>
                  <button
                    type="button"
                    onClick={addShotGroup}
                    className="px-2.5 py-1.5 rounded-lg bg-cyan-600/20 hover:bg-cyan-600/40 text-xs text-cyan-200 border border-cyan-500/35 cursor-pointer"
                  >
                    + 新建白模分镜组
                  </button>
                  <button
                    type="button"
                    onClick={() => onOpenRegen({
                      targetType: 'script',
                      targetId: 'shots_plan',
                      targetLabel: '分镜编排结构',
                      currentPrompt: shots.map((s) => `${s.id} (${s.duration_sec}s): ${s.title}`).join('\n'),
                      defaultMode: 'ai_revise',
                      placeholder: '例如：把第 3 镜拆成两个镜头，或者在最后加一个 5 秒的反转彩蛋镜…',
                    })}
                    className="px-2.5 py-1.5 rounded-lg bg-indigo-600/20 hover:bg-indigo-600/40 text-xs text-indigo-300 border border-indigo-500/30 cursor-pointer"
                  >
                    ✨ 让 AI 调整分镜
                  </button>
                  <button type="button" onClick={addShot} className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700 cursor-pointer">
                    + 手动新增分镜
                  </button>
                </>
              }
            />

            {(() => {
              const renderShotCard = (s, idx) => {
                const isOpen = Boolean(expandedShots[s.id]);
                const beats = s.action_beats || {};
                return (
                  <div key={s.id || idx} className="rounded-2xl bg-[#131722] border border-slate-800 overflow-hidden">
                    <div
                      onClick={() => setExpandedShots((prev) => ({ ...prev, [s.id]: !prev[s.id] }))}
                      className="px-4 py-3 flex items-center justify-between gap-3 cursor-pointer hover:bg-slate-900/60 transition"
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <span className="font-mono text-xs px-2 py-0.5 rounded bg-indigo-600/20 text-indigo-300 border border-indigo-500/30 shrink-0">
                          {s.id}
                        </span>
                        {s.group_id && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-cyan-600/25 text-cyan-200 border border-cyan-500/40 font-mono shrink-0">
                            🎬 {shotGroups.find((g) => g.id === s.group_id)?.title || s.group_id}
                          </span>
                        )}
                        {s.representative && (
                          <span className="text-[11px] px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/40 shrink-0">
                            ⭐ 先验代表镜
                          </span>
                        )}
                        <strong className="text-sm text-white truncate">{s.title || '未命名分镜'}</strong>
                        {(s.audio_guide || (s.audio_guide_mode && s.audio_guide_mode !== 'none')) && (
                          <span className="px-1.5 py-0.5 rounded bg-fuchsia-500/20 text-fuchsia-300 border border-fuchsia-500/30 text-[10px] shrink-0">
                            🎤 音频驱动
                          </span>
                        )}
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

                    {!isOpen && (
                      <div className="px-4 pb-3 text-xs text-slate-400 grid grid-cols-1 md:grid-cols-3 gap-2 border-t border-slate-800/60 pt-2">
                        <div className="truncate"><strong className="text-slate-300">运镜：</strong>{s.camera_zh || s.camera || '—'}</div>
                        <div className="truncate"><strong className="text-slate-300">台词：</strong>{s.dialogue || '（无对白）'}</div>
                        <div className="truncate"><strong className="text-slate-300">收势/连贯：</strong>{s.action_beats_zh?.end || beats.end || s.continuity_zh || s.continuity || '—'}</div>
                      </div>
                    )}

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
                              onClick={() => onOpenRegen({
                                targetType: 'shot_video',
                                targetId: s.id,
                                targetLabel: `分镜 · ${s.id} (${s.title || ''})`,
                                currentPrompt: s.prompt || '',
                                currentProvider: s.video_provider || 'colab_h3',
                                providerOptions: VIDEO_PROVIDER_LABELS,
                              })}
                              className="px-2 py-1 rounded bg-indigo-600/20 text-indigo-300 border border-indigo-500/30 cursor-pointer"
                            >
                              🔄 修订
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

                        {/* Per-Shot Video Directing Style, Node Workflow Template & Cloud Quality Override */}
                        {(() => {
                          const vStyles = styleTemplates.video_styles || [];
                          const qPresets = styleTemplates.quality_presets || [];
                          const wfTpls = styleTemplates.workflow_templates || [];
                          const curVs = vStyles.find((x) => x.id === (s.video_style_id || 'none'));
                          const curWf = wfTpls.find((x) => x.id === (s.workflow_template_id || ''));
                          const curWfParams = s.workflow_params || {};
                          return (
                            <div className="rounded-xl bg-slate-950/55 border border-slate-800 p-2.5 space-y-2">
                              <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                                <div>
                                  <label className="block text-cyan-300 mb-1">🎬 本镜单镜拍法模板（选定后自动联动节点图与画质）</label>
                                  <select
                                    value={s.video_style_id || 'none'}
                                    onChange={(e) => mutate((d) => {
                                      const nextId = e.target.value;
                                      d.shots[idx].video_style_id = nextId;
                                      const pickedVs = vStyles.find((x) => x.id === nextId);
                                      if (pickedVs && nextId !== 'none') {
                                        if (pickedVs.default_workflow_id) {
                                          d.shots[idx].workflow_template_id = pickedVs.default_workflow_id;
                                          const linkedWf = wfTpls.find((w) => w.id === pickedVs.default_workflow_id);
                                          const nextP = {};
                                          (linkedWf?.params || []).forEach((p) => { nextP[p.key] = p.default; });
                                          Object.assign(nextP, pickedVs.default_workflow_params || {});
                                          if (Object.keys(nextP).length > 0) d.shots[idx].workflow_params = nextP;
                                          else delete d.shots[idx].workflow_params;
                                        }
                                        if (pickedVs.recommended_quality) {
                                          d.shots[idx].quality_preset = pickedVs.recommended_quality;
                                        }
                                      }
                                    })}
                                    className="w-full bg-slate-900 border border-cyan-500/40 rounded-lg px-2.5 py-1.5 text-slate-100"
                                  >
                                    {(vStyles.length > 0 ? vStyles : [{ id: 'none', name: '无固定风格（按 H3 官方规范自由发挥）', category: '通用' }]).map((vs) => (
                                      <option key={vs.id} value={vs.id}>[{vs.category}] {vs.name}</option>
                                    ))}
                                  </select>
                                </div>
                                <div>
                                  <label className="block text-emerald-300 mb-1">
                                    🧩 ComfyUI 节点工作流{curVs?.default_workflow_id && s.workflow_template_id === curVs.default_workflow_id ? '（已自动联动 · 可覆写）' : '（可覆写）'}
                                  </label>
                                  <select
                                    value={s.workflow_template_id || ''}
                                    onChange={(e) => mutate((d) => {
                                      if (e.target.value) {
                                        d.shots[idx].workflow_template_id = e.target.value;
                                        const picked = wfTpls.find((x) => x.id === e.target.value);
                                        if (picked?.params?.length) {
                                          const initP = { ...(d.shots[idx].workflow_params || {}) };
                                          picked.params.forEach((p) => {
                                            if (initP[p.key] === undefined) initP[p.key] = p.default;
                                          });
                                          d.shots[idx].workflow_params = initP;
                                        }
                                      } else {
                                        delete d.shots[idx].workflow_template_id;
                                        delete d.shots[idx].workflow_params;
                                      }
                                    })}
                                    className="w-full bg-slate-900 border border-emerald-500/40 rounded-lg px-2.5 py-1.5 text-slate-100"
                                  >
                                    <option value="">跟随全片默认工作流</option>
                                    {wfTpls.map((wt) => (
                                      <option key={wt.id} value={wt.id}>[{wt.category}] {wt.name}</option>
                                    ))}
                                  </select>
                                </div>
                                <div>
                                  <label className="block text-slate-400 mb-1">🔥 本镜云端画质档位</label>
                                  <select
                                    value={s.quality_preset || ''}
                                    onChange={(e) => mutate((d) => {
                                      if (e.target.value) d.shots[idx].quality_preset = e.target.value;
                                      else delete d.shots[idx].quality_preset;
                                    })}
                                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                                  >
                                    <option value="">跟随全片默认档位</option>
                                    {qPresets.map((qp) => (
                                      <option key={qp.id} value={qp.id}>{qp.name}</option>
                                    ))}
                                  </select>
                                </div>
                              </div>
                              {curWf && (curWf.params || []).length > 0 && (
                                <div className="rounded-lg bg-emerald-950/20 border border-emerald-500/30 p-2 space-y-1.5">
                                  <div className="text-[11px] text-emerald-300 font-medium">
                                    🎛️ 节点模板动态参数（{curWf.name}）
                                  </div>
                                  <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-2">
                                    {curWf.params.map((p) => (
                                      <div key={p.key}>
                                        <label className="block text-[10px] text-slate-400 mb-0.5 truncate" title={p.label}>{p.label}</label>
                                        {p.type === 'select' && Array.isArray(p.options) ? (
                                          <select
                                            value={curWfParams[p.key] ?? p.default ?? ''}
                                            onChange={(e) => mutate((d) => {
                                              d.shots[idx].workflow_params = { ...(d.shots[idx].workflow_params || {}), [p.key]: e.target.value };
                                            })}
                                            className="w-full bg-slate-900 border border-slate-700 rounded px-2 py-1 text-[11px] text-slate-100"
                                          >
                                            {p.options.map((opt) => <option key={opt} value={opt}>{opt}</option>)}
                                          </select>
                                        ) : p.type === 'number' ? (
                                          <input
                                            type="number"
                                            min={p.min}
                                            max={p.max}
                                            step={p.step || 0.05}
                                            value={curWfParams[p.key] ?? p.default ?? 0}
                                            onChange={(e) => mutate((d) => {
                                              d.shots[idx].workflow_params = { ...(d.shots[idx].workflow_params || {}), [p.key]: Number(e.target.value) };
                                            })}
                                            className="w-full bg-slate-900 border border-slate-700 rounded px-2 py-1 font-mono text-[11px] text-amber-200"
                                          />
                                        ) : (
                                          <input
                                            type="text"
                                            placeholder={p.placeholder || ''}
                                            value={curWfParams[p.key] ?? p.default ?? ''}
                                            onChange={(e) => mutate((d) => {
                                              d.shots[idx].workflow_params = { ...(d.shots[idx].workflow_params || {}), [p.key]: e.target.value };
                                            })}
                                            className="w-full bg-slate-900 border border-slate-700 rounded px-2 py-1 font-mono text-[11px] text-slate-100"
                                          />
                                        )}
                                      </div>
                                    ))}
                                  </div>
                                  {curWf.prompt_guide_zh && (
                                    <div className="text-[10px] text-slate-400">✍️ 节点模板提示词建议：{curWf.prompt_guide_zh}</div>
                                  )}
                                </div>
                              )}
                              {curVs && curVs.id !== 'none' && (
                                <div className="text-[11px] text-cyan-200/85 bg-cyan-950/25 border border-cyan-500/25 rounded-lg px-2.5 py-1">
                                  🎥 运镜建议：{curVs.camera_recipe} · 💡 {curVs.tips}
                                </div>
                              )}
                            </div>
                          );
                        })()}

                        {/* Orthogonal MV Audio Guide: (1) Drive Intent × (2) Audio Source */}
                        {(() => {
                          const hasLocalGlobalAudio = audio.mode === 'source_audio' || Boolean(assets?.has_source_audio);
                          const hasCloudOnlyBgm = !hasLocalGlobalAudio && bgmSegments.some((b) => b.provider === 'colab_acestep');
                          const inferIntent = () => {
                            if (s.audio_guide_intent) return s.audio_guide_intent;
                            if (s.audio_guide_mode === 'slice_vocals') return 'lip_sync';
                            if (s.audio_guide_mode === 'slice_source_audio') return 'beat_sync';
                            if (s.audio_guide_mode === 'local_file' || s.audio_guide) return 'lip_sync';
                            return 'none';
                          };
                          const inferSource = (intentVal) => {
                            if (intentVal === 'none') return 'none';
                            if (s.audio_guide_mode === 'local_file') return 'local_file';
                            if (s.audio_guide_mode === 'slice_vocals' || s.audio_guide_mode === 'slice_source_audio') return 'global_slice';
                            return hasLocalGlobalAudio ? 'global_slice' : 'local_file';
                          };
                          const agIntent = inferIntent();
                          const agSource = inferSource(agIntent);
                          const hasAgFile = Boolean(assets?.shot_audio_guides?.[s.id]);

                          const syncFields = (nextIntent, nextSource) => {
                            mutate((d) => {
                              const cur = d.shots[idx];
                              cur.audio_guide_intent = nextIntent;
                              if (nextIntent === 'none' || nextSource === 'none') {
                                cur.audio_guide_intent = 'none';
                                cur.audio_guide_mode = 'none';
                                delete cur.audio_guide;
                              } else if (nextSource === 'local_file') {
                                cur.audio_guide_mode = 'local_file';
                                if (!cur.audio_guide) cur.audio_guide = `shots/${cur.id}/audio_guide.wav`;
                              } else {
                                cur.audio_guide_mode = nextIntent === 'lip_sync' ? 'slice_vocals' : 'slice_source_audio';
                                cur.audio_guide = `shots/${cur.id}/audio_guide.wav`;
                              }
                            });
                          };

                          return (
                            <div className="bg-fuchsia-950/15 border border-fuchsia-500/25 rounded-xl p-3 space-y-2">
                              <div className="flex items-center justify-between gap-2 flex-wrap">
                                <label className="text-fuchsia-200 font-medium">🎤 生视频音频驱动（对口型 / 动作卡点，可选）</label>
                                {hasAgFile && (
                                  <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                                    本镜音频已就绪
                                  </span>
                                )}
                              </div>
                              <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                                <div>
                                  <label className="block text-[11px] text-slate-400 mb-1">1. 驱动方式（决定提示词与干声偏好）</label>
                                  <select
                                    value={agIntent}
                                    onChange={(e) => {
                                      const ni = e.target.value;
                                      const ns = ni === 'none' ? 'none' : (agSource === 'none' ? (hasLocalGlobalAudio ? 'global_slice' : 'local_file') : agSource);
                                      syncFields(ni, ns);
                                    }}
                                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                                  >
                                    {Object.entries(AUDIO_GUIDE_INTENT_LABELS).map(([k, v]) => (
                                      <option key={k} value={k}>{v}</option>
                                    ))}
                                  </select>
                                </div>
                                <div>
                                  <label className="block text-[11px] text-slate-400 mb-1">2. 音频来源</label>
                                  <select
                                    value={agSource}
                                    disabled={agIntent === 'none'}
                                    onChange={(e) => syncFields(agIntent, e.target.value)}
                                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100 disabled:opacity-50"
                                  >
                                    {agIntent === 'none' ? (
                                      <option value="none">{AUDIO_GUIDE_SOURCE_LABELS.none}</option>
                                    ) : (
                                      <>
                                        <option value="global_slice" disabled={!hasLocalGlobalAudio}>
                                          {AUDIO_GUIDE_SOURCE_LABELS.global_slice}{!hasLocalGlobalAudio ? '（需先配置本地全局音轨）' : ''}
                                        </option>
                                        <option value="local_file">{AUDIO_GUIDE_SOURCE_LABELS.local_file}</option>
                                      </>
                                    )}
                                  </select>
                                </div>
                              </div>
                              {agIntent !== 'none' && hasCloudOnlyBgm && (
                                <div className="text-[11px] text-amber-300/90 bg-amber-950/30 border border-amber-500/25 rounded-lg px-2.5 py-1.5">
                                  ⚠️ 当前配乐为云端动态生成（开机前本地暂无音频文件），不支持引用全局切片；如需驱动本镜请选择「直接指定本镜本地音频文件」或关闭。
                                </div>
                              )}
                              {agIntent !== 'none' && agSource === 'local_file' && (
                                <input
                                  value={s.audio_guide || ''}
                                  onChange={(e) => mutate((d) => { d.shots[idx].audio_guide = e.target.value; })}
                                  placeholder="填写本镜本地音频路径，如 shots/shot_01/audio_guide.wav"
                                  className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-200"
                                />
                              )}
                              {hasAgFile && agIntent !== 'none' && (
                                <audio
                                  controls
                                  className="w-full h-8"
                                  src={`/api/works/${encodeURIComponent(workId)}/shot-audio-guide/${encodeURIComponent(s.id)}`}
                                />
                              )}
                            </div>
                          );
                        })()}

                        {/* First & Last Frame Source Selectors (AI Generate / Prev Tail / Next Start / Local File) */}
                        {(() => {
                          const nextShot = shots[idx + 1];
                          const inferStartMode = () => {
                            if (s.keyframe_start_mode) return s.keyframe_start_mode;
                            if (s.h3_mode === 'motion_extend') return 'prev_tail';
                            if (s.h3_mode === 'video_drive' && !s.keyframe_start) return 'none';
                            if (s.image_provider === 'local_file') return 'local_file';
                            return 'ai_generate';
                          };
                          const inferEndMode = () => {
                            if (s.keyframe_end_mode) return s.keyframe_end_mode;
                            if (!s.keyframe_end) return 'none';
                            if (nextShot && (s.keyframe_end === nextShot.keyframe_start || s.keyframe_end.includes(`/${nextShot.id}/`))) {
                              return 'next_start';
                            }
                            if (s.keyframe_end.startsWith(`shots/${s.id}/`)) return 'ai_generate';
                            return 'local_file';
                          };
                          const startMode = inferStartMode();
                          const endMode = inferEndMode();

                          const setStartMode = (m) => {
                            mutate((d) => {
                              const cur = d.shots[idx];
                              cur.keyframe_start_mode = m;
                              if (m === 'ai_generate') {
                                cur.keyframe_start = `shots/${cur.id}/keyframe_start.jpg`;
                                if (cur.h3_mode === 'motion_extend') cur.h3_mode = 'ref2va';
                                if (cur.image_provider === 'local_file' || cur.image_provider === 'none') cur.image_provider = 'agent_image';
                              } else if (m === 'prev_tail') {
                                cur.h3_mode = 'motion_extend';
                                cur.image_provider = 'none';
                                delete cur.keyframe_start;
                              } else if (m === 'local_file') {
                                cur.image_provider = 'local_file';
                                if (!cur.keyframe_start) cur.keyframe_start = `shots/${cur.id}/keyframe_start.jpg`;
                                if (cur.h3_mode === 'motion_extend') cur.h3_mode = 'ref2va';
                              } else {
                                cur.image_provider = 'none';
                                delete cur.keyframe_start;
                              }
                            });
                          };

                          const setEndMode = (m) => {
                            mutate((d) => {
                              const cur = d.shots[idx];
                              cur.keyframe_end_mode = m;
                              if (m === 'none') {
                                delete cur.keyframe_end;
                                delete cur.keyframe_end_prompt;
                              } else if (m === 'ai_generate') {
                                cur.keyframe_end = `shots/${cur.id}/keyframe_end.jpg`;
                              } else if (m === 'next_start' && d.shots[idx + 1]) {
                                const ns = d.shots[idx + 1];
                                cur.keyframe_end = ns.keyframe_start || `shots/${ns.id}/keyframe_start.jpg`;
                              } else if (m === 'local_file') {
                                if (!cur.keyframe_end) cur.keyframe_end = `shots/${cur.id}/keyframe_end.jpg`;
                              }
                            });
                          };

                          return (
                            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 bg-slate-900/60 border border-slate-800/80 rounded-xl p-3">
                              {/* Start Frame Control */}
                              <div className="space-y-2">
                                <label className="block text-slate-300 font-medium">首帧方案（开场画面）</label>
                                <select
                                  value={startMode}
                                  onChange={(e) => setStartMode(e.target.value)}
                                  className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                                >
                                  {Object.entries(KEYFRAME_START_MODE_LABELS)
                                    .filter(([k]) => !(idx === 0 && k === 'prev_tail'))
                                    .map(([k, v]) => (
                                      <option key={k} value={k}>{v}</option>
                                    ))}
                                </select>
                                {startMode === 'ai_generate' && (
                                  <BilingualPromptField
                                    label="首帧生图提示词（可选）"
                                    rows={2}
                                    enValue={s.keyframe_start_prompt || ''}
                                    zhValue={s.keyframe_start_prompt_zh || ''}
                                    onChangeEn={(val) => mutate((d) => { d.shots[idx].keyframe_start_prompt = val; })}
                                    onChangeZh={(val) => mutate((d) => { d.shots[idx].keyframe_start_prompt_zh = val; })}
                                    placeholderZh="首帧生图中文描述（留空由 AI 结合本镜起势自动生成）"
                                    placeholderEn="English keyframe start image prompt"
                                    onSubmitZhRevision={onSubmitZhPromptRevision ? (payload) => onSubmitZhPromptRevision({
                                      targetType: 'keyframe', targetId: `${s.id}_start`, targetLabel: `分镜首帧 · ${s.id}`, ...payload,
                                    }) : undefined}
                                  />
                                )}
                                {startMode === 'local_file' && (
                                  <input
                                    value={s.keyframe_start || ''}
                                    onChange={(e) => mutate((d) => { d.shots[idx].keyframe_start = e.target.value; })}
                                    placeholder="填写本地首帧图片路径，如 shots/shot_01/keyframe_start.jpg"
                                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-200"
                                  />
                                )}
                                {startMode === 'prev_tail' && (
                                  <div className="text-[11px] text-indigo-300/90">
                                    渲染时将自动抽取上一镜生成视频的最后一帧作为本镜首帧，无需预画。
                                  </div>
                                )}
                              </div>

                              {/* End Frame Control */}
                              <div className="space-y-2">
                                <label className="block text-slate-300 font-medium">尾帧锁方案（收尾 / 衔接控制）</label>
                                <select
                                  value={endMode}
                                  onChange={(e) => setEndMode(e.target.value)}
                                  className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                                >
                                  {Object.entries(KEYFRAME_END_MODE_LABELS)
                                    .filter(([k]) => !(idx >= shots.length - 1 && k === 'next_start'))
                                    .map(([k, v]) => (
                                      <option key={k} value={k}>{v}</option>
                                    ))}
                                </select>
                                {endMode === 'ai_generate' && (
                                  <BilingualPromptField
                                    label="尾帧生图提示词（可选）"
                                    rows={2}
                                    enValue={s.keyframe_end_prompt || ''}
                                    zhValue={s.keyframe_end_prompt_zh || ''}
                                    onChangeEn={(val) => mutate((d) => { d.shots[idx].keyframe_end_prompt = val; })}
                                    onChangeZh={(val) => mutate((d) => { d.shots[idx].keyframe_end_prompt_zh = val; })}
                                    placeholderZh="尾帧生图中文描述（留空由 AI 结合「收势落地」自动生成）"
                                    placeholderEn="English keyframe end image prompt"
                                    onSubmitZhRevision={onSubmitZhPromptRevision ? (payload) => onSubmitZhPromptRevision({
                                      targetType: 'keyframe', targetId: `${s.id}_end`, targetLabel: `分镜尾帧 · ${s.id}`, ...payload,
                                    }) : undefined}
                                  />
                                )}
                                {endMode === 'local_file' && (
                                  <input
                                    value={s.keyframe_end || ''}
                                    onChange={(e) => mutate((d) => { d.shots[idx].keyframe_end = e.target.value; })}
                                    placeholder="填写本地尾帧图片路径，如 shots/shot_01/keyframe_end.jpg"
                                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-200"
                                  />
                                )}
                                {endMode === 'next_start' && nextShot && (
                                  <div className="text-[11px] text-emerald-300/90 bg-emerald-950/30 border border-emerald-500/25 rounded-lg px-2.5 py-1.5">
                                    🔒 已自动锁定同步 <code className="text-white">{nextShot.id}</code> 首帧（不可单独修改尾帧，如需调整请修改 {nextShot.id} 首帧）。
                                  </div>
                                )}
                                {endMode === 'none' && (
                                  <div className="text-[11px] text-slate-500">
                                    未锁尾帧：视频模型将根据提示词与「收势落地」自由收尾。
                                  </div>
                                )}
                              </div>
                            </div>
                          );
                        })()}

                        {(() => {
                          const beatsZh = s.action_beats_zh || {};
                          const isZh = directorLang === 'zh';
                          const hasAnyEn = Boolean(s.camera || s.lighting || beats.start || beats.peak || beats.end || s.sound_cues || s.continuity);
                          const hasAnyZh = Boolean(s.camera_zh || s.lighting_zh || beatsZh.start || beatsZh.peak || beatsZh.end || s.sound_cues_zh || s.continuity_zh);
                          return (
                            <div className="space-y-2.5 rounded-xl bg-slate-950/40 border border-slate-800/80 p-3">
                              <div className="flex items-center justify-between gap-2 flex-wrap">
                                <span className="text-[11px] font-medium text-slate-300">
                                  🎥 导演分镜细项（运镜 / 布光 / 三段动作 / 音效 / 连贯）
                                </span>
                                <div className="flex items-center gap-1.5">
                                  {isZh && hasAnyEn && !hasAnyZh && (
                                    <span className="text-[10px] text-amber-300">暂无中文翻译，可切「英文原版」查看或直接填中文</span>
                                  )}
                                  <div className="inline-flex rounded-lg bg-slate-950 border border-slate-700/80 p-0.5 text-[11px]">
                                    <button
                                      type="button"
                                      onClick={() => setDirectorLang('zh')}
                                      className={`px-2 py-0.5 rounded-md cursor-pointer ${isZh ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-slate-200'}`}
                                    >
                                      中文
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => setDirectorLang('en')}
                                      className={`px-2 py-0.5 rounded-md cursor-pointer ${!isZh ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-slate-200'}`}
                                    >
                                      英文原版
                                    </button>
                                  </div>
                                </div>
                              </div>

                              <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                                <div>
                                  <label className="block text-slate-400 mb-1">机位与运镜（Camera）</label>
                                  <input
                                    value={isZh ? (s.camera_zh || '') : (s.camera || '')}
                                    onChange={(e) => mutate((d) => { d.shots[idx][isZh ? 'camera_zh' : 'camera'] = e.target.value; })}
                                    placeholder={isZh ? (s.camera || '景别、焦段、机位高度、推拉摇移轨迹（中文）') : 'Camera framing, focal length, movement'}
                                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                                  />
                                </div>
                                <div>
                                  <label className="block text-slate-400 mb-1">布光与色调氛围（Lighting）</label>
                                  <input
                                    value={isZh ? (s.lighting_zh || '') : (s.lighting || '')}
                                    onChange={(e) => mutate((d) => { d.shots[idx][isZh ? 'lighting_zh' : 'lighting'] = e.target.value; })}
                                    placeholder={isZh ? (s.lighting || '色温、主光/轮廓光方向、环境光氛围（中文）') : 'Lighting, color grade, atmosphere'}
                                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                                  />
                                </div>
                              </div>

                              <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                                <div>
                                  <label className="block text-slate-400 mb-1">起势动作（Start · 0.0s）</label>
                                  <input
                                    value={isZh ? (beatsZh.start || '') : (beats.start || '')}
                                    onChange={(e) => mutate((d) => {
                                      const key = isZh ? 'action_beats_zh' : 'action_beats';
                                      d.shots[idx][key] = { ...(d.shots[idx][key] || {}), start: e.target.value };
                                    })}
                                    placeholder={isZh ? (beats.start || '与首帧完全一致的起始姿态') : 'Opening pose at t=0.0s'}
                                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                                  />
                                </div>
                                <div>
                                  <label className="block text-slate-400 mb-1">高潮爆点（Peak）</label>
                                  <input
                                    value={isZh ? (beatsZh.peak || '') : (beats.peak || '')}
                                    onChange={(e) => mutate((d) => {
                                      const key = isZh ? 'action_beats_zh' : 'action_beats';
                                      d.shots[idx][key] = { ...(d.shots[idx][key] || {}), peak: e.target.value };
                                    })}
                                    placeholder={isZh ? (beats.peak || '核心情绪、动作或反转瞬间') : 'Peak action / emotional beat'}
                                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                                  />
                                </div>
                                <div>
                                  <label className="block text-slate-400 mb-1">收势落地（End · 最后 0.8s）</label>
                                  <input
                                    value={isZh ? (beatsZh.end || '') : (beats.end || '')}
                                    onChange={(e) => mutate((d) => {
                                      const key = isZh ? 'action_beats_zh' : 'action_beats';
                                      d.shots[idx][key] = { ...(d.shots[idx][key] || {}), end: e.target.value };
                                    })}
                                    placeholder={isZh ? (beats.end || '闭嘴定格 / 动作落地，或过渡到下一镜开场姿态') : 'Settling end pose'}
                                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                                  />
                                  {shots[idx + 1] && (s.keyframe_end_mode === 'next_start' || (s.keyframe_end && s.keyframe_end.includes(`/${shots[idx + 1].id}/`))) && (
                                    <div className="text-[10px] text-indigo-300/90 mt-1">
                                      ↳ 连续衔接提示：结尾需自然演进至下一镜（{shots[idx + 1].id}：{shots[idx + 1].action_beats_zh?.start || shots[idx + 1].action_beats?.start || shots[idx + 1].title}）
                                    </div>
                                  )}
                                </div>
                              </div>

                              <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                                <div>
                                  <label className="block text-slate-400 mb-1">音效与拟音设计（Sound Cues）</label>
                                  <input
                                    value={isZh ? (s.sound_cues_zh || '') : (s.sound_cues || '')}
                                    onChange={(e) => mutate((d) => { d.shots[idx][isZh ? 'sound_cues_zh' : 'sound_cues'] = e.target.value; })}
                                    placeholder={isZh ? (s.sound_cues || '环境底噪、脚步/碰撞音效、静默停顿（中文）') : 'Ambient foley & sound design'}
                                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                                  />
                                </div>
                                <div>
                                  <label className="block text-slate-400 mb-1">跨镜连贯性锚点（Continuity）</label>
                                  <input
                                    value={isZh ? (s.continuity_zh || '') : (s.continuity || '')}
                                    onChange={(e) => mutate((d) => { d.shots[idx][isZh ? 'continuity_zh' : 'continuity'] = e.target.value; })}
                                    placeholder={isZh ? (s.continuity || '人数、站位、服装道具与上一镜的衔接要求（中文）') : 'Cross-shot continuity anchors'}
                                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                                  />
                                </div>
                              </div>
                            </div>
                          );
                        })()}

                        <div>
                          <label className="block text-slate-400 mb-1">台词 / 字幕文本</label>
                          <input
                            value={s.dialogue || ''}
                            onChange={(e) => mutate((d) => { d.shots[idx].dialogue = e.target.value; })}
                            placeholder="本镜角色对白（建议不超过本镜时长 80%，留出收势时间）"
                            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                          />
                        </div>

                        {(scenes.length > 0 || propsList.length > 0) && (
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 bg-slate-900/50 border border-slate-800/80 rounded-xl p-2.5">
                            {scenes.length > 0 && (
                              <div>
                                <label className="block text-slate-400 mb-1">绑定场景空景（单镜限 1 场景）</label>
                                <select
                                  value={s.scene_ref || ''}
                                  onChange={(e) => mutate((d) => { d.shots[idx].scene_ref = e.target.value || undefined; })}
                                  className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                                >
                                  <option value="">不绑定固定场景</option>
                                  {scenes.map((sc) => <option key={sc.id} value={sc.id}>{sc.name} ({sc.time_of_day || '上午'})</option>)}
                                </select>
                              </div>
                            )}
                            {propsList.length > 0 && (
                              <div>
                                <label className="block text-slate-400 mb-1">本镜出场关键道具</label>
                                <div className="flex flex-wrap gap-1.5">
                                  {propsList.map((pr) => {
                                    const active = (s.prop_refs || []).includes(pr.id);
                                    return (
                                      <button
                                        key={pr.id}
                                        type="button"
                                        onClick={() => togglePropRef(idx, pr.id)}
                                        className={`px-2 py-0.5 rounded-full border text-[11px] cursor-pointer ${
                                          active ? 'bg-indigo-600/30 border-indigo-400 text-white' : 'bg-slate-950 border-slate-700 text-slate-400'
                                        }`}
                                      >
                                        🔑 {pr.name}
                                      </button>
                                    );
                                  })}
                                </div>
                              </div>
                            )}
                          </div>
                        )}

                        <BilingualPromptField
                          label="完整生视频导演提示词（默认看中文，改中文可直接提交给 Agent 同步改写英文 H3 提示词）"
                          rows={4}
                          enValue={s.prompt || ''}
                          zhValue={s.prompt_zh || ''}
                          onChangeEn={(val) => mutate((d) => { d.shots[idx].prompt = val; })}
                          onChangeZh={(val) => mutate((d) => { d.shots[idx].prompt_zh = val; })}
                          onSubmitZhRevision={onSubmitZhPromptRevision ? (payload) => onSubmitZhPromptRevision('shot_video', s.id, `分镜视频提示词 · ${s.id} (${s.title || ''})`, payload) : undefined}
                          onOpenHistory={onOpenHistory}
                        />

                        {/* Phase 2.2 Code Animation Script & Precision Vector Overlays */}
                        {(['hyperframes', 'remotion', 'blender_3d', 'local_clip'].includes(s.video_provider) || (s.overlays || []).length > 0) && (
                          <div className="rounded-xl bg-sky-950/20 border border-sky-500/30 p-3 space-y-2.5 text-xs">
                            <div className="flex items-center justify-between gap-2 flex-wrap">
                              <span className="text-sky-200 font-medium">💻 代码动画脚本与精准矢量标注（0 算力本地引擎）</span>
                              <button
                                type="button"
                                onClick={() => mutate((d) => {
                                  d.shots[idx].overlays = d.shots[idx].overlays || [];
                                  d.shots[idx].overlays.push({
                                    type: 'circle',
                                    start_sec: 0.5,
                                    end_sec: Math.min(3.5, Number(s.duration_sec || 5)),
                                    target: { x: 0.5, y: 0.5, rx: 0.14, ry: 0.14 },
                                    label: '重点标注',
                                  });
                                })}
                                className="px-2 py-0.5 rounded bg-sky-600/30 hover:bg-sky-600/50 text-sky-100 border border-sky-500/40 text-[11px] cursor-pointer"
                              >
                                + 添加圈选/箭头/标注
                              </button>
                            </div>
                            {['hyperframes', 'blender_3d'].includes(s.video_provider) && (
                              <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                                <input
                                  value={s.code_script || ''}
                                  onChange={(e) => mutate((d) => { d.shots[idx].code_script = e.target.value; })}
                                  placeholder={s.video_provider === 'blender_3d' ? `shots/${s.id}/scene.py` : `shots/${s.id}/scene.html`}
                                  className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1 font-mono text-slate-200"
                                />
                                {s.video_provider === 'hyperframes' && (
                                  <select
                                    value={s.hyperframes_mode || '2d_motion'}
                                    onChange={(e) => mutate((d) => { d.shots[idx].hyperframes_mode = e.target.value; })}
                                    className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1 text-slate-100"
                                  >
                                    <option value="2d_motion">HTML / CSS / GSAP 2D 动效与排版</option>
                                    <option value="threejs_previs">Three.js 3D 白模预演（免装 Blender，可转 video_drive）</option>
                                  </select>
                                )}
                                {s.video_provider === 'blender_3d' && (
                                  <select
                                    value={s.blender_mode || '3d'}
                                    onChange={(e) => mutate((d) => { d.shots[idx].blender_mode = e.target.value; })}
                                    className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1 text-slate-100"
                                  >
                                    <option value="3d">Blender 3D 程序化动画</option>
                                    <option value="2d_grease_pencil">Blender 2D Grease Pencil 动画</option>
                                    <option value="previs">Blender 3D 白模预演（可转 video_drive）</option>
                                  </select>
                                )}
                              </div>
                            )}
                            {(s.overlays || []).length > 0 && (
                              <div className="space-y-1.5">
                                {s.overlays.map((ov, ovIdx) => (
                                  <div key={ovIdx} className="grid grid-cols-12 gap-1.5 items-center bg-slate-950/70 border border-slate-800 rounded-lg p-1.5 text-[11px]">
                                    <select
                                      value={ov.type || 'circle'}
                                      onChange={(e) => mutate((d) => { d.shots[idx].overlays[ovIdx].type = e.target.value; })}
                                      className="col-span-2 bg-slate-900 border border-slate-700 rounded px-1.5 py-1"
                                    >
                                      <option value="circle">⭕ 圈选</option>
                                      <option value="arrow">➡ 箭头</option>
                                      <option value="callout">💬 标注框</option>
                                      <option value="spotlight">🔦 聚光灯</option>
                                      <option value="zoom">🔍 缩放卡片</option>
                                    </select>
                                    <input
                                      type="number"
                                      step="0.2"
                                      value={ov.start_sec ?? 0}
                                      onChange={(e) => mutate((d) => { d.shots[idx].overlays[ovIdx].start_sec = Number(e.target.value) || 0; })}
                                      className="col-span-2 bg-slate-900 border border-slate-700 rounded px-1.5 py-1"
                                      title="入点(秒)"
                                    />
                                    <input
                                      type="number"
                                      step="0.2"
                                      value={ov.end_sec ?? 3}
                                      onChange={(e) => mutate((d) => { d.shots[idx].overlays[ovIdx].end_sec = Number(e.target.value) || 1; })}
                                      className="col-span-2 bg-slate-900 border border-slate-700 rounded px-1.5 py-1"
                                      title="出点(秒)"
                                    />
                                    <input
                                      value={ov.label || ''}
                                      onChange={(e) => mutate((d) => { d.shots[idx].overlays[ovIdx].label = e.target.value; })}
                                      placeholder="标注文字"
                                      className="col-span-5 bg-slate-900 border border-slate-700 rounded px-2 py-1 text-slate-100"
                                    />
                                    <button
                                      type="button"
                                      onClick={() => mutate((d) => { d.shots[idx].overlays.splice(ovIdx, 1); })}
                                      className="col-span-1 text-rose-400 text-center cursor-pointer"
                                    >
                                      删
                                    </button>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              };

              const renderGroupContainer = (g, gIdx, memberItems) => {
                const totalDur = memberItems.reduce((acc, it) => acc + Number(it.s.target_duration_sec || it.s.duration_sec || 0), 0);
                const isOner = (g.mode || 'continuous_oner') === 'continuous_oner';
                const masterRel = assets?.group_previs_videos?.[g.id] || '';
                return (
                  <div key={`grp-${g.id}-${gIdx}`} className="rounded-2xl bg-cyan-950/15 border border-cyan-500/40 border-l-4 border-l-cyan-400 p-4 space-y-3 text-xs">
                    <div className="flex items-start justify-between gap-3 flex-wrap">
                      <div className="flex items-center gap-2 flex-wrap flex-1 min-w-[260px]">
                        <span className="px-2 py-0.5 rounded bg-cyan-500/20 border border-cyan-400/40 text-cyan-200 font-semibold">
                          🎬 复合白模分镜组
                        </span>
                        <input
                          value={g.id || ''}
                          onChange={(e) => mutate((d) => { d.shot_groups[gIdx].id = e.target.value; })}
                          className="w-24 bg-slate-950 border border-slate-700 rounded-lg px-2 py-1 font-mono text-cyan-300"
                        />
                        <input
                          value={g.title || ''}
                          onChange={(e) => mutate((d) => { d.shot_groups[gIdx].title = e.target.value; })}
                          className="flex-1 min-w-[160px] bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1 text-slate-100 font-medium"
                        />
                        <select
                          value={g.mode || 'continuous_oner'}
                          onChange={(e) => mutate((d) => {
                            const nextMode = e.target.value;
                            d.shot_groups[gIdx].mode = nextMode;
                            d.shot_groups[gIdx].auto_chain_continuity = nextMode === 'continuous_oner';
                          })}
                          className="bg-slate-950 border border-slate-700 rounded-lg px-2 py-1 text-slate-100"
                        >
                          <option value="continuous_oner">🔗 一镜到底（无硬切 + 自动 prev_tail）</option>
                          <option value="scene_sequence">✂️ 同场景多机位（切机位不锁 prev_tail）</option>
                        </select>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <span className="text-cyan-200/80 font-mono">{memberItems.length} 子镜 · {totalDur.toFixed(1)}s</span>
                        <button
                          type="button"
                          onClick={() => mutate((d) => {
                            const gid = d.shot_groups[gIdx]?.id;
                            d.shot_groups.splice(gIdx, 1);
                            (d.shots || []).forEach((sh) => { if (sh.group_id === gid) delete sh.group_id; });
                          })}
                          className="px-2 py-1 rounded bg-rose-950/50 text-rose-300 border border-rose-500/30 cursor-pointer"
                        >
                          解散组
                        </button>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5 items-center bg-[#0d111a]/80 border border-slate-800 rounded-xl p-2.5">
                      <div className={masterRel ? 'md:col-span-5 space-y-1.5' : 'md:col-span-7 space-y-1.5'}>
                        <label className="block text-slate-400">整组共享 3D 母白模路径（previs_master_video）</label>
                        <input
                          value={g.previs_master_video || ''}
                          onChange={(e) => mutate((d) => { d.shot_groups[gIdx].previs_master_video = e.target.value; })}
                          placeholder="如 groups/grp_01/master_previs.mp4"
                          className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-200"
                        />
                        <div className="flex items-center gap-3 flex-wrap pt-0.5">
                          <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={g.auto_chain_continuity !== false}
                              onChange={(e) => mutate((d) => { d.shot_groups[gIdx].auto_chain_continuity = e.target.checked; })}
                            />
                            切片时自动锁连续（prev_tail + 无硬切）
                          </label>
                          {onSliceGroupPrevis && (
                            <button
                              type="button"
                              disabled={!g.previs_master_video || memberItems.length === 0}
                              onClick={() => onSliceGroupPrevis(g.id, g.previs_master_video)}
                              className="px-2.5 py-1 rounded-lg bg-cyan-600/35 hover:bg-cyan-600/55 text-cyan-100 border border-cyan-500/45 font-medium cursor-pointer disabled:opacity-40"
                            >
                              ✂️ 一键切片母白模 ({memberItems.length} 镜)
                            </button>
                          )}
                        </div>
                      </div>
                      {masterRel ? (
                        <div className="md:col-span-7 flex items-center gap-2">
                          <video
                            src={fileUrl(workId, masterRel)}
                            controls
                            muted
                            className="w-full max-h-36 rounded-lg bg-black border border-slate-700 object-contain"
                          />
                        </div>
                      ) : (
                        <div className="md:col-span-5 text-[11px] text-slate-500 border border-dashed border-slate-800 rounded-lg p-3 text-center">
                          母白模生成后将直接在此内嵌预览（支持本地 Three.js/Blender 渲染或派单给白模子 Agent）
                        </div>
                      )}
                    </div>

                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="text-slate-400">组内子分镜（点选增减）：</span>
                      {shots.map((sh, sIdx) => {
                        const inGrp = sh.group_id === g.id;
                        return (
                          <button
                            key={sh.id}
                            type="button"
                            onClick={() => mutate((d) => {
                              if (d.shots[sIdx].group_id === g.id) delete d.shots[sIdx].group_id;
                              else d.shots[sIdx].group_id = g.id;
                            })}
                            className={`px-2 py-0.5 rounded font-mono cursor-pointer border ${
                              inGrp
                                ? 'bg-cyan-600/35 border-cyan-400 text-cyan-100'
                                : 'bg-slate-900 border-slate-700 text-slate-400 hover:text-slate-200'
                            }`}
                          >
                            {sh.id}
                          </button>
                        );
                      })}
                    </div>

                    {memberItems.length > 0 && (
                      <div className="space-y-2 pt-1">
                        {memberItems.map((it, mIdx) => (
                          <React.Fragment key={it.s.id || it.idx}>
                            {renderShotCard(it.s, it.idx)}
                            {mIdx < memberItems.length - 1 && (
                              <div className="flex items-center justify-center">
                                <span className={`px-2.5 py-0.5 rounded-full text-[10px] border ${
                                  isOner
                                    ? 'bg-cyan-950/70 border-cyan-500/40 text-cyan-200'
                                    : 'bg-slate-900 border-slate-700 text-slate-300'
                                }`}>
                                  {isOner ? '↓ 🔗 一镜到底 · 自动 prev_tail 无硬切衔接 ↓' : '↓ ✂️ 同场景切机位 · 独立首帧/硬切 ↓'}
                                </span>
                              </div>
                            )}
                          </React.Fragment>
                        ))}
                      </div>
                    )}
                  </div>
                );
              };

              // Build ordered blocks: empty groups first, then shots in timeline order grouping consecutive/same-group shots
              const renderedGroupIds = new Set();
              const blocks = [];
              shotGroups.forEach((g, gIdx) => {
                const hasMembers = shots.some((sh) => sh.group_id === g.id);
                if (!hasMembers) {
                  renderedGroupIds.add(g.id);
                  blocks.push(renderGroupContainer(g, gIdx, []));
                }
              });
              shots.forEach((s, idx) => {
                const gid = s.group_id;
                const gIdx = gid ? shotGroups.findIndex((g) => g.id === gid) : -1;
                if (gid && gIdx >= 0) {
                  if (renderedGroupIds.has(gid)) return;
                  renderedGroupIds.add(gid);
                  const memberItems = shots
                    .map((sh, sIdx) => ({ s: sh, idx: sIdx }))
                    .filter((it) => it.s.group_id === gid);
                  blocks.push(renderGroupContainer(shotGroups[gIdx], gIdx, memberItems));
                } else {
                  blocks.push(renderShotCard(s, idx));
                }
              });
              return <div className="space-y-3">{blocks}</div>;
            })()}
          </section>
        </>
      )}
    </div>
  );
}
