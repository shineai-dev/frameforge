import React, { useEffect, useState } from 'react';

const KIND_TABS = [
  { id: 'cast', label: '👤 角色', accept: 'image/*' },
  { id: 'voice', label: '🎙️ 音色', accept: 'audio/*' },
  { id: 'bgm', label: '🎵 BGM', accept: 'audio/*' },
  { id: 'scene', label: '🏞️ 场景', accept: 'image/*' },
  { id: 'prop', label: '🔑 道具', accept: 'image/*' },
];

export default function GlobalAssetsView({ api, works = [], onOpenSeries, onOpenWork, showToast }) {
  const [data, setData] = useState({ assets: [], by_kind: { cast: [], voice: [], bgm: [], scene: [], prop: [] }, counts: {} });
  const [tab, setTab] = useState('cast');
  const [query, setQuery] = useState('');

  // Create / Edit modal
  const [editModal, setEditModal] = useState(null); // null | { mode: 'create'|'edit', form }
  const [saving, setSaving] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(null); // null | asset object
  const [deleting, setDeleting] = useState(false);
  const [activeImgById, setActiveImgById] = useState({});

  // Import-from-Work modal
  const [importOpen, setImportOpen] = useState(false);
  const [importWorkId, setImportWorkId] = useState('');
  const [importable, setImportable] = useState(null);
  const [importLoading, setImportLoading] = useState(false);
  const [selectedKeys, setSelectedKeys] = useState({}); // { "kind::item_id": true }
  const [castWithVoice, setCastWithVoice] = useState({}); // { item_id: true/false }
  const [linkOnImport, setLinkOnImport] = useState(false);
  const [importing, setImporting] = useState(false);

  const loadAssets = () => {
    api('/api/assets')
      .then((res) => setData(res))
      .catch((err) => showToast(`加载资产库失败：${err.message}`));
  };

  useEffect(() => {
    loadAssets();
  }, []);

  const loadImportable = async (wid) => {
    setImportWorkId(wid);
    setSelectedKeys({});
    if (!wid) {
      setImportable(null);
      return;
    }
    setImportLoading(true);
    try {
      const res = await api(`/api/assets/importable/${encodeURIComponent(wid)}`);
      setImportable(res);
      const defVoices = {};
      ((res?.items?.cast) || []).forEach((c) => {
        if (c.has_voice) defVoices[c.item_id] = true;
      });
      setCastWithVoice(defVoices);
    } catch (err) {
      showToast(`读取作品可导入资产失败：${err.message}`);
      setImportable(null);
    } finally {
      setImportLoading(false);
    }
  };

  const openImportModal = () => {
    setImportOpen(true);
    setLinkOnImport(false);
    setSelectedKeys({});
    const firstWid = importWorkId || works[0]?.work_id || '';
    if (firstWid) loadImportable(firstWid);
  };

  const toggleSelectImport = (kind, itemId) => {
    const k = `${kind}::${itemId}`;
    setSelectedKeys((prev) => ({ ...prev, [k]: !prev[k] }));
  };

  const runImport = async () => {
    const chosen = Object.entries(selectedKeys)
      .filter(([, v]) => v)
      .map(([k]) => {
        const [kind, ...rest] = k.split('::');
        const item_id = rest.join('::');
        return kind === 'cast'
          ? { kind, item_id, with_voice: Boolean(castWithVoice[item_id]) }
          : { kind, item_id };
      });
    if (!importWorkId || chosen.length === 0) {
      showToast('请先勾选至少一项要导入的资产');
      return;
    }
    setImporting(true);
    try {
      const res = await api('/api/assets/import-from-work', {
        method: 'POST',
        body: JSON.stringify({ work_id: importWorkId, items: chosen, link: linkOnImport }),
      });
      showToast(`已导入 ${res.imported?.length || 0} 项资产${linkOnImport ? '（并与原作品建立引用关联）' : '（独立副本）'}`);
      setImportOpen(false);
      loadAssets();
    } catch (err) {
      showToast(`导入失败：${err.message}`);
    } finally {
      setImporting(false);
    }
  };

  const readFileAsDataUrl = (file) =>
    new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ''));
      reader.onerror = () => reject(new Error('读取文件失败'));
      reader.readAsDataURL(file);
    });

  const openCreateModal = () => {
    setEditModal({
      mode: 'create',
      form: {
        kind: tab,
        name: '',
        description_zh: '',
        description: '',
        prompt_zh: '',
        prompt: '',
        extra: tab === 'cast' ? { voice_asset_id: '' } : {},
        media_base64: '',
        media_filename: '',
        voice_base64: '',
        voice_filename: '',
      },
    });
  };

  const openEditModal = (asset) => {
    setEditModal({
      mode: 'edit',
      id: asset.id,
      form: {
        kind: asset.kind,
        name: asset.name || '',
        description_zh: asset.description_zh || '',
        description: asset.description || '',
        prompt_zh: asset.prompt_zh || '',
        prompt: asset.prompt || '',
        extra: { ...(asset.extra || {}) },
        media_base64: '',
        media_filename: '',
        voice_base64: '',
        voice_filename: '',
      },
    });
  };

  const handleBindCastVoice = async (castAsset, voiceAssetId) => {
    try {
      await api(`/api/assets/${encodeURIComponent(castAsset.id)}`, {
        method: 'PUT',
        body: JSON.stringify({ extra: { ...(castAsset.extra || {}), voice_asset_id: voiceAssetId || '' } }),
      });
      showToast(voiceAssetId ? '已为角色绑定音色资产' : '已解除角色音色绑定');
      loadAssets();
    } catch (err) {
      showToast(`更新音色绑定失败：${err.message}`);
    }
  };

  const handleSaveAsset = async (e) => {
    e.preventDefault();
    if (!editModal?.form?.name?.trim()) {
      showToast('请填写资产名称');
      return;
    }
    setSaving(true);
    try {
      if (editModal.mode === 'create') {
        await api('/api/assets', { method: 'POST', body: JSON.stringify(editModal.form) });
        showToast('已新建全局资产');
      } else {
        await api(`/api/assets/${encodeURIComponent(editModal.id)}`, { method: 'PUT', body: JSON.stringify(editModal.form) });
        showToast('已更新资产信息');
      }
      setEditModal(null);
      loadAssets();
    } catch (err) {
      showToast(`保存失败：${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteAsset = (asset) => {
    if (asset.ref_count > 0) {
      const names = (asset.referenced_by || []).map((r) => `《${r.title || r.work_id}》`).join('、');
      showToast(`无法删除：该资产正被 ${names} 引用，请先解除关联！`);
      return;
    }
    setConfirmDelete(asset);
  };

  const executeDeleteAsset = async () => {
    if (!confirmDelete) return;
    setDeleting(true);
    try {
      await api(`/api/assets/${encodeURIComponent(confirmDelete.id)}`, { method: 'DELETE' });
      showToast(`已删除资产「${confirmDelete.name}」`);
      setConfirmDelete(null);
      loadAssets();
    } catch (err) {
      showToast(err.message);
    } finally {
      setDeleting(false);
    }
  };

  const handleUnlinkFromWork = async (workId, assetId) => {
    try {
      await api(`/api/works/${encodeURIComponent(workId)}/unlink-asset`, {
        method: 'POST',
        body: JSON.stringify({ asset_id: assetId }),
      });
      showToast(`已解除作品 ${workId} 对该资产的引用关联`);
      loadAssets();
    } catch (err) {
      showToast(`解除关联失败：${err.message}`);
    }
  };

  const q = query.trim().toLowerCase();
  const list = ((data.by_kind || {})[tab] || []).filter(
    (it) =>
      !q ||
      (it.name || '').toLowerCase().includes(q) ||
      (it.id || '').toLowerCase().includes(q) ||
      (it.description_zh || '').toLowerCase().includes(q) ||
      (it.description || '').toLowerCase().includes(q) ||
      (it.prompt_zh || '').toLowerCase().includes(q)
  );
  const counts = data.counts || {};
  const voiceAssets = (data.by_kind || {}).voice || [];
  const isAudioKind = tab === 'voice' || tab === 'bgm';

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold text-white">独立全局资产库</h1>
          <p className="text-xs text-slate-400 mt-1">
            独立存储于 <code className="text-emerald-300">data/frameforge.db</code> 与 <code className="text-cyan-300">data/assets/</code>：支持从作品提取（复制或建立关联）、新建/编辑/删除（被作品引用时自动禁止删除防误删）
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="🔍 搜索资产名 / ID / 描述…"
            className="w-52 bg-slate-900 border border-slate-700 rounded-xl px-3 py-1.5 text-xs text-slate-100"
          />
          <button
            type="button"
            onClick={openImportModal}
            className="px-3.5 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium cursor-pointer"
          >
            📥 从作品导入资产
          </button>
          <button
            type="button"
            onClick={openCreateModal}
            className="px-3.5 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium cursor-pointer"
          >
            + 新建资产
          </button>
        </div>
      </div>

      <div className="flex items-center gap-1 border-b border-slate-800 flex-wrap">
        {KIND_TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={`px-4 py-2 text-sm font-medium border-b-2 transition cursor-pointer ${
              tab === t.id ? 'border-indigo-500 text-white' : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            {t.label} ({counts[t.id] || 0})
          </button>
        ))}
      </div>

      {list.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-800 p-12 text-center space-y-3 text-xs text-slate-400">
          <div>当前分类暂无独立资产。</div>
          <div className="flex items-center justify-center gap-2">
            <button
              type="button"
              onClick={openImportModal}
              className="px-3.5 py-1.5 rounded-xl bg-emerald-600/80 hover:bg-emerald-500 text-white cursor-pointer"
            >
              📥 从已有作品提取导入
            </button>
            <button
              type="button"
              onClick={openCreateModal}
              className="px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
            >
              + 手动新建资产
            </button>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {list.map((a) => (
            <div key={a.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-3 text-xs flex flex-col justify-between">
              <div className="space-y-2.5">
                {isAudioKind ? (
                  <div className="rounded-xl bg-slate-950 border border-slate-800 p-3 space-y-2">
                    <div className="text-[11px] text-cyan-300 font-medium">
                      {a.kind === 'voice' ? '🎙️ 角色音色样本' : '🎵 配乐 BGM 音频'}
                    </div>
                    {a.media_url ? (
                      <audio controls className="w-full h-8" src={a.media_url} />
                    ) : (
                      <div className="text-[11px] text-slate-500">暂无音频文件（可点编辑上传）</div>
                    )}
                  </div>
                ) : (() => {
                  const galleryUrls = [
                    ...(a.media_url ? [{ label: '主图', url: a.media_url }] : []),
                    ...((a.extra_media_urls || []).map((u, idx) => ({ label: `角度 #${idx + 2}`, url: u }))),
                    ...(a.sheet_url ? [{ label: '三视图', url: a.sheet_url }] : []),
                  ];
                  const activeUrl = activeImgById[a.id] || a.media_url || galleryUrls[0]?.url || '';
                  return (
                    <div className="space-y-2">
                      <div className="h-44 rounded-xl bg-[#090b10] flex items-center justify-center overflow-hidden border border-slate-800/80 relative">
                        {activeUrl ? (
                          <a href={activeUrl} target="_blank" rel="noreferrer" className="w-full h-full flex items-center justify-center">
                            <img src={activeUrl} alt={a.name} className="w-full h-full object-contain" />
                          </a>
                        ) : (
                          <span className="text-slate-600">暂无预览图</span>
                        )}
                        {galleryUrls.length > 1 && (
                          <span className="absolute top-1.5 right-1.5 px-2 py-0.5 rounded bg-black/75 border border-indigo-500/40 text-[10px] text-indigo-200">
                            📐 共 {galleryUrls.length} 张组图
                          </span>
                        )}
                      </div>
                      {galleryUrls.length > 1 && (
                        <div className="grid grid-cols-4 gap-1.5">
                          {galleryUrls.map((g) => (
                            <button
                              key={g.url}
                              type="button"
                              onClick={() => setActiveImgById((prev) => ({ ...prev, [a.id]: g.url }))}
                              className={`rounded-lg bg-[#090b10] border p-0.5 cursor-pointer transition ${activeUrl === g.url ? 'border-indigo-400 ring-1 ring-indigo-400/60' : 'border-slate-800 hover:border-slate-600'}`}
                              title={`切换预览 ${g.label}`}
                            >
                              <div className="h-11 flex items-center justify-center overflow-hidden rounded">
                                <img src={g.url} alt={g.label} className="w-full h-full object-contain" />
                              </div>
                              <div className="text-[9px] text-slate-400 text-center truncate mt-0.5">{g.label}</div>
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })()}

                <div className="flex items-start justify-between gap-2">
                  <div>
                    <strong className="text-sm text-white block">{a.name}</strong>
                    <span className="text-[10px] font-mono text-slate-500">{a.id}</span>
                  </div>
                  {a.ref_count > 0 ? (
                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-amber-950/70 border border-amber-500/40 text-amber-300 shrink-0">
                      🔗 被 {a.ref_count} 处引用
                    </span>
                  ) : (
                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 shrink-0">
                      独立未关联
                    </span>
                  )}
                </div>

                <p className="text-slate-300 line-clamp-2 leading-relaxed">{a.description_zh || a.prompt_zh || a.description || a.prompt || '—'}</p>

                {a.kind === 'cast' && (
                  <div className="rounded-xl bg-slate-950/75 border border-slate-800 p-2.5 space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] text-cyan-300 font-medium">
                        🎙️ 绑定音色：{a.bound_voice ? a.bound_voice.name : '未绑定'}
                      </span>
                      {a.bound_voice && (
                        <button
                          type="button"
                          onClick={() => handleBindCastVoice(a, '')}
                          className="text-[10px] px-1.5 py-0.5 rounded bg-rose-950/60 border border-rose-500/30 text-rose-300 hover:bg-rose-900/60 cursor-pointer"
                        >
                          解绑音色
                        </button>
                      )}
                    </div>
                    <select
                      value={a.extra?.voice_asset_id || ''}
                      onChange={(e) => handleBindCastVoice(a, e.target.value)}
                      className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 text-[11px] text-slate-200"
                    >
                      <option value="">-- 选择或解绑音色资产 --</option>
                      {voiceAssets.map((v) => (
                        <option key={v.id} value={v.id}>🎙️ {v.name} ({v.id})</option>
                      ))}
                    </select>
                    {a.bound_voice?.media_url && (
                      <audio controls className="w-full h-8" src={a.bound_voice.media_url} />
                    )}
                  </div>
                )}

                {a.ref_count > 0 && (
                  <div className="rounded-lg bg-amber-950/20 border border-amber-500/25 p-2 space-y-1">
                    <div className="text-[10px] text-amber-300">引用此资产的位置（解除后方可删除）：</div>
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {(a.referenced_by || []).map((r, i) => (
                        <span key={i} className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] text-slate-200">
                          {r.source_kind === 'asset' ? (
                            <span>👤 {r.title}</span>
                          ) : (
                            <button
                              type="button"
                              onClick={() => (r.source_kind === 'series' ? onOpenSeries(r.work_id) : onOpenWork(r.work_id))}
                              className="hover:text-indigo-300 cursor-pointer"
                            >
                              {r.source_kind === 'series' ? '📺' : '🎬'} {r.title || r.work_id}
                            </button>
                          )}
                          {r.source_kind === 'work' && (
                            <button
                              type="button"
                              onClick={() => handleUnlinkFromWork(r.work_id, a.id)}
                              title="解除该作品对此资产的引用关联"
                              className="text-rose-400 hover:text-rose-300 cursor-pointer ml-0.5"
                            >
                              ✕
                            </button>
                          )}
                          {r.source_kind === 'asset' && (
                            <button
                              type="button"
                              onClick={() => handleBindCastVoice({ id: r.work_id, extra: {} }, '')}
                              title="解除该角色对此音色的绑定"
                              className="text-rose-400 hover:text-rose-300 cursor-pointer ml-0.5"
                            >
                              ✕
                            </button>
                          )}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              <div className="pt-2 border-t border-slate-800/80 flex items-center justify-between gap-2 text-[11px]">
                <span className="text-slate-500 truncate">
                  {a.source_work_id ? `提取自：${a.source_work_id}` : '手动创建'}
                </span>
                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => openEditModal(a)}
                    className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
                  >
                    编辑
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDeleteAsset(a)}
                    className={`px-2.5 py-1 rounded border cursor-pointer ${
                      a.ref_count > 0
                        ? 'bg-slate-900 border-slate-700 text-slate-500 hover:text-amber-300'
                        : 'bg-rose-950/60 border-rose-500/30 text-rose-300 hover:bg-rose-900/60'
                    }`}
                    title={a.ref_count > 0 ? '正被作品引用，无法直接删除' : '删除此资产'}
                  >
                    删除
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* IMPORT FROM WORK MODAL */}
      {importOpen && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4" onClick={() => setImportOpen(false)}>
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-2xl rounded-2xl bg-[#131722] border border-slate-700 p-5 space-y-4 text-xs max-h-[86vh] overflow-y-auto"
          >
            <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
              <h2 className="text-base font-bold text-white">📥 从作品提取 / 导入资产</h2>
              <button type="button" onClick={() => setImportOpen(false)} className="px-2 py-1 rounded bg-slate-800 text-slate-300 cursor-pointer">✕</button>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 items-end">
              <div>
                <label className="block text-slate-400 mb-1">选择源作品</label>
                <select
                  value={importWorkId}
                  onChange={(e) => loadImportable(e.target.value)}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-slate-100"
                >
                  <option value="">-- 请选择作品 --</option>
                  {works.map((w) => (
                    <option key={w.work_id} value={w.work_id}>{w.title} ({w.work_id})</option>
                  ))}
                </select>
              </div>
              <label className="flex items-center gap-2 rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={linkOnImport}
                  onChange={(e) => setLinkOnImport(e.target.checked)}
                />
                <span>
                  <strong className="text-amber-300">导入后与原作品建立关联</strong>
                  <span className="block text-[10px] text-slate-400">勾选=原作品改为引用新资产 ID；不勾选=纯复制独立副本</span>
                </span>
              </label>
            </div>

            {importLoading ? (
              <div className="py-10 text-center text-slate-400">正在扫描作品内的角色、音色、BGM、场景与道具…</div>
            ) : importable ? (
              <div className="space-y-3">
                {KIND_TABS.map((kt) => {
                  const arr = (importable.items || {})[kt.id] || [];
                  if (arr.length === 0) return null;
                  return (
                    <div key={kt.id} className="rounded-xl bg-slate-950/70 border border-slate-800 p-3 space-y-2">
                      <div className="font-semibold text-slate-200">{kt.label}（{arr.length}）</div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        {arr.map((it) => {
                          const key = `${kt.id}::${it.item_id}`;
                          const checked = Boolean(selectedKeys[key]);
                          const coveredByCast =
                            kt.id === 'voice' &&
                            Boolean(selectedKeys[`cast::${it.item_id}`]) &&
                            Boolean(castWithVoice[it.item_id]);
                          return (
                            <div
                              key={key}
                              className={`rounded-lg p-2 border transition space-y-1.5 ${
                                coveredByCast
                                  ? 'bg-slate-900/40 border-cyan-500/30 opacity-75'
                                  : checked
                                    ? 'bg-emerald-950/35 border-emerald-500/50'
                                    : 'bg-slate-900/70 border-slate-800 hover:border-slate-700'
                              }`}
                            >
                              <label className="flex items-center gap-2.5 cursor-pointer">
                                <input
                                  type="checkbox"
                                  disabled={coveredByCast}
                                  checked={coveredByCast || checked}
                                  onChange={() => toggleSelectImport(kt.id, it.item_id)}
                                />
                                {it.preview_url && kt.id !== 'voice' && kt.id !== 'bgm' && (
                                  <img src={it.preview_url} alt={it.name} className="w-10 h-10 rounded object-cover shrink-0 bg-black" />
                                )}
                                <div className="min-w-0 flex-1">
                                  <div className="flex items-center gap-1.5">
                                    <span className="font-medium text-white truncate">{it.name}</span>
                                    {kt.id === 'cast' && Number(it.extra_image_count || 0) > 0 && (
                                      <span className="px-1.5 py-0.5 rounded bg-indigo-950/70 border border-indigo-500/40 text-[9px] text-indigo-200 shrink-0">
                                        📐 共 {it.total_image_count || (1 + it.extra_image_count)} 张组图
                                      </span>
                                    )}
                                  </div>
                                  <div className="text-[10px] text-slate-400 truncate">{it.description || it.item_id}</div>
                                  {coveredByCast && (
                                    <div className="text-[10px] text-cyan-300">🔗 将随上方角色一同导入并自动绑定</div>
                                  )}
                                  {!coveredByCast && it.linked_asset_id && (
                                    <div className="text-[10px] text-amber-300">已关联：{it.linked_asset_id}</div>
                                  )}
                                </div>
                              </label>
                              {kt.id === 'cast' && checked && it.has_voice && (
                                <label className="flex items-center gap-1.5 pl-6 text-[11px] text-cyan-300 cursor-pointer">
                                  <input
                                    type="checkbox"
                                    checked={Boolean(castWithVoice[it.item_id])}
                                    onChange={(e) => setCastWithVoice((prev) => ({ ...prev, [it.item_id]: e.target.checked }))}
                                  />
                                  <span>🎙️ 同时提取该角色音色并自动绑定</span>
                                </label>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="py-8 text-center text-slate-500">请先在上方选择一部作品</div>
            )}

            <div className="flex justify-end gap-2 pt-2 border-t border-slate-800">
              <button type="button" onClick={() => setImportOpen(false)} className="px-3.5 py-1.5 rounded-xl bg-slate-800 text-slate-300 cursor-pointer">取消</button>
              <button
                type="button"
                disabled={importing}
                onClick={runImport}
                className="px-4 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-medium cursor-pointer disabled:opacity-50"
              >
                {importing ? '导入中…' : linkOnImport ? '确认导入并建立关联' : '确认导入（独立复制）'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* DELETE CONFIRMATION MODAL */}
      {confirmDelete && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4" onClick={() => !deleting && setConfirmDelete(null)}>
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md rounded-2xl bg-[#131722] border border-rose-500/40 p-5 space-y-4 text-xs"
          >
            <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
              <h2 className="text-base font-bold text-white">⚠️ 确认删除全局资产</h2>
              <button type="button" disabled={deleting} onClick={() => setConfirmDelete(null)} className="px-2 py-1 rounded bg-slate-800 text-slate-300 cursor-pointer">✕</button>
            </div>
            <div className="space-y-1.5 text-slate-300 leading-relaxed">
              <p>
                确定要永久删除资产 <strong className="text-white">「{confirmDelete.name}」</strong>（<code className="text-slate-400">{confirmDelete.id}</code>）吗？
              </p>
              <p className="text-[11px] text-rose-300/90">
                删除后将同时清理 <code className="text-rose-200">data/assets/{confirmDelete.id}/</code> 中的媒体文件，此操作不可撤销。
              </p>
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-800">
              <button
                type="button"
                disabled={deleting}
                onClick={() => setConfirmDelete(null)}
                className="px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
              >
                取消
              </button>
              <button
                type="button"
                disabled={deleting}
                onClick={executeDeleteAsset}
                className="px-4 py-1.5 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-medium cursor-pointer disabled:opacity-50"
              >
                {deleting ? '删除中…' : '确认删除'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* CREATE / EDIT ASSET MODAL */}
      {editModal && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4" onClick={() => setEditModal(null)}>
          <form
            onSubmit={handleSaveAsset}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-lg rounded-2xl bg-[#131722] border border-slate-700 p-5 space-y-3 text-xs max-h-[85vh] overflow-y-auto"
          >
            <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
              <h2 className="text-base font-bold text-white">
                {editModal.mode === 'create' ? '+ 新建独立全局资产' : `✏️ 编辑资产（${editModal.id}）`}
              </h2>
              <button type="button" onClick={() => setEditModal(null)} className="px-2 py-1 rounded bg-slate-800 text-slate-300 cursor-pointer">✕</button>
            </div>

            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block text-slate-400 mb-1">资产类型</label>
                <select
                  disabled={editModal.mode === 'edit'}
                  value={editModal.form.kind}
                  onChange={(e) => setEditModal({ ...editModal, form: { ...editModal.form, kind: e.target.value } })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100 disabled:opacity-60"
                >
                  {KIND_TABS.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
                </select>
              </div>
              <div>
                <label className="block text-slate-400 mb-1">资产名称</label>
                <input
                  value={editModal.form.name}
                  onChange={(e) => setEditModal({ ...editModal, form: { ...editModal.form, name: e.target.value } })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                />
              </div>
            </div>

            <div>
              <label className="block text-slate-400 mb-1">中文说明 / 提示词</label>
              <textarea
                rows={2}
                value={editModal.form.description_zh}
                onChange={(e) => setEditModal({ ...editModal, form: { ...editModal.form, description_zh: e.target.value, prompt_zh: e.target.value } })}
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
              />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">英文描述 / 提示词</label>
              <textarea
                rows={2}
                value={editModal.form.description}
                onChange={(e) => setEditModal({ ...editModal, form: { ...editModal.form, description: e.target.value, prompt: e.target.value } })}
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100"
              />
            </div>

            {editModal.form.kind === 'cast' && (
              <div>
                <label className="block text-cyan-300 mb-1">🎙️ 绑定音色资产（可选，可随时解绑）</label>
                <select
                  value={editModal.form.extra?.voice_asset_id || ''}
                  onChange={(e) => setEditModal({ ...editModal, form: { ...editModal.form, extra: { ...(editModal.form.extra || {}), voice_asset_id: e.target.value } } })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                >
                  <option value="">不绑定音色</option>
                  {voiceAssets.map((v) => (
                    <option key={v.id} value={v.id}>🎙️ {v.name} ({v.id})</option>
                  ))}
                </select>
              </div>
            )}

            <div>
              <label className="block text-slate-400 mb-1">
                上传{editModal.form.kind === 'voice' || editModal.form.kind === 'bgm' ? '音频文件 (WAV / MP3)' : '图片文件 (JPG / PNG / WEBP)'}（可选）
              </label>
              <input
                type="file"
                accept={editModal.form.kind === 'voice' || editModal.form.kind === 'bgm' ? 'audio/*' : 'image/*'}
                onChange={async (e) => {
                  const f = e.target.files?.[0];
                  if (!f) return;
                  const b64 = await readFileAsDataUrl(f);
                  setEditModal((prev) => ({ ...prev, form: { ...prev.form, media_base64: b64, media_filename: f.name } }));
                }}
                className="w-full text-slate-300 file:mr-2 file:py-1 file:px-3 file:rounded-lg file:border-0 file:bg-slate-800 file:text-cyan-300"
              />
              {editModal.form.media_filename && <div className="text-[10px] text-emerald-300 mt-1">已选择：{editModal.form.media_filename}</div>}
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-slate-800">
              <button type="button" onClick={() => setEditModal(null)} className="px-3.5 py-1.5 rounded-xl bg-slate-800 text-slate-300 cursor-pointer">取消</button>
              <button type="submit" disabled={saving} className="px-4 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-medium cursor-pointer disabled:opacity-50">
                {saving ? '保存中…' : '保存'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
