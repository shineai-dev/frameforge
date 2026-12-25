import React, { useEffect, useState, useCallback } from 'react';

const api = async (path, opts = {}) => {
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
};

function parseHashRoute() {
  const raw = window.location.hash.replace(/^#/, '') || '/';
  const [pathPart, queryPart] = raw.split('?');
  const params = new URLSearchParams(queryPart || '');
  const m = pathPart.match(/^\/works\/([^/]+)$/);
  if (m) {
    return { view: 'work', workId: decodeURIComponent(m[1]), tab: params.get('tab') || 'progress' };
  }
  if (pathPart === '/recipes') return { view: 'recipes' };
  if (pathPart === '/create') return { view: 'create' };
  if (pathPart === '/settings') return { view: 'settings' };
  return { view: 'works' };
}

function fileUrl(workId, relPath) {
  return `/api/works/${encodeURIComponent(workId)}/files/${relPath.split('/').map(encodeURIComponent).join('/')}`;
}

function StatusPill({ status }) {
  const map = {
    done: 'bg-emerald-950/80 text-emerald-300 border-emerald-700/50',
    reused: 'bg-emerald-950/80 text-emerald-300 border-emerald-700/50',
    running: 'bg-sky-950/80 text-sky-300 border-sky-700/50 animate-pulse',
    failed: 'bg-rose-950/80 text-rose-300 border-rose-700/50',
    pending: 'bg-slate-800/80 text-slate-400 border-slate-700/60',
  };
  const cls = map[status] || map.pending;
  return <span className={`px-2 py-0.5 text-xs rounded-full border ${cls}`}>{status || 'pending'}</span>;
}

export default function App() {
  const [route, setRoute] = useState(parseHashRoute);
  const [sseConnected, setSseConnected] = useState(false);
  const [config, setConfig] = useState(null);
  const [works, setWorks] = useState([]);
  const [recipes, setRecipes] = useState([]);
  const [workDetail, setWorkDetail] = useState(null);
  const [toast, setToast] = useState('');

  const showToast = useCallback((msg) => {
    setToast(msg);
    setTimeout(() => setToast(''), 3200);
  }, []);

  const navigate = (hash) => {
    window.location.hash = hash;
  };

  useEffect(() => {
    const onHash = () => setRoute(parseHashRoute());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const loadGlobals = useCallback(async () => {
    try {
      const [cfg, wk, rec] = await Promise.all([
        api('/api/config'),
        api('/api/works'),
        api('/api/recipes'),
      ]);
      setConfig(cfg);
      setWorks(wk.works || []);
      setRecipes(rec.recipes || []);
    } catch (err) {
      console.error(err);
    }
  }, []);

  const loadWork = useCallback(async (wid) => {
    if (!wid) return;
    try {
      const data = await api(`/api/works/${encodeURIComponent(wid)}`);
      setWorkDetail(data);
    } catch (err) {
      console.error(err);
    }
  }, []);

  useEffect(() => {
    loadGlobals();
  }, [loadGlobals]);

  useEffect(() => {
    if (route.view === 'work' && route.workId) {
      loadWork(route.workId);
    }
  }, [route.view, route.workId, loadWork]);

  // Live SSE real-time updates from Core Backend Daemon & MCP
  useEffect(() => {
    const es = new EventSource('/api/events');
    es.addEventListener('connected', () => setSseConnected(true));
    const refresh = () => {
      loadGlobals();
      const cur = parseHashRoute();
      if (cur.view === 'work' && cur.workId) loadWork(cur.workId);
    };
    ['progress_updated', 'storyboard_updated', 'work_created', 'recipe_updated', 'feedback_updated', 'postprocess_done', 'config_updated'].forEach((ev) => {
      es.addEventListener(ev, refresh);
    });
    es.onerror = () => setSseConnected(false);
    return () => es.close();
  }, [loadGlobals, loadWork]);

  const storageMode = config?.storage?.mode || 'local';

  return (
    <div className="min-h-screen flex flex-col">
      {/* Top Navigation Bar (Comfy Studio dark aesthetic) */}
      <header className="sticky top-0 z-30 border-b border-slate-800/90 bg-[#0e1118]/95 backdrop-blur px-5 py-3 flex items-center justify-between gap-4 flex-wrap">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1.5 mr-1">
            <span className="w-3 h-3 rounded-full bg-indigo-500" />
            <span className="font-bold tracking-tight text-white text-base">FrameForge Studio</span>
          </div>
          <nav className="flex items-center gap-1 bg-slate-900/90 border border-slate-800 rounded-full p-1">
            {[
              { id: 'works', label: '项目库', hash: '#/' },
              { id: 'recipes', label: '配方模板', hash: '#/recipes' },
              { id: 'create', label: '新建作品', hash: '#/create' },
              { id: 'settings', label: '存储设置', hash: '#/settings' },
            ].map((item) => (
              <button
                key={item.id}
                onClick={() => navigate(item.hash)}
                className={`px-3.5 py-1 rounded-full text-xs font-medium transition cursor-pointer ${
                  route.view === item.id || (item.id === 'works' && route.view === 'work')
                    ? 'bg-indigo-600 text-white shadow'
                    : 'text-slate-400 hover:text-slate-100'
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>
        </div>

        <div className="flex items-center gap-3 text-xs">
          <span className="px-2.5 py-1 rounded-full bg-slate-900 border border-slate-800 text-slate-300">
            存储: <strong className="text-indigo-400 uppercase">{storageMode}</strong>
          </span>
          <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-900 border border-slate-800 text-slate-300">
            <span className={`w-2 h-2 rounded-full ${sseConnected ? 'bg-emerald-400' : 'bg-amber-400'}`} />
            {sseConnected ? '实时同步在线' : '重连中'}
          </span>
        </div>
      </header>

      {toast && (
        <div className="fixed bottom-5 right-5 z-50 bg-indigo-600 text-white text-sm px-4 py-2.5 rounded-xl shadow-lg border border-indigo-400/40">
          {toast}
        </div>
      )}

      <main className="flex-1 max-w-7xl w-full mx-auto px-5 py-6">
        {route.view === 'works' && <WorksView works={works} onOpen={(id) => navigate(`#/works/${id}?tab=progress`)} onNew={() => navigate('#/create')} />}
        {route.view === 'work' && (
          <WorkDetailView
            detail={workDetail}
            activeTab={route.tab}
            onTab={(t) => navigate(`#/works/${route.workId}?tab=${t}`)}
            onBack={() => navigate('#/')}
            onReload={() => loadWork(route.workId)}
            showToast={showToast}
          />
        )}
        {route.view === 'recipes' && <RecipesView recipes={recipes} onSaved={loadGlobals} showToast={showToast} />}
        {route.view === 'create' && (
          <CreateWorkView
            recipes={recipes}
            onCreated={(wid) => {
              loadGlobals();
              showToast(`已创建作品 ${wid}`);
              navigate(`#/works/${wid}?tab=design`);
            }}
            showToast={showToast}
          />
        )}
        {route.view === 'settings' && <SettingsView config={config} onSaved={(c) => { setConfig(c); loadGlobals(); showToast('存储配置已保存'); }} />}
      </main>
    </div>
  );
}

function WorksView({ works, onOpen, onNew }) {
  return (
    <div>
      <div className="flex items-center justify-between mb-5">
        <div>
          <h1 className="text-2xl font-bold text-white">作品项目库</h1>
          <p className="text-xs text-slate-400 mt-1">实时映射当前存储目录中的所有 FrameForge 视频作品，支持任意 Agent 通过 MCP 联动更新</p>
        </div>
        <button onClick={onNew} className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-medium cursor-pointer">
          + 新建作品
        </button>
      </div>
      {works.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-800 p-14 text-center text-slate-400">
          暂无作品。点击右上角「新建作品」，或直接让你的 AI Agent 调用 <code className="text-indigo-400">studio_create_work</code> 创建！
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
          {works.map((w) => {
            const pct = w.shot_count ? Math.round((w.done_shots / w.shot_count) * 100) : 0;
            return (
              <div
                key={w.work_id}
                onClick={() => onOpen(w.work_id)}
                className="group rounded-2xl bg-[#131722] border border-slate-800/90 hover:border-indigo-500/70 overflow-hidden cursor-pointer transition flex flex-col"
              >
                <div className="h-44 bg-[#090b10] relative flex items-center justify-center overflow-hidden">
                  {w.cover ? (
                    <img src={fileUrl(w.work_id, w.cover)} alt={w.title} className="w-full h-full object-contain" />
                  ) : (
                    <span className="text-xs text-slate-600">暂无预览封面</span>
                  )}
                  <div className="absolute top-2.5 right-2.5 flex gap-1.5">
                    {w.has_final && <span className="px-2 py-0.5 text-[11px] rounded-full bg-emerald-600/90 text-white font-medium">已出片</span>}
                    {w.has_compare && <span className="px-2 py-0.5 text-[11px] rounded-full bg-violet-600/90 text-white font-medium">含对比片</span>}
                    {w.pending_feedback_count > 0 && (
                      <span className="px-2 py-0.5 text-[11px] rounded-full bg-amber-500 text-black font-semibold">
                        {w.pending_feedback_count} 待处理批注
                      </span>
                    )}
                  </div>
                </div>
                <div className="p-4 flex-1 flex flex-col justify-between gap-3">
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="font-semibold text-slate-100 truncate group-hover:text-indigo-300">{w.title}</h3>
                      <span className="text-[11px] px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 shrink-0">{w.recipe}</span>
                    </div>
                    <p className="text-xs text-slate-400 line-clamp-2 mt-1.5">{w.logline || w.work_id}</p>
                  </div>
                  <div>
                    <div className="flex items-center justify-between text-[11px] text-slate-400 mb-1.5">
                      <span>{w.done_shots}/{w.shot_count} 镜 · {Number(w.total_duration_sec || 0).toFixed(1)}s</span>
                      <span>{w.consumed_cu != null ? `${w.consumed_cu} CU` : w.phase}</span>
                    </div>
                    <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                      <div className="h-full bg-gradient-to-r from-indigo-500 to-sky-400" style={{ width: `${w.has_final ? 100 : pct}%` }} />
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function WorkDetailView({ detail, activeTab, onTab, onBack, onReload, showToast }) {
  const [fbOpen, setFbOpen] = useState(false);
  const [fbTarget, setFbTarget] = useState('general');
  const [fbAction, setFbAction] = useState('reroll');
  const [fbComment, setFbComment] = useState('');
  const [subMode, setSubMode] = useState('bilingual');
  const [alignMode, setAlignMode] = useState('whisper');

  if (!detail) return <div className="text-slate-400 py-12 text-center">加载作品详情中…</div>;

  const { work_id: wid, storyboard: sb, state: st, cu_report: cu, postprocess: post, feedback: fb, assets } = detail;
  const shots = sb.shots || [];
  const doneCnt = Object.values(st?.shots || {}).filter((x) => x.status === 'done').length;
  const pct = shots.length ? Math.round((doneCnt / shots.length) * 100) : 0;
  const pendingFbCnt = (fb || []).filter((x) => x.status !== 'resolved').length;

  const openFeedbackFor = (target) => {
    setFbTarget(target);
    setFbOpen(true);
  };

  const submitFeedback = async (e) => {
    e.preventDefault();
    if (!fbComment.trim()) return;
    await api(`/api/works/${encodeURIComponent(wid)}/feedback`, {
      method: 'POST',
      body: JSON.stringify({ target: fbTarget, action: fbAction, comment: fbComment }),
    });
    setFbComment('');
    showToast('审片批注已写入队列，Agent 通过 MCP 即可读取执行！');
    onReload();
  };

  const triggerPostprocess = async () => {
    await api(`/api/works/${encodeURIComponent(wid)}/postprocess`, {
      method: 'POST',
      body: JSON.stringify({ subtitle_mode: subMode, align: alignMode }),
    });
    showToast('已触发本地 FFmpeg 重新压制，完成后自动刷新');
  };

  const triggerArchive = async () => {
    try {
      const res = await api(`/api/works/${encodeURIComponent(wid)}/archive`, { method: 'POST', body: '{}' });
      showToast(res.message || '归档完成');
    } catch (err) {
      showToast(`归档失败: ${err.message}`);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <button onClick={onBack} className="text-xs text-indigo-400 hover:text-indigo-300 mb-1 cursor-pointer">← 返回项目库</button>
          <h1 className="text-2xl font-bold text-white">{sb.title}</h1>
          <div className="text-xs text-slate-400 mt-1 flex flex-wrap gap-3">
            <span>ID: <code className="text-slate-300">{wid}</code></span>
            <span>配方: <code className="text-indigo-300">{sb.recipe || 'custom'}</code></span>
            <span>规格: {sb.resolution?.width}×{sb.resolution?.height}@{sb.resolution?.fps}fps</span>
            <span>音频: {sb.audio?.mode}</span>
          </div>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <a
            href={`/api/works/${encodeURIComponent(wid)}/export.md`}
            download={`${wid}.md`}
            className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700"
          >
            导出 Markdown
          </a>
          <button onClick={triggerArchive} className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700 cursor-pointer">
            归档至 NAS / Drive
          </button>
          <button onClick={onReload} className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700 cursor-pointer">
            手动刷新
          </button>
        </div>
      </div>

      {/* 4-Tab Bar */}
      <div className="flex gap-2 border-b border-slate-800 pb-1 flex-wrap">
        {[
          { id: 'design', label: '1. 设计拍板' },
          { id: 'storyboard', label: '2. 定妆与关键帧' },
          { id: 'progress', label: `3. 实时进度 (${doneCnt}/${shots.length})` },
          { id: 'final', label: '4. 成片与账单' },
        ].map((t) => (
          <button
            key={t.id}
            onClick={() => onTab(t.id)}
            className={`px-4 py-2 text-sm font-medium border-b-2 transition cursor-pointer ${
              activeTab === t.id ? 'border-indigo-500 text-white' : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* TAB 1: DESIGN */}
      {activeTab === 'design' && (
        <div className="space-y-4">
          <div className="rounded-2xl bg-[#131722] border border-slate-800 p-4 text-sm space-y-2">
            <div><strong className="text-slate-300">故事梗概：</strong>{sb.logline || '—'}</div>
            <div><strong className="text-slate-300">画风定义：</strong>{sb.style || '—'}</div>
            {sb.rhythm && <div><strong className="text-slate-300">节奏曲线：</strong>{sb.rhythm.pacing} ({sb.rhythm.shot_length_curve})</div>}
          </div>
          <div className="rounded-2xl bg-[#131722] border border-slate-800 overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-900/90 text-slate-400">
                <tr>
                  <th className="p-3">分镜</th>
                  <th className="p-3">标题</th>
                  <th className="p-3">时长</th>
                  <th className="p-3">引擎 / 模式</th>
                  <th className="p-3">台词 / 运镜</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {shots.map((s) => (
                  <tr key={s.id}>
                    <td className="p-3 font-mono text-indigo-300">{s.id} {s.representative ? '⭐' : ''}</td>
                    <td className="p-3 text-slate-200">{s.title}</td>
                    <td className="p-3">{s.target_duration_sec || s.duration_sec}s</td>
                    <td className="p-3 font-mono text-slate-400">{s.video_provider} / {s.h3_mode || 'ref2va'}</td>
                    <td className="p-3 text-slate-300">{s.dialogue || s.camera || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 2: STORYBOARD */}
      {activeTab === 'storyboard' && (
        <div className="space-y-6">
          {(sb.cast || []).length > 0 && (
            <section>
              <h2 className="text-sm font-semibold text-slate-300 border-l-2 border-indigo-500 pl-2.5 mb-3">Step 2A｜角色定妆与声纹</h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                {sb.cast.map((c) => (
                  <div key={c.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-3 space-y-2">
                    <div className="h-52 rounded-xl bg-[#090b10] flex items-center justify-center overflow-hidden">
                      {assets.cast_images[c.id] ? (
                        <img src={fileUrl(wid, assets.cast_images[c.id])} alt={c.name} className="w-full h-full object-contain" />
                      ) : (
                        <span className="text-xs text-slate-600">待生成定妆照</span>
                      )}
                    </div>
                    <div className="font-semibold text-sm">{c.name} <span className="text-xs text-slate-500">({c.id})</span></div>
                    <p className="text-xs text-slate-400 line-clamp-3">{c.description}</p>
                    {assets.cast_voices[c.id] && (
                      <audio controls className="w-full h-8" src={fileUrl(wid, assets.cast_voices[c.id])} />
                    )}
                  </div>
                ))}
              </div>
            </section>
          )}
          <section>
            <h2 className="text-sm font-semibold text-slate-300 border-l-2 border-indigo-500 pl-2.5 mb-3">Step 2B｜逐镜关键帧审图</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {shots.map((s) => (
                <div key={s.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-3.5 space-y-2.5">
                  <div className="flex items-center justify-between text-sm gap-2">
                    <span className="font-semibold text-white truncate">{s.id} · {s.title}</span>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className="text-xs text-slate-400">{s.duration_sec}s · {s.h3_mode || 'ref2va'}</span>
                      <button
                        type="button"
                        onClick={() => openFeedbackFor(s.id)}
                        className="px-2 py-0.5 rounded-md bg-indigo-600/20 hover:bg-indigo-600/40 text-indigo-300 border border-indigo-500/30 text-[11px] cursor-pointer"
                      >
                        批注
                      </button>
                    </div>
                  </div>
                  <div className="h-64 rounded-xl bg-[#090b10] flex items-center justify-center overflow-hidden">
                    {assets.shot_keyframes[s.id] ? (
                      <img src={fileUrl(wid, assets.shot_keyframes[s.id])} alt={s.id} className="w-full h-full object-contain" />
                    ) : (
                      <span className="text-xs text-slate-600">{s.h3_mode === 'video_drive' ? '视频锁动作模式（无需预画首帧）' : '待生成关键帧'}</span>
                    )}
                  </div>
                  <div className="text-xs text-slate-400">台词：{s.dialogue || '（无）'}</div>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}

      {/* TAB 3: LIVE PROGRESS & FEEDBACK */}
      {activeTab === 'progress' && (
        <div className="space-y-6">
          <div className="rounded-2xl bg-[#131722] border border-slate-800 p-4">
            <div className="flex items-center justify-between text-sm mb-2">
              <span>当前阶段：<code className="text-indigo-400">{st?.phase || 'draft'}</code></span>
              <span>{doneCnt} / {shots.length} 镜 ({pct}%)</span>
            </div>
            <div className="h-2.5 rounded-full bg-slate-800 overflow-hidden">
              <div className="h-full bg-gradient-to-r from-indigo-500 to-sky-400 transition-all" style={{ width: `${pct}%` }} />
            </div>
          </div>

          {(sb.bgm_segments || []).length > 0 && (
            <section>
              <h2 className="text-sm font-semibold text-slate-300 border-l-2 border-indigo-500 pl-2.5 mb-3">Phase -1｜BGM 实时试听</h2>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                {sb.bgm_segments.map((b) => (
                  <div key={b.id} className="rounded-xl bg-[#131722] border border-slate-800 p-3 space-y-2">
                    <div className="flex items-center justify-between text-xs">
                      <strong className="text-slate-100">{b.id}</strong>
                      <StatusPill status={st?.bgm?.[b.id]?.status || (assets.bgm_files[b.id] ? 'done' : 'pending')} />
                    </div>
                    <div className="text-[11px] text-slate-400">{(b.mood || []).join(', ')} {b.description}</div>
                    {assets.bgm_files[b.id] && <audio controls className="w-full h-8" src={fileUrl(wid, assets.bgm_files[b.id])} />}
                  </div>
                ))}
              </div>
            </section>
          )}

          {(sb.cast || []).length > 0 && (
            <section>
              <h2 className="text-sm font-semibold text-slate-300 border-l-2 border-indigo-500 pl-2.5 mb-3">Phase 0｜角色声纹锚点试听</h2>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                {sb.cast.map((c) => (
                  <div key={c.id} className="rounded-xl bg-[#131722] border border-slate-800 p-3 space-y-2">
                    <div className="flex items-center justify-between text-xs">
                      <strong className="text-slate-100">{c.name}</strong>
                      <StatusPill status={st?.voices?.[c.id]?.status || (assets.cast_voices[c.id] ? 'done' : 'pending')} />
                    </div>
                    {assets.cast_voices[c.id] && <audio controls className="w-full h-8" src={fileUrl(wid, assets.cast_voices[c.id])} />}
                  </div>
                ))}
              </div>
            </section>
          )}

          <section>
            <h2 className="text-sm font-semibold text-slate-300 border-l-2 border-indigo-500 pl-2.5 mb-3">Phase 1｜分镜渲染进度与实时预览</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {shots.map((s) => {
                const sst = st?.shots?.[s.id] || {};
                return (
                  <div key={s.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-3.5 space-y-2.5">
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <strong className="text-sm text-white truncate">{s.id} · {s.title}</strong>
                      <div className="flex items-center gap-1.5 shrink-0">
                        {sst.elapsed_sec != null && <span className="text-slate-400">{sst.elapsed_sec}s</span>}
                        <StatusPill status={sst.status || (assets.shot_videos[s.id] ? 'done' : 'pending')} />
                        <button
                          type="button"
                          onClick={() => openFeedbackFor(s.id)}
                          className="px-2 py-0.5 rounded-md bg-indigo-600/20 hover:bg-indigo-600/40 text-indigo-300 border border-indigo-500/30 text-[11px] cursor-pointer"
                        >
                          批注
                        </button>
                      </div>
                    </div>
                    <div className="h-64 rounded-xl bg-[#090b10] flex items-center justify-center overflow-hidden">
                      {assets.shot_videos[s.id] ? (
                        <video controls className="w-full h-full object-contain" src={fileUrl(wid, assets.shot_videos[s.id])} />
                      ) : (
                        <span className="text-xs text-slate-600">等待云端渲染回传…</span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        </div>
      )}

      {/* TAB 4: FINAL CUT & COST REPORT */}
      {activeTab === 'final' && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="rounded-xl bg-[#131722] border border-slate-800 p-3.5">
              <div className="text-xs text-slate-400">本次 CU 消耗</div>
              <div className="text-xl font-bold text-white mt-1">{cu ? `${cu.consumed_cu} CU` : '—'}</div>
              {cu && <div className="text-[11px] text-emerald-400 mt-0.5">{cu.start_cu} → {cu.end_cu} CU</div>}
            </div>
            <div className="rounded-xl bg-[#131722] border border-slate-800 p-3.5">
              <div className="text-xs text-slate-400">成片时长</div>
              <div className="text-xl font-bold text-white mt-1">{post ? `${post.total_duration_sec}s` : '未合成'}</div>
              <div className="text-[11px] text-slate-400 mt-0.5">{sb.resolution?.width}×{sb.resolution?.height}</div>
            </div>
            <div className="rounded-xl bg-[#131722] border border-slate-800 p-3.5">
              <div className="text-xs text-slate-400">Release QA</div>
              <div className="text-xl font-bold text-white mt-1">
                {post?.qa ? (post.qa.passed ? 'PASS' : 'WARN') : '—'}
              </div>
              {post?.qa && <div className="text-[11px] text-emerald-400 mt-0.5">音画误差 {post.qa.av_drift_ms}ms</div>}
            </div>
            <div className="rounded-xl bg-[#131722] border border-slate-800 p-3.5">
              <div className="text-xs text-slate-400">字幕模式</div>
              <div className="text-xl font-bold text-white mt-1">{post?.subtitle_mode || sb.audio?.subtitle_mode || '—'}</div>
              <div className="text-[11px] text-slate-400 mt-0.5">对齐: {post?.subtitle_align || 'script'}</div>
            </div>
          </div>

          {/* 1-Click Local Re-burn */}
          <div className="rounded-2xl bg-[#131722] border border-slate-800 p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="text-xs text-slate-300">本地 0 CU 一键重新合成（切换双语/单语/无字幕或 Whisper 对齐）：</div>
            <div className="flex items-center gap-2">
              <select value={subMode} onChange={(e) => setSubMode(e.target.value)} className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs">
                <option value="bilingual">双语硬字幕</option>
                <option value="single">单语硬字幕</option>
                <option value="none">无字幕</option>
              </select>
              <select value={alignMode} onChange={(e) => setAlignMode(e.target.value)} className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs">
                <option value="whisper">Whisper 自动打轴</option>
                <option value="script">剧本时间轴</option>
              </select>
              <button onClick={triggerPostprocess} className="px-3.5 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium cursor-pointer">
                立即重新合成
              </button>
            </div>
          </div>

          {assets.has_final ? (
            <div className="space-y-3">
              <h2 className="text-sm font-semibold text-slate-300 border-l-2 border-indigo-500 pl-2.5">最终成片</h2>
              <video controls className="w-full max-h-[540px] rounded-2xl bg-black border border-slate-800" src={fileUrl(wid, 'output/final.mp4')} />
            </div>
          ) : (
            <div className="rounded-2xl border border-dashed border-slate-800 p-10 text-center text-xs text-slate-500">尚未合成最终成片</div>
          )}

          {assets.has_compare && (
            <div className="space-y-3">
              <h2 className="text-sm font-semibold text-slate-300 border-l-2 border-violet-500 pl-2.5">原片 vs 重制片并排对比（compare.mp4）</h2>
              <video controls className="w-full max-h-[480px] rounded-2xl bg-black border border-slate-800" src={fileUrl(wid, 'output/compare.mp4')} />
            </div>
          )}
        </div>
      )}

      {/* Floating Feedback Drawer (accessible from any scroll position & any tab) */}
      <div className="fixed bottom-6 right-6 z-40 flex flex-col items-end gap-3">
        {fbOpen && (
          <div className="w-[400px] max-w-[calc(100vw-2rem)] rounded-2xl bg-[#131722]/95 backdrop-blur-md border border-indigo-500/50 shadow-2xl p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-indigo-300">审片批注 / 热重抽指令</h2>
              <button
                type="button"
                onClick={() => setFbOpen(false)}
                className="text-xs text-slate-400 hover:text-white px-2 py-0.5 rounded hover:bg-slate-800 cursor-pointer"
              >
                收起 ✕
              </button>
            </div>
            <form onSubmit={submitFeedback} className="space-y-2.5">
              <div className="grid grid-cols-2 gap-2">
                <select value={fbTarget} onChange={(e) => setFbTarget(e.target.value)} className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200">
                  <option value="general">整片 / 通用</option>
                  {shots.map((s) => <option key={s.id} value={s.id}>{s.id} ({s.title})</option>)}
                  {(sb.cast || []).map((c) => <option key={c.id} value={c.id}>角色/声音: {c.name}</option>)}
                  {(sb.bgm_segments || []).map((b) => <option key={b.id} value={b.id}>BGM: {b.id}</option>)}
                </select>
                <select value={fbAction} onChange={(e) => setFbAction(e.target.value)} className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200">
                  <option value="reroll">热重抽</option>
                  <option value="revise">修改提示词</option>
                  <option value="approve">确认通过</option>
                  <option value="extend_wait">再多等 5 分钟</option>
                </select>
              </div>
              <textarea
                rows={3}
                value={fbComment}
                onChange={(e) => setFbComment(e.target.value)}
                onKeyDown={(e) => {
                  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') submitFeedback(e);
                }}
                placeholder="例如：shot_03 仰头笑声再夸张一点，或者保留三人同框不要切镜…（Ctrl+Enter 快捷提交）"
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-100 resize-none"
              />
              <div className="flex items-center justify-between">
                <span className="text-[11px] text-slate-500">Agent 通过 MCP 自动读取队列</span>
                <button type="submit" className="px-4 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium cursor-pointer">
                  提交给 Agent
                </button>
              </div>
            </form>
            {(fb || []).length > 0 && (
              <div className="border-t border-slate-800 pt-2.5 space-y-1.5 max-h-44 overflow-y-auto pr-0.5">
                {fb.slice().reverse().map((item) => (
                  <div key={item.id} className="text-xs flex items-start justify-between gap-2 bg-slate-900/80 border border-slate-800 rounded-lg px-2.5 py-1.5">
                    <span className="break-words">
                      <code className="text-indigo-300 mr-1.5">[{item.target}/{item.action}]</code>
                      {item.comment}
                    </span>
                    <StatusPill status={item.status === 'resolved' ? 'done' : 'pending'} />
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        <button
          type="button"
          onClick={() => setFbOpen((v) => !v)}
          className="flex items-center gap-2 px-4 py-2.5 rounded-full bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold shadow-xl shadow-indigo-950/60 border border-indigo-400/40 cursor-pointer transition"
        >
          <span>💬 {fbOpen ? '收起批注面板' : '审片批注 / 热重抽'}</span>
          {pendingFbCnt > 0 && (
            <span className="px-1.5 py-0.5 rounded-full bg-amber-400 text-black text-[10px] font-bold leading-none">
              {pendingFbCnt}
            </span>
          )}
        </button>
      </div>
    </div>
  );
}

function RecipesView({ recipes, onSaved, showToast }) {
  const [name, setName] = useState('');
  const [title, setTitle] = useState('');
  const [desc, setDesc] = useState('');
  const [pacing, setPacing] = useState('');

  const createRecipe = async (e) => {
    e.preventDefault();
    try {
      await api('/api/recipes', {
        method: 'POST',
        body: JSON.stringify({
          name: name.trim(),
          title: title.trim() || name.trim(),
          description: desc.trim(),
          defaults: { resolution: { width: 1280, height: 720, fps: 24 }, video_provider: 'colab_h3', h3_mode: 'ref2va' },
          rhythm_template: { pacing: pacing.trim() || '自定义节奏曲线' },
          prompt_rules: [],
          lessons: [],
        }),
      });
      setName('');
      setTitle('');
      setDesc('');
      setPacing('');
      onSaved();
      showToast('配方模板已保存');
    } catch (err) {
      showToast(`保存失败: ${err.message}`);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">视频创作配方库（Recipes）</h1>
        <p className="text-xs text-slate-400 mt-1">沉淀验证过的爆款节奏、提示词规范与避坑经验，Agent 通过 MCP 自动读取与回写经验</p>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {recipes.map((r) => (
          <div key={r.name} className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-2.5">
            <div className="flex items-center justify-between">
              <strong className="text-white">{r.title}</strong>
              <span className="text-[11px] px-2 py-0.5 rounded-full bg-slate-800 text-indigo-300">{r.name} · {r._source}</span>
            </div>
            <p className="text-xs text-slate-400">{r.description}</p>
            {r.rhythm_template?.pacing && (
              <div className="text-xs bg-slate-900/80 border border-slate-800 rounded-lg p-2.5 text-slate-300">
                <strong>节奏：</strong>{r.rhythm_template.pacing}
              </div>
            )}
            {(r.prompt_rules || []).length > 0 && (
              <ul className="text-xs text-slate-400 list-disc pl-4 space-y-1">
                {r.prompt_rules.slice(0, 3).map((pr, i) => <li key={i}>{pr}</li>)}
              </ul>
            )}
          </div>
        ))}
      </div>

      <form onSubmit={createRecipe} className="rounded-2xl bg-[#131722] border border-slate-800 p-5 space-y-3">
        <h2 className="text-sm font-semibold text-white">新增自定义配方模板</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <input required value={name} onChange={(e) => setName(e.target.value)} placeholder="配方 ID (如 tech-explainer)" className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-xs" />
          <input required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="配方名称 (如 硬核科普动画配方)" className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-xs" />
        </div>
        <input value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="配方简介与适用场景" className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-xs" />
        <input value={pacing} onChange={(e) => setPacing(e.target.value)} placeholder="节奏曲线 (如 3s 黄金钩子 → 15s 拆解 → 5s 总结)" className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-xs" />
        <button type="submit" className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium cursor-pointer">保存配方</button>
      </form>
    </div>
  );
}

function CreateWorkView({ recipes, onCreated, showToast }) {
  const [workId, setWorkId] = useState('');
  const [title, setTitle] = useState('');
  const [recipe, setRecipe] = useState(recipes[0]?.name || 'comedy-short-drama');
  const [logline, setLogline] = useState('');
  const [style, setStyle] = useState('');

  const handleSubmit = async (e) => {
    e.preventDefault();
    try {
      await api('/api/works', {
        method: 'POST',
        body: JSON.stringify({ work_id: workId.trim(), title: title.trim(), recipe, logline, style }),
      });
      onCreated(workId.trim());
    } catch (err) {
      showToast(`创建失败: ${err.message}`);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="max-w-2xl mx-auto rounded-2xl bg-[#131722] border border-slate-800 p-6 space-y-4">
      <h1 className="text-xl font-bold text-white">新建视频作品</h1>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div>
          <label className="block text-xs text-slate-400 mb-1">作品 ID（小写字母/数字/短横线）</label>
          <input required value={workId} onChange={(e) => setWorkId(e.target.value)} placeholder="my-epic-short" className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm" />
        </div>
        <div>
          <label className="block text-xs text-slate-400 mb-1">套用配方模板</label>
          <select value={recipe} onChange={(e) => setRecipe(e.target.value)} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm">
            {recipes.map((r) => <option key={r.name} value={r.name}>{r.title} ({r.name})</option>)}
          </select>
        </div>
      </div>
      <div>
        <label className="block text-xs text-slate-400 mb-1">作品标题</label>
        <input required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="例如：雪王大战瑞幸鹿 第二集" className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm" />
      </div>
      <div>
        <label className="block text-xs text-slate-400 mb-1">故事梗概 / 创意说明</label>
        <textarea rows={3} value={logline} onChange={(e) => setLogline(e.target.value)} placeholder="输入你的创意或参考视频要求，创建后让你的 AI Agent 接手展开导演级分镜…" className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm" />
      </div>
      <div>
        <label className="block text-xs text-slate-400 mb-1">期望画风（可选）</label>
        <input value={style} onChange={(e) => setStyle(e.target.value)} placeholder="例如：好莱坞 IMAX 实拍 / 2D 日式热血作画 / 3D 皮克斯" className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm" />
      </div>
      <button type="submit" className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-semibold cursor-pointer">
        创建作品并进入审片台
      </button>
    </form>
  );
}

function SettingsView({ config, onSaved }) {
  const [st, setSt] = useState(config?.storage || {});
  useEffect(() => {
    if (config?.storage) setSt(config.storage);
  }, [config]);

  const handleSave = async (e) => {
    e.preventDefault();
    const updated = await api('/api/config', { method: 'PUT', body: JSON.stringify({ storage: st }) });
    onSaved(updated);
  };

  return (
    <form onSubmit={handleSave} className="max-w-2xl mx-auto rounded-2xl bg-[#131722] border border-slate-800 p-6 space-y-4">
      <div>
        <h1 className="text-xl font-bold text-white">过程文件与成品存储配置</h1>
        <p className="text-xs text-slate-400 mt-1">支持本地磁盘、局域网 NAS（含本地热缓存 + 归档）或 Google Drive（桌面同步盘 / rclone）</p>
      </div>

      <div>
        <label className="block text-xs text-slate-400 mb-1">存储模式</label>
        <select value={st.mode || 'local'} onChange={(e) => setSt({ ...st, mode: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm">
          <option value="local">本地磁盘（Local Disk）</option>
          <option value="nas">局域网 NAS（SMB / NFS 挂载路径）</option>
          <option value="gdrive">Google Drive（桌面同步盘 / rclone 远端）</option>
        </select>
      </div>

      {st.mode === 'local' && (
        <div>
          <label className="block text-xs text-slate-400 mb-1">本地作品根目录</label>
          <input value={st.local_works_dir || ''} onChange={(e) => setSt({ ...st, local_works_dir: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm font-mono" />
        </div>
      )}

      {st.mode === 'nas' && (
        <div className="space-y-3">
          <div>
            <label className="block text-xs text-slate-400 mb-1">NAS 路径（如 \\\\NAS\\Media\\frameforge 或 Z:\\frameforge 或 /Volumes/NAS/frameforge）</label>
            <input value={st.nas_path || ''} onChange={(e) => setSt({ ...st, nas_path: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm font-mono" />
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-300">
            <input type="checkbox" checked={Boolean(st.nas_use_hot_cache)} onChange={(e) => setSt({ ...st, nas_use_hot_cache: e.target.checked })} />
            启用本地 SSD 热缓存（渲染/FFmpeg 先写本地高速盘，完成后点归档同步到 NAS）
          </label>
          {st.nas_use_hot_cache && (
            <div>
              <label className="block text-xs text-slate-400 mb-1">本地热缓存目录</label>
              <input value={st.hot_cache_dir || ''} onChange={(e) => setSt({ ...st, hot_cache_dir: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm font-mono" />
            </div>
          )}
        </div>
      )}

      {st.mode === 'gdrive' && (
        <div className="space-y-3">
          <div>
            <label className="block text-xs text-slate-400 mb-1">Google Drive 桌面同步目录（如 G:\\My Drive\\frameforge）</label>
            <input value={st.gdrive_sync_dir || ''} onChange={(e) => setSt({ ...st, gdrive_sync_dir: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm font-mono" />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">或 rclone 远端名（可选，如 gdrive:frameforge）</label>
            <input value={st.gdrive_rclone_remote || ''} onChange={(e) => setSt({ ...st, gdrive_rclone_remote: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm font-mono" />
          </div>
        </div>
      )}

      <div className="text-xs text-slate-500 space-y-1">
        <div>当前生效工作目录：<code className="text-slate-300">{config?.resolved_works_root}</code></div>
        {config?.lan_url && (
          <div>局域网访问地址：<code className="text-indigo-300">{config.lan_url}</code>（手机 / 平板 / 同 Wi-Fi 设备可直接打开）</div>
        )}
      </div>

      <button type="submit" className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-semibold cursor-pointer">
        保存存储配置
      </button>
    </form>
  );
}
