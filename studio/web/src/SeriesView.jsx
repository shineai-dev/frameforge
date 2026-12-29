import React, { useEffect, useRef, useState } from 'react';
import BilingualPromptField from './BilingualPromptField';
import SectionHeader from './SectionHeader';

export function SeriesListView({ seriesList, api, onOpenSeries, onReload, showToast }) {
  const [createOpen, setCreateOpen] = useState(false);
  const [title, setTitle] = useState('');
  const [seriesId, setSeriesId] = useState('');
  const [logline, setLogline] = useState('');
  const [worldview, setWorldview] = useState('');
  const [outlineText, setOutlineText] = useState('');
  const [creating, setCreating] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(null);
  const [deleting, setDeleting] = useState(false);

  const handleDeleteSeries = async () => {
    if (!confirmDelete) return;
    setDeleting(true);
    try {
      const res = await api(`/api/series/${encodeURIComponent(confirmDelete.series_id)}`, { method: 'DELETE' });
      const kept = (res.preserved_episodes || []).length;
      showToast(`已删除项目「${confirmDelete.title}」${kept > 0 ? `（${kept} 集分集已安全保留为独立作品）` : ''}`);
      setConfirmDelete(null);
      onReload();
    } catch (err) {
      showToast(`删除失败：${err.message}`);
    } finally {
      setDeleting(false);
    }
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    if (!title.trim()) return;
    setCreating(true);
    try {
      const res = await api('/api/series', {
        method: 'POST',
        body: JSON.stringify({
          series_id: seriesId.trim() || undefined,
          title: title.trim(),
          logline: logline.trim(),
          worldview: worldview.trim(),
          outline_text: outlineText.trim(),
        }),
      });
      setCreateOpen(false);
      setTitle('');
      setSeriesId('');
      setLogline('');
      setWorldview('');
      setOutlineText('');
      showToast(`已创建连续剧项目「${res.series?.title || res.series_id}」`);
      onReload();
      onOpenSeries(res.series_id);
    } catch (err) {
      showToast(`创建失败：${err.message}`);
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold text-white">项目库（多集工程）</h1>
          <p className="text-xs text-slate-400 mt-1">
            管理全剧圣经、分集大纲（随时可改）、项目级共享资产库（角色/声纹/场景/道具）与剧情状态账本；支持从独立作品升格或样片孵化
          </p>
        </div>
        <button
          type="button"
          onClick={() => setCreateOpen(true)}
          className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-medium cursor-pointer"
        >
          + 新建项目 / 导入长文本拆集
        </button>
      </div>

      {seriesList.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-800 p-14 text-center space-y-2 text-slate-400 text-sm">
          <div>暂无多集项目。</div>
          <div className="text-xs text-slate-500">
            你可以点击右上角「+ 新建项目」，或在任意独立作品顶部点击「📺 升级为项目」（可选作为第 1 集或作为样片沿用资产）！
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
          {seriesList.map((s) => (
            <div
              key={s.series_id}
              onClick={() => onOpenSeries(s.series_id)}
              className="group rounded-2xl bg-[#131722] border border-slate-800/90 hover:border-indigo-500/70 overflow-hidden cursor-pointer transition flex flex-col"
            >
              <div className="h-44 bg-[#090b10] relative flex items-center justify-center overflow-hidden">
                {s.cover ? (
                  <img src={s.cover} alt={s.title} className="w-full h-full object-contain" />
                ) : (
                  <span className="text-xs text-slate-600">暂无项目封面</span>
                )}
                <div className="absolute top-2.5 right-2.5 flex gap-1.5 flex-wrap justify-end">
                  {s.has_pilot && (
                    <span className="px-2 py-0.5 text-[11px] rounded-full bg-cyan-600/90 text-white font-medium">
                      🎞️ 含样片
                    </span>
                  )}
                  <span className="px-2 py-0.5 text-[11px] rounded-full bg-indigo-600/90 text-white font-medium">
                    共 {s.episode_count} 集（已成片 {s.done_episodes}）
                  </span>
                  {s.has_merged && (
                    <span className="px-2 py-0.5 text-[11px] rounded-full bg-emerald-600/90 text-white font-medium">
                      已合全剧
                    </span>
                  )}
                </div>
              </div>
              <div className="p-4 flex-1 flex flex-col justify-between gap-3">
                <div>
                  <h3 className="font-semibold text-slate-100 truncate group-hover:text-indigo-300">{s.title}</h3>
                  <p className="text-xs text-slate-400 line-clamp-2 mt-1.5">{s.logline || s.worldview || s.series_id}</p>
                </div>
                <div className="flex items-center justify-between text-[11px] text-slate-400 pt-2 border-t border-slate-800/80">
                  <span>👤 {s.cast_count} 角色 · 🏞️ {s.scene_count} 场景 · 🔑 {s.prop_count} 道具</span>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-indigo-300">资产 v{s.asset_version}</span>
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); setConfirmDelete(s); }}
                      className="px-2 py-0.5 rounded bg-rose-950/60 hover:bg-rose-800/80 border border-rose-500/35 text-rose-300 text-[10px] cursor-pointer"
                    >
                      删除
                    </button>
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {createOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setCreateOpen(false)}
        >
          <form
            onSubmit={handleCreate}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-2xl rounded-2xl bg-[#131722] border border-slate-700 p-5 space-y-4 shadow-2xl text-xs"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-white">新建连续剧项目（支持一句话立项或粘贴大纲自动拆集）</h3>
              <button type="button" onClick={() => setCreateOpen(false)} className="text-slate-400 hover:text-white cursor-pointer">关闭</button>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div>
                <label className="block text-slate-400 mb-1">连续剧名称 *</label>
                <input
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="例如：奶蛙与牛来·职场大冒险"
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">英文项目 ID（可选，自动生成）</label>
                <input
                  value={seriesId}
                  onChange={(e) => setSeriesId(e.target.value)}
                  placeholder="如 naiwa-office-series"
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 font-mono text-slate-200"
                />
              </div>
            </div>
            <div>
              <label className="block text-slate-400 mb-1">全剧一句话梗概</label>
              <input
                value={logline}
                onChange={(e) => setLogline(e.target.value)}
                placeholder="整部连续剧的核心看点与主线冲突"
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
              />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">世界观与规则（可选）</label>
              <textarea
                rows={2}
                value={worldview}
                onChange={(e) => setWorldview(e.target.value)}
                placeholder="时代背景、核心设定、阵营与固定规则，后续每集自动继承"
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
              />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">长文本 / 分集大纲导入（可选，按「第1集 / 第1章」或空行自动拆集）</label>
              <textarea
                rows={5}
                value={outlineText}
                onChange={(e) => setOutlineText(e.target.value)}
                placeholder={"第1集 圣诞夜加班\n主角随口一句想准时下班...\n\n第2集 全员放假风波\n老板发现全公司电脑都变成了度假倒计时..."}
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100 leading-relaxed"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setCreateOpen(false)} className="px-3.5 py-1.5 rounded-xl bg-slate-800 text-slate-200 cursor-pointer">取消</button>
              <button type="submit" disabled={creating} className="px-4 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-medium cursor-pointer disabled:opacity-50">
                {creating ? '创建中…' : '创建连续剧'}
              </button>
            </div>
          </form>
        </div>
      )}

      {confirmDelete && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4" onClick={() => !deleting && setConfirmDelete(null)}>
          <div className="w-full max-w-md rounded-2xl bg-[#131722] border border-rose-500/40 p-5 space-y-4 shadow-2xl text-xs" onClick={(e) => e.stopPropagation()}>
            <h3 className="text-base font-semibold text-white">确认删除多集项目？</h3>
            <p className="text-slate-300 leading-relaxed">
              即将删除项目 <strong className="text-white">「{confirmDelete.title}」</strong>（<code className="text-rose-300">{confirmDelete.series_id}</code>）及其项目级圣经/共享目录。已关联的分集作品将<strong className="text-emerald-300">安全保留为独立作品</strong>，不会连带删除。
            </p>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" disabled={deleting} onClick={() => setConfirmDelete(null)} className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer">取消</button>
              <button type="button" disabled={deleting} onClick={handleDeleteSeries} className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-medium cursor-pointer disabled:opacity-50">
                {deleting ? '删除中...' : '确认删除项目'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export function SeriesDetailView({ seriesId, api, onBack, onOpenWork, showToast }) {
  const [detail, setDetail] = useState(null);
  const [tab, setTab] = useState('bible'); // bible | assets | ledger | feature
  const [draft, setDraft] = useState(null);
  const [ledgerDraft, setLedgerDraft] = useState(null);
  const [saving, setSaving] = useState(false);
  const [merging, setMerging] = useState(false);
  const [playIdx, setPlayIdx] = useState(0);
  const playerRef = useRef(null);

  const load = async () => {
    try {
      const d = await api(`/api/series/${encodeURIComponent(seriesId)}`);
      setDetail(d);
      setDraft(structuredClone(d.series));
      setLedgerDraft(structuredClone(d.ledger));
    } catch (err) {
      showToast(`加载剧集失败：${err.message}`);
    }
  };

  useEffect(() => {
    load();
  }, [seriesId]);

  if (!detail || !draft) {
    return <div className="text-center py-20 text-slate-400 text-sm">正在加载连续剧项目…</div>;
  }

  const { episodes = [], assets = {}, pilot = null } = detail;
  const playableEps = episodes.filter((e) => e.has_final && e.final_url);

  const saveSeries = async () => {
    setSaving(true);
    try {
      await api(`/api/series/${encodeURIComponent(seriesId)}`, {
        method: 'PUT',
        body: JSON.stringify(draft),
      });
      showToast('已保存全剧圣经与共享资产库（若有资产改动已自动递增版本号）');
      await load();
    } catch (err) {
      showToast(`保存失败：${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  const saveLedger = async () => {
    setSaving(true);
    try {
      await api(`/api/series/${encodeURIComponent(seriesId)}/ledger`, {
        method: 'PUT',
        body: JSON.stringify(ledgerDraft),
      });
      showToast('已保存剧情状态账本');
      await load();
    } catch (err) {
      showToast(`保存账本失败：${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  const startOrNextEpisode = async (ep = null) => {
    try {
      const res = await api(`/api/series/${encodeURIComponent(seriesId)}/episodes`, {
        method: 'POST',
        body: JSON.stringify(
          ep ? { episode_number: ep.episode_number, title: ep.title, outline: ep.outline } : {}
        ),
      });
      showToast(`已创建第 ${res.episode_number} 集（自动继承 ${res.inherited_cast} 角色、${res.inherited_scenes} 场景、${res.inherited_props} 道具）`);
      await load();
      onOpenWork(res.work_id);
    } catch (err) {
      showToast(`创建分集失败：${err.message}`);
    }
  };

  const syncEpisode = async (wid) => {
    try {
      await api(`/api/works/${encodeURIComponent(wid)}/sync-series-assets`, {
        method: 'POST',
        body: JSON.stringify({ overwrite_local: false }),
      });
      showToast(`已将最新项目资产同步至 ${wid}`);
      await load();
    } catch (err) {
      showToast(`同步失败：${err.message}`);
    }
  };

  const handleMerge = async () => {
    setMerging(true);
    try {
      const res = await api(`/api/series/${encodeURIComponent(seriesId)}/merge`, {
        method: 'POST',
        body: JSON.stringify({}),
      });
      showToast(`已合并 ${res.merged_episodes.length} 集为完整长片！`);
      await load();
    } catch (err) {
      showToast(`合并失败：${err.message}`);
    } finally {
      setMerging(false);
    }
  };

  const addOutlineSlot = () => {
    const nextNum = Math.max(0, ...(draft.episodes || []).map((e) => Number(e.episode_number) || 0)) + 1;
    setDraft((prev) => ({
      ...prev,
      episodes: [...(prev.episodes || []), { episode_number: nextNum, title: `第 ${nextNum} 集`, outline: '', work_id: '' }],
    }));
  };

  const addLedgerRow = () => {
    const nextNum = (ledgerDraft?.entries?.length || 0) + 1;
    setLedgerDraft((prev) => ({
      ...(prev || { entries: [] }),
      entries: [
        ...(prev?.entries || []),
        { episode_number: nextNum, work_id: '', title: `第 ${nextNum} 集`, summary: '', character_states: '', unresolved_hooks: '', used_gags: '' },
      ],
    }));
  };

  return (
    <div className="space-y-5">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <button type="button" onClick={onBack} className="text-xs text-indigo-400 hover:underline mb-1 cursor-pointer">
            ← 返回项目列表
          </button>
          <h1 className="text-2xl font-bold text-white">{draft.title}</h1>
          <div className="text-xs text-slate-400 mt-1 flex items-center gap-3 flex-wrap">
            <span>共 {episodes.length} 集</span>
            <span>·</span>
            <span>共享资产库 v{draft.asset_version || 1}（👤 {(draft.cast || []).length} / 🏞️ {(draft.scenes || []).length} / 🔑 {(draft.props || []).length}）</span>
          </div>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            onClick={() => startOrNextEpisode(null)}
            className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium cursor-pointer"
          >
            + 续拍下一集（自动继承资产）
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={tab === 'ledger' ? saveLedger : saveSeries}
            className="px-4 py-2 rounded-xl bg-emerald-600/80 hover:bg-emerald-500 text-white text-xs font-medium cursor-pointer disabled:opacity-50"
          >
            {saving ? '保存中…' : '保存当前修改'}
          </button>
        </div>
      </div>

      {/* Sub-tabs */}
      <div className="flex items-center gap-1 border-b border-slate-800">
        {[
          { id: 'bible', label: '① 全剧圣经与分集目录' },
          { id: 'assets', label: `② 项目共享资产库 (${(draft.cast || []).length + (draft.scenes || []).length + (draft.props || []).length})` },
          { id: 'ledger', label: '③ 剧情状态账本' },
          { id: 'feature', label: `④ 跨集连播与全剧合并 (${playableEps.length})` },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={`px-4 py-2 text-sm font-medium border-b-2 transition cursor-pointer ${
              tab === t.id ? 'border-indigo-500 text-white' : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* TAB 1: SERIES BIBLE & EPISODE DIRECTORY */}
      {tab === 'bible' && (
        <div className="space-y-6">
          <section className="space-y-3">
            <SectionHeader badge="01" title="全剧圣经与冻结画风" subtitle="后续分集自动继承此世界观与视觉基调" className="" />
            <div className="rounded-2xl bg-[#131722] border border-slate-800 p-5 grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div>
                <label className="block text-slate-400 mb-1">全剧梗概</label>
                <textarea
                  rows={3}
                  value={draft.logline || ''}
                  onChange={(e) => setDraft({ ...draft, logline: e.target.value })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">世界观与核心规则</label>
                <textarea
                  rows={3}
                  value={draft.worldview || ''}
                  onChange={(e) => setDraft({ ...draft, worldview: e.target.value })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
                />
              </div>
              <div className="md:col-span-2">
                <BilingualPromptField
                  label="全剧冻结画风（去画师名、可观察描述）"
                  rows={2}
                  enValue={draft.style_anchor?.description || ''}
                  zhValue={draft.style_anchor?.description_zh || ''}
                  onChangeEn={(val) => setDraft({ ...draft, style_anchor: { ...(draft.style_anchor || {}), description: val } })}
                  onChangeZh={(val) => setDraft({ ...draft, style_anchor: { ...(draft.style_anchor || {}), description_zh: val } })}
                  placeholderZh="全剧视觉画风中文描述（所有分集自动继承）"
                  placeholderEn="Frozen series visual style anchor in English"
                />
              </div>
            </div>
          </section>

          {pilot && pilot.work_id && (
            <section className="rounded-2xl bg-cyan-950/25 border border-cyan-500/35 p-4 flex items-center justify-between gap-4 flex-wrap text-xs">
              <div className="flex items-center gap-3">
                {pilot.cover && (
                  <img src={pilot.cover} alt="pilot" className="w-20 h-12 rounded-lg object-cover border border-slate-700 bg-black" />
                )}
                <div>
                  <div className="flex items-center gap-2">
                    <span className="px-2 py-0.5 rounded bg-cyan-500/20 border border-cyan-500/40 text-cyan-200 font-semibold">🎞️ 项目样片（Pilot）</span>
                    <strong className="text-slate-100 text-sm">{pilot.title || pilot.work_id}</strong>
                  </div>
                  <div className="text-slate-400 mt-1">
                    本项目已沿用此样片的角色定妆、声纹、场景、道具与画风锚点（{pilot.done_shots || 0}/{pilot.shot_count || 0} 镜）· 正片集数独立从第 1 集起算
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => onOpenWork(pilot.work_id)}
                className="px-3 py-1.5 rounded-lg bg-cyan-600/30 hover:bg-cyan-600/50 text-cyan-100 border border-cyan-500/40 font-medium cursor-pointer"
              >
                打开样片参考 →
              </button>
            </section>
          )}

          <section className="space-y-3">
            <SectionHeader
              badge="02"
              title="分集目录树"
              subtitle="大纲随时可动态调整，每集独立进入完整导演台生产"
              className=""
              actions={
                <button type="button" onClick={addOutlineSlot} className="px-3 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700 cursor-pointer">
                  + 新增分集大纲
                </button>
              }
            />
            {(draft.episodes || []).length === 0 && (
              <div className="rounded-2xl border border-dashed border-slate-800 p-6 text-center text-xs text-slate-400">
                正片分集尚未开拍。点击右上角「+ 续拍下一集（自动继承资产）」即可直接沿用样片资产从 <strong>EP 01</strong> 正式开始！
              </div>
            )}
            <div className="space-y-3">
              {(draft.episodes || []).map((ep, idx) => {
                const live = episodes.find((x) => Number(x.episode_number) === Number(ep.episode_number)) || {};
                return (
                  <div key={idx} className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-2.5 text-xs">
                    <div className="flex items-center justify-between gap-3 flex-wrap">
                      <div className="flex items-center gap-2.5 flex-1 min-w-[220px]">
                        <span className="px-2 py-0.5 rounded bg-indigo-500/20 border border-indigo-500/40 font-mono text-indigo-300 font-semibold">
                          EP {String(ep.episode_number).padStart(2, '0')}
                        </span>
                        <input
                          value={ep.title || ''}
                          onChange={(e) => {
                            const next = structuredClone(draft);
                            next.episodes[idx].title = e.target.value;
                            setDraft(next);
                          }}
                          className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1 text-slate-100 font-medium"
                        />
                      </div>
                      <div className="flex items-center gap-2 shrink-0 flex-wrap">
                        {live.exists ? (
                          <>
                            <span className="text-slate-400">{live.done_shots}/{live.shot_count} 镜</span>
                            {live.sync_status === 'outdated' && (
                              <button
                                type="button"
                                onClick={() => syncEpisode(ep.work_id)}
                                className="px-2.5 py-1 rounded-lg bg-amber-500/20 hover:bg-amber-500/35 text-amber-200 border border-amber-500/40 cursor-pointer"
                              >
                                🔄 同步最新资产
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => onOpenWork(ep.work_id)}
                              className="px-3 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-medium cursor-pointer"
                            >
                              进入本集导演台 →
                            </button>
                          </>
                        ) : (
                          <button
                            type="button"
                            onClick={() => startOrNextEpisode(ep)}
                            className="px-3 py-1 rounded-lg bg-emerald-600/30 hover:bg-emerald-600/50 text-emerald-200 border border-emerald-500/40 cursor-pointer"
                          >
                            🚀 开拍此集（继承共享资产）
                          </button>
                        )}
                      </div>
                    </div>
                    <textarea
                      rows={2}
                      value={ep.outline || ''}
                      onChange={(e) => {
                        const next = structuredClone(draft);
                        next.episodes[idx].outline = e.target.value;
                        setDraft(next);
                      }}
                      placeholder="本集剧情大纲（随时可修改，开拍或修订时自动同步给 Agent）"
                      className="w-full bg-slate-900/70 border border-slate-800 rounded-lg px-3 py-1.5 text-slate-300"
                    />
                  </div>
                );
              })}
            </div>
          </section>
        </div>
      )}

      {/* TAB 2: SERIES SHARED ASSET LIBRARY */}
      {tab === 'assets' && (
        <div className="space-y-6">
          <section className="space-y-3">
            <SectionHeader badge="01" title="项目共享角色与锁定声纹" subtitle="修改保存后版本号自动 +1，各分集顶部可一键同步" className="" />
            {(draft.cast || []).length === 0 ? (
              <div className="rounded-2xl bg-[#131722] border border-slate-800 p-6 text-xs text-slate-500">
                暂无共享角色（从已有作品升级为连续剧，或由 Agent 录入后自动沉淀至此）。
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {(draft.cast || []).map((c, idx) => (
                  <div key={c.id || idx} className="rounded-2xl bg-[#131722] border border-slate-800 p-3.5 space-y-2.5 text-xs">
                    <div className="h-48 rounded-xl bg-[#090b10] flex items-center justify-center overflow-hidden">
                      {assets.cast_images?.[c.id] ? (
                        <img src={`/api/series/${encodeURIComponent(seriesId)}/files/${assets.cast_images[c.id]}`} alt={c.name} className="w-full h-full object-contain" />
                      ) : (
                        <span className="text-slate-600">暂无定妆图</span>
                      )}
                    </div>
                    <div className="font-semibold text-white text-sm">{c.name} <span className="text-xs font-mono text-slate-400">({c.id})</span></div>
                    <div className="text-slate-400 line-clamp-2">{c.description_zh || c.description || '—'}</div>
                    {assets.cast_voices?.[c.id] && (
                      <audio controls className="w-full h-8" src={`/api/series/${encodeURIComponent(seriesId)}/files/${assets.cast_voices[c.id]}`} />
                    )}
                    {(c.variations || []).length > 0 && (
                      <div className="flex flex-wrap gap-1 pt-1">
                        {c.variations.map((v) => (
                          <span key={v.id} className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] text-indigo-300">
                            变体：{v.label}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="space-y-3">
            <SectionHeader badge="02" title="项目共享场景与关键道具" subtitle="跨集复用固定空间轴线与核心物件" className="" />
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 text-xs">
              {(draft.scenes || []).map((sc) => (
                <div key={sc.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-3 space-y-2">
                  <div className="h-36 rounded-xl bg-[#090b10] flex items-center justify-center overflow-hidden">
                    {assets.scene_images?.[sc.id] ? (
                      <img src={`/api/series/${encodeURIComponent(seriesId)}/files/${assets.scene_images[sc.id]}`} alt={sc.name} className="w-full h-full object-contain" />
                    ) : (
                      <span className="text-slate-600">待生成空景</span>
                    )}
                  </div>
                  <div className="font-semibold text-white">🏞️ {sc.name} ({sc.time_of_day || '上午'})</div>
                </div>
              ))}
              {(draft.props || []).map((pr) => (
                <div key={pr.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-3 space-y-2">
                  <div className="h-36 rounded-xl bg-[#090b10] flex items-center justify-center overflow-hidden">
                    {assets.prop_images?.[pr.id] ? (
                      <img src={`/api/series/${encodeURIComponent(seriesId)}/files/${assets.prop_images[pr.id]}`} alt={pr.name} className="w-full h-full object-contain" />
                    ) : (
                      <span className="text-slate-600">待生成道具图</span>
                    )}
                  </div>
                  <div className="font-semibold text-white">🔑 {pr.name}</div>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}

      {/* TAB 3: CONTINUITY LEDGER & ANTI-REPETITION LOG */}
      {tab === 'ledger' && (
        <section className="space-y-3">
          <SectionHeader
            badge="03"
            title="剧情状态账本与防重复日志"
            subtitle="记录每集人物最新状态、未解伏笔与已用笑点，续拍下集自动喂给 Agent"
            className=""
            actions={
              <button type="button" onClick={addLedgerRow} className="px-3 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700 cursor-pointer">
                + 添加一集记录
              </button>
            }
          />
          <div className="space-y-3">
            {(ledgerDraft?.entries || []).map((row, idx) => (
              <div key={idx} className="rounded-2xl bg-[#131722] border border-slate-800 p-4 grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                <div className="md:col-span-2 flex items-center justify-between">
                  <strong className="text-indigo-300">第 {row.episode_number} 集 · {row.title}</strong>
                  <span className="font-mono text-slate-500">{row.work_id || '未关联 work'}</span>
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">本集剧情摘要</label>
                  <textarea
                    rows={2}
                    value={row.summary || ''}
                    onChange={(e) => {
                      const next = structuredClone(ledgerDraft);
                      next.entries[idx].summary = e.target.value;
                      setLedgerDraft(next);
                    }}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">人物最新状态 / 服装 / 伤势</label>
                  <textarea
                    rows={2}
                    value={row.character_states || ''}
                    onChange={(e) => {
                      const next = structuredClone(ledgerDraft);
                      next.entries[idx].character_states = e.target.value;
                      setLedgerDraft(next);
                    }}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">未解伏笔 / 结尾钩子</label>
                  <input
                    value={row.unresolved_hooks || ''}
                    onChange={(e) => {
                      const next = structuredClone(ledgerDraft);
                      next.entries[idx].unresolved_hooks = e.target.value;
                      setLedgerDraft(next);
                    }}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">已用桥段 / 笑点（防后续重复）</label>
                  <input
                    value={row.used_gags || ''}
                    onChange={(e) => {
                      const next = structuredClone(ledgerDraft);
                      next.entries[idx].used_gags = e.target.value;
                      setLedgerDraft(next);
                    }}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                  />
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* TAB 4: MULTI-EPISODE CONTINUOUS PLAYER & FEATURE MERGE */}
      {tab === 'feature' && (
        <section className="space-y-4">
          <SectionHeader
            badge="04"
            title="跨集连播与全剧长片合并"
            subtitle="零等待连续串播全部已成片分集，或一键无损合并为整部长视频"
            className=""
            actions={
              <button
                type="button"
                disabled={merging || playableEps.length === 0}
                onClick={handleMerge}
                className="px-4 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium cursor-pointer disabled:opacity-50"
              >
                {merging ? '合并中…' : `🎬 一键合并已完成的 ${playableEps.length} 集（0 算力）`}
              </button>
            }
          />
          {playableEps.length === 0 ? (
            <div className="rounded-2xl bg-[#131722] border border-slate-800 p-10 text-center text-xs text-slate-500">
              当前还没有已完成合成的分集（需至少 1 集产出 output/final.mp4）。
            </div>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
              <div className="lg:col-span-8 rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-white font-semibold">
                    正在连播：EP {String(playableEps[playIdx]?.episode_number || 1).padStart(2, '0')} · {playableEps[playIdx]?.title}
                  </span>
                  <span className="text-slate-400">{playIdx + 1} / {playableEps.length}</span>
                </div>
                <video
                  ref={playerRef}
                  key={playableEps[playIdx]?.final_url}
                  src={playableEps[playIdx]?.final_url}
                  controls
                  autoPlay={playIdx > 0}
                  onEnded={() => {
                    if (playIdx + 1 < playableEps.length) setPlayIdx(playIdx + 1);
                  }}
                  className="w-full h-[380px] rounded-xl bg-black object-contain"
                />
              </div>
              <div className="lg:col-span-4 rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-3 text-xs">
                <div className="font-semibold text-white">分集连播列表</div>
                <div className="space-y-1.5">
                  {playableEps.map((ep, i) => (
                    <button
                      key={ep.work_id}
                      type="button"
                      onClick={() => setPlayIdx(i)}
                      className={`w-full text-left px-3 py-2 rounded-xl border cursor-pointer transition ${
                        playIdx === i ? 'bg-indigo-600/25 border-indigo-500 text-white' : 'bg-slate-900/70 border-slate-800 text-slate-300 hover:border-slate-700'
                      }`}
                    >
                      EP {String(ep.episode_number).padStart(2, '0')} · {ep.title}
                    </button>
                  ))}
                </div>
                {assets.has_merged && (
                  <div className="pt-3 border-t border-slate-800 space-y-2">
                    <div className="text-emerald-300 font-semibold">✅ 已生成全剧合集长片</div>
                    <a
                      href={`/api/series/${encodeURIComponent(seriesId)}/files/output/full_series.mp4`}
                      download={`${seriesId}_full.mp4`}
                      className="block text-center px-3 py-2 rounded-xl bg-emerald-600/30 hover:bg-emerald-600/50 text-emerald-100 border border-emerald-500/40"
                    >
                      ⬇ 下载 full_series.mp4
                    </a>
                  </div>
                )}
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
