import React, { useEffect, useRef, useState, useCallback } from 'react';
import BlueprintEditor from './BlueprintEditor';
import GlobalAssetsView from './GlobalAssetsView';
import GpuTelemetryChart from './GpuTelemetryChart';
import LeftSidebar from './LeftSidebar';
import RegenerateModal from './RegenerateModal';
import RevisionSidebar from './RevisionSidebar';
import SectionHeader from './SectionHeader';
import { SeriesDetailView, SeriesListView } from './SeriesView';
import StoryTimelineCard from './StoryTimelineCard';
import StyleTemplatesView from './StyleTemplatesView';
import TimelineView from './TimelineView';
import {
  AUDIO_GUIDE_MODE_LABELS,
  AUDIO_MODE_LABELS,
  BGM_PROVIDER_LABELS,
  H3_MODE_LABELS,
  IMAGE_PROVIDER_LABELS,
  PHASE_LABELS,
  STATUS_LABELS,
  VIDEO_PROVIDER_LABELS,
  VOICE_PROVIDER_LABELS,
  formatResolutionLabel,
  labelOf,
} from './labels';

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
    return { view: 'work', workId: decodeURIComponent(m[1]), tab: params.get('tab') || 'design' };
  }
  const ms = pathPart.match(/^\/series\/([^/]+)$/);
  if (ms) {
    return { view: 'series_detail', seriesId: decodeURIComponent(ms[1]) };
  }
  if (pathPart === '/series') return { view: 'series' };
  if (pathPart === '/assets') return { view: 'assets' };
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
    skipped_resume: 'bg-emerald-950/80 text-emerald-300 border-emerald-700/50',
    running: 'bg-sky-950/80 text-sky-300 border-sky-700/50 animate-pulse',
    failed: 'bg-rose-950/80 text-rose-300 border-rose-700/50',
    pending: 'bg-slate-800/80 text-slate-400 border-slate-700/60',
  };
  const cls = map[status] || map.pending;
  return <span className={`px-2 py-0.5 text-xs rounded-full border ${cls}`}>{labelOf(STATUS_LABELS, status || 'pending')}</span>;
}

export default function App() {
  const [route, setRoute] = useState(parseHashRoute);
  const [sseConnected, setSseConnected] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [config, setConfig] = useState(null);
  const [works, setWorks] = useState([]);
  const [seriesList, setSeriesList] = useState([]);
  const [recipes, setRecipes] = useState([]);
  const [styleTemplates, setStyleTemplates] = useState({ image_styles: [], video_styles: [], quality_presets: [] });
  const [workers, setWorkers] = useState([]);
  const [doorbellOverview, setDoorbellOverview] = useState({ latest_seq: 0, supported_worker_kinds: ['threejs_previs', 'blender_3d'], directors: [], workers: [] });
  const [agentDrawerOpen, setAgentDrawerOpen] = useState(false);
  const [agentDrawerScope, setAgentDrawerScope] = useState('work'); // 'work' | 'all'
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
      const [cfg, wk, ser, rec, db, stpl] = await Promise.all([
        api('/api/config'),
        api('/api/works'),
        api('/api/series'),
        api('/api/recipes'),
        api('/api/doorbell/status').catch(() => ({ latest_seq: 0, supported_worker_kinds: ['threejs_previs', 'blender_3d'], directors: [], workers: [] })),
        api('/api/style-templates').catch(() => ({ image_styles: [], video_styles: [], quality_presets: [] })),
      ]);
      setConfig(cfg);
      setWorks(wk.works || []);
      setSeriesList(ser.series || []);
      setRecipes(rec.recipes || []);
      setDoorbellOverview(db);
      setWorkers(db.workers || []);
      setStyleTemplates(stpl);
    } catch (err) {
      console.error(err);
    }
  }, []);

  const loadWork = useCallback(async (wid) => {
    if (!wid) return;
    try {
      const data = await api(`/api/works/${encodeURIComponent(wid)}`);
      setWorkDetail((prev) => {
        if (prev && prev.work_id === data.work_id && JSON.stringify(prev) === JSON.stringify(data)) {
          return prev;
        }
        return data;
      });
    } catch (err) {
      console.error(err);
    }
  }, []);

  // Partial progress-only refresh: updates ONLY progress/assets/tasks/review without ever touching storyboard or user's draft edits!
  const loadWorkProgress = useCallback(async (wid) => {
    if (!wid) return;
    try {
      const data = await api(`/api/works/${encodeURIComponent(wid)}`);
      setWorkDetail((prev) => {
        if (!prev || prev.work_id !== data.work_id) return data;
        return {
          ...prev,
          state: data.state,
          assets: data.assets,
          tasks: data.tasks,
          review_session: data.review_session,
          revisions: data.revisions,
          feedback: data.feedback,
          cu_report: data.cu_report,
          postprocess: data.postprocess,
          series_sync: data.series_sync,
        };
      });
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
    const refreshFull = () => {
      loadGlobals();
      const cur = parseHashRoute();
      if (cur.view === 'work' && cur.workId) loadWork(cur.workId);
    };
    const refreshProgressOnly = () => {
      loadGlobals();
      const cur = parseHashRoute();
      if (cur.view === 'work' && cur.workId) loadWorkProgress(cur.workId);
    };
    ['storyboard_updated'].forEach((ev) => es.addEventListener(ev, refreshFull));
    ['progress_updated', 'feedback_updated', 'revisions_updated', 'review_updated', 'tasks_updated', 'postprocess_done'].forEach((ev) => {
      es.addEventListener(ev, refreshProgressOnly);
    });
    ['work_created', 'series_updated', 'recipe_updated', 'workers_updated', 'config_updated'].forEach((ev) => {
      es.addEventListener(ev, loadGlobals);
    });
    es.onerror = () => setSseConnected(false);
    return () => es.close();
  }, [loadGlobals, loadWork, loadWorkProgress]);

  // Smart progress-only background polling: ONLY refreshes render progress/assets/tasks, NEVER touches storyboard or prompt drafts!
  useEffect(() => {
    if (!autoRefresh) return undefined;
    const isActivePhase = workDetail?.state?.phase && workDetail.state.phase !== 'done';
    const intervalMs = route.view === 'work' && isActivePhase ? 5000 : 12000;
    const timer = setInterval(() => {
      if (document.hidden) return;
      if (route.view === 'work' && route.workId) {
        if (route.tab === 'progress' || isActivePhase) {
          loadWorkProgress(route.workId);
        }
      } else if (route.view === 'works' || route.view === 'series') {
        loadGlobals();
      }
    }, intervalMs);
    return () => clearInterval(timer);
  }, [autoRefresh, route.view, route.workId, route.tab, workDetail?.state?.phase, loadWorkProgress, loadGlobals]);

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
              { id: 'series', label: '项目', hash: '#/series' },
              { id: 'works', label: '作品', hash: '#/' },
              { id: 'assets', label: '资产', hash: '#/assets' },
              { id: 'recipes', label: '模板', hash: '#/recipes' },
              { id: 'settings', label: '配置', hash: '#/settings' },
            ].map((item) => (
              <button
                key={item.id}
                onClick={() => navigate(item.hash)}
                className={`px-3.5 py-1 rounded-full text-xs font-medium transition cursor-pointer ${
                  route.view === item.id ||
                  (item.id === 'works' && (route.view === 'work' || route.view === 'create')) ||
                  (item.id === 'series' && route.view === 'series_detail')
                    ? 'bg-indigo-600 text-white shadow'
                    : 'text-slate-400 hover:text-slate-100'
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>
        </div>

        <div className="flex items-center gap-2.5 text-xs flex-wrap">
          {(() => {
            const dirCnt = (doorbellOverview.directors || []).length;
            const wrkCnt = (doorbellOverview.workers || []).length;
            const unreadTotal = [...(doorbellOverview.directors || []), ...(doorbellOverview.workers || [])].reduce((acc, x) => acc + (x.unread_count || 0), 0);
            return (
              <button
                type="button"
                onClick={() => { loadGlobals(); setAgentDrawerOpen(true); }}
                title="查看全局主/子 Agent 连接、门铃状态与断点游标"
                className={`px-2.5 py-1 rounded-full border cursor-pointer transition flex items-center gap-1.5 ${
                  unreadTotal > 0
                    ? 'bg-amber-950/60 border-amber-500/50 text-amber-200'
                    : 'bg-slate-900 border-slate-700 text-cyan-200 hover:border-cyan-500/60'
                }`}
              >
                <span>🔌 Agent 通道</span>
                <span className="text-[11px] text-slate-300">主 {dirCnt} · 子 {wrkCnt}</span>
                {unreadTotal > 0 && <span className="px-1.5 rounded-full bg-amber-400 text-black text-[10px] font-bold">{unreadTotal}</span>}
              </button>
            );
          })()}
          <span className="px-2.5 py-1 rounded-full bg-slate-900 border border-slate-800 text-slate-300">
            存储: <strong className="text-indigo-400 uppercase">{storageMode}</strong>
          </span>
          <button
            type="button"
            onClick={() => setAutoRefresh((v) => !v)}
            title="开启后仅局部静默刷新渲染进度与状态，绝不覆盖编辑中的提示词"
            className={`px-2.5 py-1 rounded-full border cursor-pointer transition ${
              autoRefresh
                ? 'bg-emerald-950/50 border-emerald-700/50 text-emerald-300'
                : 'bg-slate-900 border-slate-800 text-slate-500'
            }`}
          >
            进度刷新: {autoRefresh ? '开' : '关'}
          </button>
          <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-900 border border-slate-800 text-slate-300">
            <span className={`w-2 h-2 rounded-full ${sseConnected ? 'bg-emerald-400' : 'bg-amber-400'}`} />
            {sseConnected ? '实时同步在线' : '重连中'}
          </span>
        </div>
      </header>

      {agentDrawerOpen && (() => {
        const curWid = route.view === 'work' ? route.workId : '';
        const filterByWork = Boolean(curWid && agentDrawerScope === 'work');
        const shownDirectors = filterByWork
          ? (doorbellOverview.directors || []).filter((d) => !d.work_id || d.work_id === curWid)
          : (doorbellOverview.directors || []);
        const shownWorkers = filterByWork
          ? (doorbellOverview.workers || []).filter((w) => !w.work_id || w.work_id === curWid)
          : (doorbellOverview.workers || []);
        return (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4" onClick={() => setAgentDrawerOpen(false)}>
          <div className="w-full max-w-2xl rounded-2xl bg-[#131722] border border-slate-700 p-5 space-y-4 max-h-[82vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between gap-2 border-b border-slate-800 pb-3 flex-wrap">
              <div>
                <h2 className="text-base font-bold text-white">🔌 Agent 通道与门铃状态</h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  双向通知门铃总序号 <span className="font-mono text-cyan-300">seq #{doorbellOverview.latest_seq || 0}</span> · 服务端持久化断点游标防漏消息
                </p>
              </div>
              <div className="flex items-center gap-2">
                {curWid && (
                  <div className="inline-flex rounded-lg bg-slate-950 border border-slate-700 p-0.5 text-[11px]">
                    <button
                      type="button"
                      onClick={() => setAgentDrawerScope('work')}
                      className={`px-2 py-0.5 rounded-md cursor-pointer ${agentDrawerScope === 'work' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-slate-200'}`}
                    >
                      当前作品
                    </button>
                    <button
                      type="button"
                      onClick={() => setAgentDrawerScope('all')}
                      className={`px-2 py-0.5 rounded-md cursor-pointer ${agentDrawerScope === 'all' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-slate-200'}`}
                    >
                      全部全局
                    </button>
                  </div>
                )}
                <button
                  type="button"
                  onClick={() => setAgentDrawerOpen(false)}
                  className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 cursor-pointer"
                >
                  关闭
                </button>
              </div>
            </div>

            <div className="space-y-2">
              <div className="text-xs font-semibold text-indigo-300">🎬 主 Agent（导演双向审片与派单通道）</div>
              {shownDirectors.length === 0 ? (
                <div className="text-xs text-slate-500 rounded-xl bg-[#0d111a] border border-slate-800 p-3">
                  当前暂无活跃的主 Agent 门铃监听（当导演开启审片或挂起 <code className="text-slate-300">doorbell_watch.py --role director</code> 后自动显示）。
                </div>
              ) : (
                <div className="space-y-2">
                  {shownDirectors.map((d) => (
                    <div key={d.listener_id} className="rounded-xl bg-[#0d111a] border border-slate-800 p-3 flex items-center justify-between gap-2 flex-wrap text-xs">
                      <div className="flex items-center gap-2 flex-wrap">
                        <strong className="font-mono text-slate-100">{d.listener_id}</strong>
                        {d.work_id && <span className="px-1.5 py-0.5 rounded bg-slate-800 text-indigo-300 font-mono">{d.work_id}</span>}
                        <span className={`px-2 py-0.5 rounded border ${
                          d.doorbell_state === 'listening' ? 'bg-emerald-950/60 border-emerald-500/40 text-emerald-200'
                            : d.doorbell_state === 'ringing' ? 'bg-amber-950/70 border-amber-500/50 text-amber-200'
                              : 'bg-slate-900 border-slate-700 text-slate-300'
                        }`}>
                          {d.doorbell_state === 'listening' ? '🟢 门铃监听中' : d.doorbell_state === 'ringing' ? '🔔 有未读通知' : '⚪ 空闲'}
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-400 font-mono">
                        断点 seq #{d.cursor_seq || 0} · 未读 {d.unread_count || 0}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <span className="text-xs font-semibold text-cyan-300">🤖 已注册专职子 Agent（支持单作品专属或全局公共池）</span>
                <span className="text-[11px] text-slate-400">
                  支持类型：<code className="text-cyan-300">3D 白模预演（threejs_previs / blender_3d）</code>
                </span>
              </div>
              {shownWorkers.length === 0 ? (
                <div className="text-xs text-slate-500 rounded-xl bg-[#0d111a] border border-slate-800 p-3">
                  暂无已注册的子 Agent。外部白模 Agent 挂载 <code className="text-cyan-300">frameforge-worker</code> MCP 并调用 <code className="text-cyan-300">worker_register</code>（可选传 <code className="text-cyan-300">work_id</code> 绑定单作品，留空则为全局池）后会实时出现在这里。
                </div>
              ) : (
                <div className="space-y-2">
                  {shownWorkers.map((w) => (
                    <div key={w.agent_name} className="rounded-xl bg-[#0d111a] border border-slate-800 p-3 flex items-center justify-between gap-2 flex-wrap text-xs">
                      <div className="flex items-center gap-2 flex-wrap">
                        <strong className="font-mono text-slate-100">{w.agent_name}</strong>
                        <span className={`px-1.5 py-0.5 rounded border text-[10px] ${
                          w.work_id
                            ? 'bg-indigo-950/60 border-indigo-500/40 text-indigo-200 font-mono'
                            : 'bg-slate-800 border-slate-700 text-slate-300'
                        }`}>
                          {w.work_id ? `🎯 专属: ${w.work_id}` : '🌐 全局池'}
                        </span>
                        <span className={`px-2 py-0.5 rounded border ${
                          w.doorbell_state === 'listening' ? 'bg-emerald-950/60 border-emerald-500/40 text-emerald-200'
                            : w.doorbell_state === 'ringing' ? 'bg-amber-950/70 border-amber-500/50 text-amber-200'
                              : w.doorbell_state === 'busy' ? 'bg-sky-950/70 border-sky-500/45 text-sky-200'
                                : 'bg-slate-900 border-slate-700 text-slate-300'
                        }`}>
                          {w.doorbell_state === 'listening' ? '🟢 门铃监听中' : w.doorbell_state === 'ringing' ? '🔔 响铃待接单' : w.doorbell_state === 'busy' ? '🔵 执行中' : '⚪ 空闲'}
                        </span>
                        <span className="text-cyan-300 font-mono">[{(w.kinds || []).join(', ')}]</span>
                        {w.transport === 'webhook' && (
                          <span className="px-1.5 py-0.5 rounded bg-violet-950/60 border border-violet-500/35 text-violet-200 text-[10px]">
                            Webhook{w.last_push_status ? ` · ${w.last_push_status}` : ''}
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-slate-400 font-mono">
                        断点 seq #{w.cursor_seq || 0} · 未读 {w.unread_count || 0}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
        );
      })()}

      {toast && (
        <div className="fixed bottom-5 right-5 z-50 bg-indigo-600 text-white text-sm px-4 py-2.5 rounded-xl shadow-lg border border-indigo-400/40">
          {toast}
        </div>
      )}

      <main className={`flex-1 w-full mx-auto px-5 py-6 ${route.view === 'work' ? 'max-w-[1680px]' : 'max-w-7xl'}`}>
        {route.view === 'works' && <WorksView works={works} onOpen={(id) => navigate(`#/works/${id}?tab=design`)} onNew={() => navigate('#/create')} onReload={loadGlobals} showToast={showToast} />}
        {route.view === 'series' && (
          <SeriesListView
            seriesList={seriesList}
            api={api}
            onOpenSeries={(sid) => navigate(`#/series/${encodeURIComponent(sid)}`)}
            onReload={loadGlobals}
            showToast={showToast}
          />
        )}
        {route.view === 'series_detail' && (
          <SeriesDetailView
            seriesId={route.seriesId}
            api={api}
            onBack={() => navigate('#/series')}
            onOpenWork={(wid) => navigate(`#/works/${encodeURIComponent(wid)}?tab=design`)}
            showToast={showToast}
          />
        )}
        {route.view === 'assets' && (
          <GlobalAssetsView
            api={api}
            works={works}
            onOpenSeries={(sid) => navigate(`#/series/${encodeURIComponent(sid)}`)}
            onOpenWork={(wid) => navigate(`#/works/${encodeURIComponent(wid)}?tab=design`)}
            showToast={showToast}
          />
        )}
        {route.view === 'work' && (
          <WorkDetailView
            detail={workDetail}
            recipes={recipes}
            styleTemplates={styleTemplates}
            workers={workers}
            activeTab={route.tab}
            onTab={(t) => navigate(`#/works/${route.workId}?tab=${t}`)}
            onBack={() => navigate('#/')}
            onOpenSeries={(sid) => navigate(`#/series/${encodeURIComponent(sid)}`)}
            onReload={() => { loadWork(route.workId); loadGlobals(); }}
            showToast={showToast}
          />
        )}
        {route.view === 'recipes' && (
          <StyleTemplatesView
            styleTemplates={styleTemplates}
            recipesCount={recipes.length}
            api={api}
            onReload={loadGlobals}
            showToast={showToast}
            renderRecipesContent={() => <RecipesView recipes={recipes} onSaved={loadGlobals} showToast={showToast} />}
          />
        )}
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
        {route.view === 'settings' && (
          <SettingsView
            config={config}
            onSaved={(c) => { setConfig(c); loadGlobals(); showToast('系统配置已保存'); }}
          />
        )}
      </main>
    </div>
  );
}

function WorksView({ works, onOpen, onNew, onReload, showToast }) {
  const standaloneWorks = (works || []).filter((w) => !w.series_id);
  const projectLinkedCount = (works || []).length - standaloneWorks.length;
  const [confirmDelete, setConfirmDelete] = useState(null);
  const [deleting, setDeleting] = useState(false);

  const handleDeleteWork = async () => {
    if (!confirmDelete) return;
    setDeleting(true);
    try {
      await api(`/api/works/${encodeURIComponent(confirmDelete.work_id)}`, { method: 'DELETE' });
      showToast?.(`已删除作品「${confirmDelete.title}」`);
      setConfirmDelete(null);
      onReload?.();
    } catch (err) {
      showToast?.(`删除失败：${err.message}`);
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div>
      <div className="flex items-center justify-between mb-5 flex-wrap gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">独立作品库</h1>
          <p className="text-xs text-slate-400 mt-1">
            展示未归属多集项目的独立单集作品（支持一键升级为多集项目，不可逆）
            {projectLinkedCount > 0 ? ` · 另有 ${projectLinkedCount} 集项目分集已收纳在「项目」页` : ''}
          </p>
        </div>
        <button onClick={onNew} className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-medium cursor-pointer">
          + 新建作品
        </button>
      </div>
      {standaloneWorks.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-800 p-14 text-center text-slate-400">
          暂无独立作品。点击右上角「+ 新建作品」，或直接让你的 AI Agent 调用 <code className="text-indigo-400">studio_create_work</code> 创建！
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
          {standaloneWorks.map((w) => {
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
                    {(w.style_template_id || w.workflow_template_id || w.quality_preset || (w.shot_styles || []).length > 0 || (w.shot_workflows || []).length > 0) && (
                      <div className="flex items-center gap-1 flex-wrap mt-2 text-[10px] font-mono">
                        {w.style_template_id && (
                          <span className="px-1.5 py-0.5 rounded bg-indigo-950/70 border border-indigo-500/35 text-indigo-200" title="生图风格模板">
                            🎨 {w.style_template_id}
                          </span>
                        )}
                        {(w.workflow_template_id ? [w.workflow_template_id] : (w.shot_workflows || []).slice(0, 2)).map((wfId) => (
                          <span key={wfId} className="px-1.5 py-0.5 rounded bg-emerald-950/70 border border-emerald-500/35 text-emerald-200" title="节点工作流模板">
                            🧩 {wfId}
                          </span>
                        ))}
                        {(w.shot_styles || []).slice(0, 2).map((vsId) => (
                          <span key={vsId} className="px-1.5 py-0.5 rounded bg-cyan-950/70 border border-cyan-500/35 text-cyan-200" title="单镜拍法模板">
                            🎬 {vsId}
                          </span>
                        ))}
                        {w.quality_preset && (
                          <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-amber-200" title="云端画质档位">
                            ☁️ {w.quality_preset}
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                  <div>
                    <div className="flex items-center justify-between text-[11px] text-slate-400 mb-1.5">
                      <span>{w.done_shots}/{w.shot_count} 镜 · {Number(w.total_duration_sec || 0).toFixed(1)}s</span>
                      <div className="flex items-center gap-2">
                        <span>{w.consumed_cu != null ? `${w.consumed_cu} CU` : w.phase}</span>
                        <button
                          type="button"
                          onClick={(e) => { e.stopPropagation(); setConfirmDelete(w); }}
                          className="px-2 py-0.5 rounded bg-rose-950/60 hover:bg-rose-800/80 border border-rose-500/35 text-rose-300 text-[10px] cursor-pointer"
                          title="删除此作品"
                        >
                          删除
                        </button>
                      </div>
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

      {confirmDelete && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4" onClick={() => !deleting && setConfirmDelete(null)}>
          <div className="w-full max-w-md rounded-2xl bg-[#131722] border border-rose-500/40 p-5 space-y-4 shadow-2xl text-xs" onClick={(e) => e.stopPropagation()}>
            <h3 className="text-base font-semibold text-white">确认删除作品？</h3>
            <p className="text-slate-300 leading-relaxed">
              即将永久删除作品 <strong className="text-white">「{confirmDelete.title}」</strong>（<code className="text-rose-300">{confirmDelete.work_id}</code>）及其目录下的分镜图、音视频与成片文件。此操作不可恢复。
            </p>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" disabled={deleting} onClick={() => setConfirmDelete(null)} className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer">
                取消
              </button>
              <button type="button" disabled={deleting} onClick={handleDeleteWork} className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-medium cursor-pointer disabled:opacity-50">
                {deleting ? '删除中...' : '确认永久删除'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function WorkDetailView({ detail, recipes, styleTemplates, workers = [], activeTab, onTab, onBack, onOpenSeries, onReload, showToast }) {
  const [viewMode, setViewMode] = useState('steps'); // 'steps' | 'timeline'
  const [leftCollapsed, setLeftCollapsed] = useState(false);
  const [rightCollapsed, setRightCollapsed] = useState(false);
  const [regenModal, setRegenModal] = useState(null);
  const [subMode, setSubMode] = useState('bilingual');
  const [alignMode, setAlignMode] = useState('whisper');
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyList, setHistoryList] = useState([]);
  const [audioPlanModal, setAudioPlanModal] = useState(null);
  const [castViewTab, setCastViewTab] = useState({}); // { [cid]: 'sheet' | 'clean' }

  // Lifted Blueprint Draft State (controlled from Right Sidebar's top Director Console across all tabs!)
  const [draft, setDraft] = useState(null);
  const [blueprintDirty, setBlueprintDirty] = useState(false);
  const [blueprintSaving, setBlueprintSaving] = useState(false);
  const [rawJsonMode, setRawJsonMode] = useState(false);
  const [rawJsonText, setRawJsonText] = useState('');
  const [rawJsonError, setRawJsonError] = useState('');
  const [hasServerSbUpdate, setHasServerSbUpdate] = useState(false);
  const [promoteModalOpen, setPromoteModalOpen] = useState(false);
  const [promoteMode, setPromoteMode] = useState('episode_1');
  const [promoteTitle, setPromoteTitle] = useState('');
  const [promoting, setPromoting] = useState(false);
  const [rejectingTaskId, setRejectingTaskId] = useState('');
  const [rejectFeedback, setRejectFeedback] = useState('');
  const lastServerSbSigRef = useRef('');
  const lastWorkIdRef = useRef('');

  useEffect(() => {
    if (!detail?.storyboard) return;
    const sig = JSON.stringify(detail.storyboard);
    const switchedWork = lastWorkIdRef.current !== detail.work_id;
    if (switchedWork) {
      lastWorkIdRef.current = detail.work_id;
      lastServerSbSigRef.current = sig;
      setDraft(structuredClone(detail.storyboard));
      setBlueprintDirty(false);
      setHasServerSbUpdate(false);
      setRawJsonError('');
      if (rawJsonMode) setRawJsonText(JSON.stringify(detail.storyboard, null, 2));
      return;
    }
    if (sig === lastServerSbSigRef.current) return;
    // Server storyboard genuinely changed: NEVER clobber unsaved local edits!
    if (blueprintDirty) {
      setHasServerSbUpdate(true);
      return;
    }
    lastServerSbSigRef.current = sig;
    setDraft(structuredClone(detail.storyboard));
    setHasServerSbUpdate(false);
    setRawJsonError('');
    if (rawJsonMode) setRawJsonText(JSON.stringify(detail.storyboard, null, 2));
  }, [detail?.work_id, detail?.storyboard, blueprintDirty, rawJsonMode]);

  if (!detail) return <div className="text-slate-400 py-12 text-center">加载作品详情中…</div>;

  const {
    work_id: wid,
    storyboard: sb,
    state: st,
    cu_report: cu,
    postprocess: post,
    feedback: fb,
    revisions,
    review_session: reviewSession,
    assets,
    reference,
  } = detail;
  const shots = sb.shots || [];
  const renderedShotCount = Object.keys(assets?.shot_videos || {}).length;
  const doneCnt = Math.max(
    renderedShotCount,
    Object.values(st?.shots || {}).filter((x) => x.status === 'done').length
  );
  const pct = shots.length ? Math.round((doneCnt / shots.length) * 100) : 0;

  const mutateDraft = (updater) => {
    setDraft((prev) => {
      const next = structuredClone(prev || sb);
      updater(next);
      return next;
    });
    setBlueprintDirty(true);
  };

  const handleSaveDraft = async () => {
    setBlueprintSaving(true);
    setRawJsonError('');
    try {
      const payload = rawJsonMode ? JSON.parse(rawJsonText) : (draft || sb);
      await saveStoryboard(payload);
      setBlueprintDirty(false);
      showToast('蓝图已保存到服务端，Agent 下次执行将按最新方案运行！');
    } catch (err) {
      setRawJsonError(err.message);
      showToast(`保存失败：${err.message}`);
    } finally {
      setBlueprintSaving(false);
    }
  };

  const handleDiscardDraft = () => {
    setDraft(structuredClone(sb));
    setRawJsonText(JSON.stringify(sb, null, 2));
    setBlueprintDirty(false);
    setRawJsonError('');
  };

  const handleToggleRawJson = () => {
    if (!rawJsonMode) {
      setRawJsonText(JSON.stringify(draft || sb, null, 2));
      setRawJsonError('');
      setRawJsonMode(true);
      setViewMode('steps');
      onTab('design');
    } else {
      try {
        const parsed = JSON.parse(rawJsonText);
        setDraft(parsed);
        setRawJsonError('');
        setRawJsonMode(false);
      } catch (err) {
        setRawJsonError(`JSON 格式错误：${err.message}`);
      }
    }
  };

  const addRevisionItem = async (payload) => {
    await api(`/api/works/${encodeURIComponent(wid)}/revisions/items`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    showToast(`已加入第 ${revisions?.current_round || 1} 次修订队列！`);
    onReload();
  };

  const updateRevisionItem = async (itemId, patch) => {
    await api(`/api/works/${encodeURIComponent(wid)}/revisions/items/${encodeURIComponent(itemId)}`, {
      method: 'PUT',
      body: JSON.stringify(patch),
    });
    showToast('修订项已更新');
    onReload();
  };

  const deleteRevisionItem = async (itemId) => {
    await api(`/api/works/${encodeURIComponent(wid)}/revisions/items/${encodeURIComponent(itemId)}`, {
      method: 'DELETE',
    });
    showToast('已撤回该条修订');
    onReload();
  };

  const extendReview = async (minutes) => {
    await api(`/api/works/${encodeURIComponent(wid)}/review/extend`, {
      method: 'POST',
      body: JSON.stringify({ minutes }),
    });
    showToast(`已延长等待 +${minutes} 分钟（上限 5 分钟）`);
    onReload();
  };

  const handleReviewAction = async (action) => {
    await api(`/api/works/${encodeURIComponent(wid)}/review/action`, {
      method: 'POST',
      body: JSON.stringify({ action }),
    });
    if (action === 'shutdown_and_pause') {
      showToast('已通知 Agent 先释放 GPU 关机，你可以慢慢修改，完成后点提交并在对话说「继续」');
    } else if (action === 'submit_round') {
      showToast('已提交本轮修订并唤醒主 Agent！');
    } else {
      showToast('已确认无意见并按铃通知主 Agent 进入下一步！');
    }
    onReload();
  };

  const handleSaveStoryTimelineAndNotify = async (timelineText) => {
    const updatedSb = { ...(draft || sb), story_timeline: timelineText };
    await api(`/api/works/${encodeURIComponent(wid)}/storyboard`, {
      method: 'PUT',
      body: JSON.stringify(updatedSb),
    });
    setDraft(updatedSb);
    setBlueprintDirty(false);
    await api(`/api/works/${encodeURIComponent(wid)}/revisions/items`, {
      method: 'POST',
      body: JSON.stringify({
        target_type: 'script',
        target_id: 'story_timeline',
        target_label: '全局剧情与时间线脚本',
        mode: 'ai_revise',
        comment: '用户已在 Studio 修改了全局剧情与时间线脚本（story_timeline），请据此同步更新分镜与提示词。',
        prompt: timelineText,
      }),
    });
    await api(`/api/works/${encodeURIComponent(wid)}/review/action`, {
      method: 'POST',
      body: JSON.stringify({ action: 'submit_round' }),
    });
    showToast('已保存全局剧情时间线并按铃唤醒主 Agent 同步分镜！');
    onReload();
  };

  const handleApproveStoryTimeline = async (timelineText) => {
    if (blueprintDirty || (timelineText && timelineText !== sb?.story_timeline)) {
      const updatedSb = { ...(draft || sb), story_timeline: timelineText };
      await api(`/api/works/${encodeURIComponent(wid)}/storyboard`, {
        method: 'PUT',
        body: JSON.stringify(updatedSb),
      });
      setDraft(updatedSb);
      setBlueprintDirty(false);
    }
    await handleReviewAction('finish_review');
  };

  const openRegenFor = (cfg) => {
    setRightCollapsed(false);
    setRegenModal({
      ...cfg,
      renderedWarningCount: cfg.targetType === 'script' ? renderedShotCount : 0,
    });
  };

  const openFeedbackFor = (targetId) => {
    const shotHit = shots.find((x) => x.id === targetId);
    if (shotHit) {
      openRegenFor({
        targetType: activeTab === 'storyboard' ? 'keyframe' : 'shot_video',
        targetId: shotHit.id,
        targetLabel: `${shotHit.id} · ${shotHit.title || ''}`,
        currentPrompt: shotHit.prompt || '',
        currentProvider: shotHit.video_provider || 'colab_h3',
        providerOptions: VIDEO_PROVIDER_LABELS,
      });
      return;
    }
    const castHit = (sb.cast || []).find((x) => x.id === targetId);
    if (castHit) {
      openRegenFor({
        targetType: 'cast_image',
        targetId: castHit.id,
        targetLabel: `角色定妆 · ${castHit.name}`,
        currentPrompt: castHit.description || '',
        currentProvider: castHit.image_provider || 'agent_image',
        providerOptions: IMAGE_PROVIDER_LABELS,
      });
      return;
    }
    const bgmHit = (sb.bgm_segments || []).find((x) => x.id === targetId);
    if (bgmHit) {
      openRegenFor({
        targetType: 'bgm',
        targetId: bgmHit.id,
        targetLabel: `背景音乐 · ${bgmHit.id}`,
        currentPrompt: bgmHit.description || '',
        currentProvider: bgmHit.provider || 'colab_acestep',
        providerOptions: BGM_PROVIDER_LABELS,
      });
      return;
    }
    openRegenFor({
      targetType: 'script',
      targetId: 'script',
      targetLabel: '整片剧本与总方案',
      currentPrompt: sb.logline || '',
      defaultMode: 'ai_revise',
    });
  };

  const scrollToEl = (elId) => {
    setTimeout(() => {
      if (elId === 'top') {
        window.scrollTo({ top: 0, behavior: 'smooth' });
      } else {
        document.getElementById(elId)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }, 60);
  };

  const navigateShot = (sid) => {
    if (viewMode === 'steps') {
      if (activeTab !== 'storyboard' && activeTab !== 'progress') onTab('progress');
      scrollToEl(`shot-card-${sid}`);
    }
  };

  const navigateSection = (tab, elId) => {
    setViewMode('steps');
    onTab(tab);
    scrollToEl(elId);
  };

  const saveStoryboard = async (nextSb) => {
    await api(`/api/works/${encodeURIComponent(wid)}/storyboard`, {
      method: 'PUT',
      body: JSON.stringify(nextSb),
    });
    onReload();
  };

  const resetItem = async (kind, id) => {
    try {
      await api(`/api/works/${encodeURIComponent(wid)}/reset-state`, {
        method: 'POST',
        body: JSON.stringify({ kind, id }),
      });
      showToast(`已将 ${id} 标记为待重生成，下次执行将按最新方案重新生成`);
      onReload();
    } catch (err) {
      showToast(`重置失败: ${err.message}`);
    }
  };

  const quickSwitchCastVoice = async (castIdx, nextProvider) => {
    const nextSb = structuredClone(sb);
    nextSb.cast[castIdx].voice_provider = nextProvider;
    await saveStoryboard(nextSb);
    showToast(`已切换角色「${nextSb.cast[castIdx].name}」定音方案为：${labelOf(VOICE_PROVIDER_LABELS, nextProvider)}`);
  };

  const triggerPostprocess = async () => {
    await api(`/api/works/${encodeURIComponent(wid)}/postprocess`, {
      method: 'POST',
      body: JSON.stringify({ subtitle_mode: subMode, align: alignMode }),
    });
    showToast('已触发本地 FFmpeg 重新压制，完成后自动刷新');
  };

  const triggerLocalCodeRender = async () => {
    try {
      showToast('正在本地 0 算力渲染代码动画 / 矢量标注镜头…');
      const res = await api(`/api/works/${encodeURIComponent(wid)}/render-local`, {
        method: 'POST',
        body: JSON.stringify({}),
      });
      showToast(`本地 0 算力渲染完成（共 ${res.count || 0} 镜）！`);
      onReload();
    } catch (err) {
      showToast(`本地代码渲染失败：${err.message}`);
    }
  };

  const triggerGenerateTts = async () => {
    try {
      showToast('正在调用系统配置的 TTS 供应方生成配音并校准分镜时长…');
      const res = await api(`/api/works/${encodeURIComponent(wid)}/generate-tts`, {
        method: 'POST',
        body: JSON.stringify({ sync_durations: true }),
      });
      showToast(`TTS 生成完成（${res.provider}）：${(res.cast_voices || []).length} 个角色声纹，${(res.shots || []).length} 镜配音已对齐时长！`);
      onReload();
    } catch (err) {
      showToast(`TTS 生成失败：${err.message}`);
    }
  };

  const reviewAgentTask = async (taskId, decision, inlineFeedback = '') => {
    const feedback = decision === 'request_changes' ? (inlineFeedback || '').trim() : '';
    if (decision === 'request_changes' && !feedback) {
      showToast('请先填写具体打回修改意见');
      return;
    }
    try {
      await api(`/api/works/${encodeURIComponent(wid)}/tasks/${encodeURIComponent(taskId)}/review`, {
        method: 'POST',
        body: JSON.stringify({ decision, feedback }),
      });
      setRejectingTaskId('');
      setRejectFeedback('');
      showToast(decision === 'approve' ? '已验收通过该子 Agent 工单' : '已打回修改并按响门铃唤醒子 Agent');
      onReload();
    } catch (err) {
      showToast(`工单审阅操作失败：${err.message}`);
    }
  };

  const triggerSliceGroupPrevis = async (groupId, previsMasterVideo) => {
    try {
      showToast(`正在按子分镜时长切片分镜组 ${groupId} 母白模…`);
      const res = await api(`/api/works/${encodeURIComponent(wid)}/groups/${encodeURIComponent(groupId)}/slice-previs`, {
        method: 'POST',
        body: JSON.stringify({ previs_master_video: previsMasterVideo }),
      });
      showToast(`已切分 ${(res.sliced || []).length} 个子分镜白模驱动片段并锁定连续衔接！`);
      onReload();
    } catch (err) {
      showToast(`分镜组切片失败：${err.message}`);
    }
  };

  const triggerSeparateAudio = async (mode = 'local_onnx') => {
    try {
      showToast(mode === 'cloud_demucs' ? '已设为云端 L4 Demucs 高精分离…' : '正在本机执行词曲分离（0 CU）…');
      const res = await api(`/api/works/${encodeURIComponent(wid)}/separate-audio`, {
        method: 'POST',
        body: JSON.stringify({ mode }),
      });
      showToast(res.message || '音频分离完成');
      onReload();
    } catch (err) {
      showToast(`词曲分离失败：${err.message}`);
    }
  };

  const triggerSliceAudioGuides = async (forceAll = false) => {
    try {
      const res = await api(`/api/works/${encodeURIComponent(wid)}/slice-audio-guides`, {
        method: 'POST',
        body: JSON.stringify({ force_all: forceAll }),
      });
      const cnt = (res.sliced || []).length;
      showToast(
        cnt > 0
          ? `已完成 ${cnt} 镜音频驱动切片（24kHz WAV），可在分镜卡片直接试听`
          : '当前没有启用音频驱动的分镜（可先选择分镜模式或点击「全片一键拆分」）'
      );
      onReload();
    } catch (err) {
      showToast(`拆分音频失败：${err.message}`);
    }
  };

  const triggerAnalyzeAudio = async () => {
    try {
      showToast('正在本地 0 算力分析歌曲 BPM、重拍与歌词句界…');
      const res = await api(`/api/works/${encodeURIComponent(wid)}/analyze-audio`, {
        method: 'POST',
        body: JSON.stringify({ apply: false }),
      });
      setAudioPlanModal(res);
      onReload();
    } catch (err) {
      showToast(`音频分析失败：${err.message}`);
    }
  };

  const applyAudioPlanDirect = async () => {
    try {
      const res = await api(`/api/works/${encodeURIComponent(wid)}/analyze-audio`, {
        method: 'POST',
        body: JSON.stringify({ apply: true }),
      });
      setAudioPlanModal(null);
      showToast(`已按切点校准 ${res.applied_shots} 镜时长并重切 audio_guide.wav（已自动备份历史快照）`);
      onReload();
    } catch (err) {
      showToast(`应用切点失败：${err.message}`);
    }
  };

  const submitAudioPlanToAgent = async () => {
    if (!audioPlanModal) return;
    const lines = (audioPlanModal.segments || []).map(
      (seg) => `- ${seg.shot_id} [${seg.start_sec.toFixed(2)}s–${seg.end_sec.toFixed(2)}s, ${seg.duration_sec.toFixed(2)}s, ${seg.has_vocals ? '人声' : '纯音乐'}]: ${seg.lyrics || '（纯音乐段落）'}`
    );
    await addRevisionItem({
      target_type: 'script',
      target_id: 'mv_audio_cuts',
      target_label: `MV 歌词句界与重拍切点重拆（BPM ${audioPlanModal.bpm}，推荐 ${audioPlanModal.segment_count} 段）`,
      mode: 'ai_revise',
      prompt: '',
      comment: [
        `请根据本地音频分析结果（BPM ≈ ${audioPlanModal.bpm}，总长 ${audioPlanModal.total_duration_sec}s，当前分镜 ${shots.length} 镜 vs 推荐 ${audioPlanModal.segment_count} 段），合理合并或重拆现有分镜，使每个分镜的画面提示词、台词/歌词与精确起止时间完全对齐，并同步执行 slice-audio-guides：`,
        ...lines,
      ].join('\n'),
    });
    setAudioPlanModal(null);
  };

  const submitZhPromptRevision = async (targetType, targetId, targetLabel, { origZh, editedZh, currentEn }) => {
    const comment = [
      '【中文提示词直改修订】请严格按用户修改后的中文意图，同步重写合规的英文模型提示词与中文翻译：',
      origZh ? `- 原中文：${origZh}` : '- 原中文：（无）',
      `- 用户修改后中文：${editedZh}`,
    ].join('\n');
    await addRevisionItem({
      target_type: targetType,
      target_id: targetId,
      target_label: targetLabel,
      mode: 'ai_revise',
      prompt: currentEn || '',
      comment,
    });
  };

  const openHistoryModal = async () => {
    try {
      const res = await api(`/api/works/${encodeURIComponent(wid)}/history`);
      setHistoryList(res.snapshots || []);
      setHistoryOpen(true);
    } catch (err) {
      showToast(`加载历史版本失败：${err.message}`);
    }
  };

  const restoreSnapshot = async (snapshotId) => {
    try {
      await api(`/api/works/${encodeURIComponent(wid)}/restore`, {
        method: 'POST',
        body: JSON.stringify({ snapshot_id: snapshotId }),
      });
      setHistoryOpen(false);
      showToast(`已一键回退到历史版本 ${snapshotId}`);
      onReload();
    } catch (err) {
      showToast(`回退失败：${err.message}`);
    }
  };

  const triggerArchive = async () => {
    try {
      const res = await api(`/api/works/${encodeURIComponent(wid)}/archive`, { method: 'POST', body: '{}' });
      showToast(res.message || '归档完成');
    } catch (err) {
      showToast(`归档失败: ${err.message}`);
    }
  };

  const openPromoteModal = () => {
    setPromoteMode('episode_1');
    setPromoteTitle(`${sb.title || wid}（项目）`);
    setPromoteModalOpen(true);
  };

  const confirmPromoteToSeries = async () => {
    setPromoting(true);
    try {
      const res = await api(`/api/works/${encodeURIComponent(wid)}/promote-to-series`, {
        method: 'POST',
        body: JSON.stringify({
          title: promoteTitle.trim() || undefined,
          mode: promoteMode,
        }),
      });
      setPromoteModalOpen(false);
      showToast(
        promoteMode === 'pilot'
          ? `已升级为项目「${res.series?.title || res.series_id}」并设为样片（资产已沉淀，正片可从第 1 集开拍）！`
          : `已升级为项目「${res.series?.title || res.series_id}」第 1 集！`
      );
      onReload();
      onOpenSeries?.(res.series_id);
    } catch (err) {
      showToast(`升级项目失败：${err.message}`);
    } finally {
      setPromoting(false);
    }
  };

  const triggerSyncFromSeries = async () => {
    try {
      const res = await api(`/api/works/${encodeURIComponent(wid)}/sync-series-assets`, {
        method: 'POST',
        body: JSON.stringify({ overwrite_local: false }),
      });
      showToast(`已从连续剧资产库同步至 v${res.asset_version}（角色 ${res.cast_count} · 场景 ${res.scene_count} · 道具 ${res.prop_count}）`);
      onReload();
    } catch (err) {
      showToast(`同步项目资产失败：${err.message}`);
    }
  };

  return (
    <div className="flex flex-col lg:flex-row gap-5 items-start">
      {/* LEFT SIDEBAR: Production Outline & Asset Tree (Plan A) */}
      <LeftSidebar
        storyboard={sb}
        state={st}
        assets={assets}
        cuReport={cu}
        revisions={revisions}
        activeTab={activeTab}
        viewMode={viewMode}
        onNavigateShot={navigateShot}
        onNavigateSection={navigateSection}
        collapsed={leftCollapsed}
        onToggleCollapse={() => setLeftCollapsed((v) => !v)}
      />

      {/* CENTER MAIN WORKSPACE */}
      <div className="flex-1 min-w-0 w-full space-y-5">
      {/* Work Template Provenance Bar (shows exact recipe, image style, workflows, shot styles & quality preset) */}
      {(() => {
        const ro = sb.render_options || {};
        const shotStyles = Array.from(new Set((sb.shots || []).map((x) => x.video_style_id).filter((x) => x && x !== 'none')));
        const shotWfs = Array.from(new Set((sb.shots || []).map((x) => x.workflow_template_id).filter(Boolean)));
        return (
          <div className="rounded-xl bg-[#131722] border border-slate-800/90 px-3.5 py-2 text-[11px] flex items-center gap-2 flex-wrap">
            <span className="text-slate-400 font-medium">🏷️ 关联模板：</span>
            <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-200 font-mono">📋 配方: {sb.recipe || 'custom'}</span>
            {sb.style_template_id && (
              <span className="px-2 py-0.5 rounded bg-indigo-950/70 border border-indigo-500/35 text-indigo-200 font-mono">
                🎨 画风: {sb.style_template_id}
              </span>
            )}
            {ro.workflow_template_id && (
              <span className="px-2 py-0.5 rounded bg-emerald-950/70 border border-emerald-500/35 text-emerald-200 font-mono">
                🧩 默认工作流: {ro.workflow_template_id}
              </span>
            )}
            {shotWfs.filter((x) => x !== ro.workflow_template_id).map((wfId) => (
              <span key={wfId} className="px-2 py-0.5 rounded bg-emerald-950/50 border border-emerald-500/30 text-emerald-300 font-mono">
                🧩 分镜工作流: {wfId}
              </span>
            ))}
            {shotStyles.map((vsId) => (
              <span key={vsId} className="px-2 py-0.5 rounded bg-cyan-950/60 border border-cyan-500/30 text-cyan-200 font-mono">
                🎬 拍法: {vsId}
              </span>
            ))}
            {ro.quality_preset && (
              <span className="px-2 py-0.5 rounded bg-amber-950/50 border border-amber-500/35 text-amber-200 font-mono">
                ☁️ 画质: {ro.quality_preset}
              </span>
            )}
          </div>
        );
      })()}

      {detail.series_sync && (
        <div className={`rounded-xl px-3.5 py-2.5 text-xs border flex items-center justify-between gap-3 flex-wrap ${
          detail.series_sync.status === 'outdated'
            ? 'bg-amber-950/35 border-amber-500/45 text-amber-200'
            : 'bg-indigo-950/30 border-indigo-500/35 text-indigo-200'
        }`}>
          <div className="flex items-center gap-2 flex-wrap">
            <span>
              📺 隶属项目 <strong>{detail.series_sync.series_title}</strong> · {sb.episode_role === 'pilot' || Number(detail.series_sync.episode_number) === 0 ? '🎞️ 先导样片（Pilot）' : `第 ${detail.series_sync.episode_number} 集`}
            </span>
            <span className="px-2 py-0.5 rounded-full bg-black/30 text-[11px]">
              {detail.series_sync.status === 'outdated'
                ? `项目资产库已更新至 v${detail.series_sync.series_asset_version}（本集 v${detail.series_sync.work_asset_version}）`
                : `已与项目资产库同步 (v${detail.series_sync.series_asset_version})`}
            </span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {detail.series_sync.status === 'outdated' && (
              <button
                type="button"
                onClick={triggerSyncFromSeries}
                className="px-2.5 py-1 rounded-lg bg-amber-500/25 hover:bg-amber-500/45 text-amber-100 border border-amber-400/50 font-medium cursor-pointer"
              >
                🔄 一键同步项目最新资产
              </button>
            )}
            <button
              type="button"
              onClick={() => onOpenSeries?.(detail.series_sync.series_id)}
              className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 cursor-pointer"
            >
              进入所属项目 →
            </button>
          </div>
        </div>
      )}
      {promoteModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4" onClick={() => setPromoteModalOpen(false)}>
          <div className="w-full max-w-lg rounded-2xl bg-[#131722] border border-slate-700 p-5 space-y-4 text-xs" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between gap-2 border-b border-slate-800 pb-3">
              <div>
                <h2 className="text-base font-bold text-white">📺 升级为多集项目</h2>
                <p className="text-slate-400 mt-0.5">单集升级为项目后不可逆，将自动提取当前角色定妆、锁定声纹、场景、道具与画风到项目共享资产库。</p>
              </div>
              <button type="button" onClick={() => setPromoteModalOpen(false)} className="px-2 py-1 rounded bg-slate-800 text-slate-300 cursor-pointer">✕</button>
            </div>

            <div>
              <label className="block text-slate-400 mb-1">新项目名称</label>
              <input
                value={promoteTitle}
                onChange={(e) => setPromoteTitle(e.target.value)}
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100 text-sm"
              />
            </div>

            <div className="space-y-2">
              <label className="block text-slate-400">选择当前作品在新项目中的定位：</label>
              <button
                type="button"
                onClick={() => setPromoteMode('episode_1')}
                className={`w-full text-left rounded-xl border p-3 transition cursor-pointer ${
                  promoteMode === 'episode_1'
                    ? 'bg-indigo-950/50 border-indigo-500 text-white'
                    : 'bg-[#0d111a] border-slate-800 text-slate-300 hover:border-slate-600'
                }`}
              >
                <div className="font-semibold text-sm">🎬 作为项目第 1 集（EP 01）</div>
                <div className="text-slate-400 mt-1">当前作品直接归入正片第 1 集，后续点「续拍下一集」将从第 2 集开始并继承全部资产。</div>
              </button>
              <button
                type="button"
                onClick={() => setPromoteMode('pilot')}
                className={`w-full text-left rounded-xl border p-3 transition cursor-pointer ${
                  promoteMode === 'pilot'
                    ? 'bg-cyan-950/50 border-cyan-500 text-white'
                    : 'bg-[#0d111a] border-slate-800 text-slate-300 hover:border-slate-600'
                }`}
              >
                <div className="font-semibold text-sm">🎞️ 作为项目先导样片（Pilot），沿用其资产资源</div>
                <div className="text-slate-400 mt-1">提取全部角色/声纹/场景/道具/画风沉淀到项目库；本作品作为样片参考保留，不占集数，正片直接从第 1 集正式开拍。</div>
              </button>
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-slate-800">
              <button type="button" onClick={() => setPromoteModalOpen(false)} className="px-3.5 py-1.5 rounded-xl bg-slate-800 text-slate-300 cursor-pointer">取消</button>
              <button
                type="button"
                disabled={promoting}
                onClick={confirmPromoteToSeries}
                className="px-4 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-medium cursor-pointer disabled:opacity-50"
              >
                {promoting ? '升级中…' : (promoteMode === 'pilot' ? '确认升级（作为样片）' : '确认升级（作为第 1 集）')}
              </button>
            </div>
          </div>
        </div>
      )}
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <button
            onClick={() => (detail.series_sync?.series_id ? onOpenSeries?.(detail.series_sync.series_id) : onBack())}
            className="text-xs text-indigo-400 hover:text-indigo-300 mb-1 cursor-pointer"
          >
            {detail.series_sync?.series_id ? '← 返回所属项目' : '← 返回作品库'}
          </button>
          <h1 className="text-2xl font-bold text-white">{sb.title}</h1>
          <div className="text-xs text-slate-400 mt-1 flex flex-wrap gap-3">
            <span>规格：{formatResolutionLabel(sb.resolution)}</span>
            <span>音频：{labelOf(AUDIO_MODE_LABELS, sb.audio?.mode)}</span>
            <span>阶段：<strong className="text-indigo-300">{labelOf(PHASE_LABELS, st?.phase || 'draft')}</strong></span>
            {sb.remake?.rea_dir && (
              <span className="px-2 py-0.5 rounded-full bg-violet-600/20 text-violet-300 border border-violet-500/30">
                已关联 rea-video 重制参考
              </span>
            )}
          </div>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {!detail.series_sync && (
            <button
              type="button"
              onClick={openPromoteModal}
              title="将本独立作品升级为多集项目（可选作为第 1 集或作为样片沿用资产，单向不可逆）"
              className="px-3 py-1.5 rounded-xl bg-indigo-600/20 hover:bg-indigo-600/40 text-indigo-200 border border-indigo-500/40 text-xs font-medium cursor-pointer"
            >
              📺 升级为项目
            </button>
          )}
          <button
            type="button"
            onClick={() => openRegenFor({
              targetType: 'script',
              targetId: 'script',
              targetLabel: '整片剧本与总方案',
              currentPrompt: sb.logline || '',
              defaultMode: 'ai_revise',
            })}
            title={renderedShotCount > 0 ? `已有 ${renderedShotCount} 镜渲染完成，改整片剧本会导致重新渲染` : '在渲染前让 AI 修订整片剧本'}
            className={`px-3 py-1.5 rounded-lg text-xs border cursor-pointer ${
              renderedShotCount > 0
                ? 'bg-amber-950/40 hover:bg-amber-900/50 text-amber-300 border-amber-500/40'
                : 'bg-indigo-600/25 hover:bg-indigo-600/40 text-indigo-200 border-indigo-500/40'
            }`}
          >
            {renderedShotCount > 0 ? '⚠️ 重写整片剧本' : '✏️ AI 修订整片剧本'}
          </button>
          {/* Dual View Switcher: Step-by-Step vs NLE Multi-Track Timeline */}
          <div className="flex items-center rounded-xl bg-slate-900 border border-slate-700 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setViewMode('steps')}
              className={`px-3 py-1.5 rounded-lg font-medium transition cursor-pointer ${
                viewMode === 'steps' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-white'
              }`}
            >
              📋 分步制片视图
            </button>
            <button
              type="button"
              onClick={() => setViewMode('timeline')}
              className={`px-3 py-1.5 rounded-lg font-medium transition cursor-pointer ${
                viewMode === 'timeline' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-white'
              }`}
            >
              🎞️ 多轨时间轴视图
            </button>
          </div>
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

      {viewMode === 'timeline' ? (
        <TimelineView
          workId={wid}
          storyboard={sb}
          state={st}
          assets={assets}
          feedback={fb}
          onSaveStoryboard={saveStoryboard}
          onResetItem={resetItem}
          onAnnotate={openFeedbackFor}
          onTriggerPostprocess={triggerPostprocess}
          showToast={showToast}
        />
      ) : (
        <>
          {/* Pipeline Stage Stepper Bar */}
          <div className="flex gap-2 border-b border-slate-800 pb-1 flex-wrap">
            {[
              { id: 'design', label: '① 设计与总方案' },
              { id: 'storyboard', label: '② 定妆、定音与关键帧' },
              { id: 'progress', label: `③ 渲染进度 (${doneCnt}/${shots.length})` },
              { id: 'final', label: '④ 成片交付与账单' },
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

          {/* Non-destructive server update banner when user has unsaved local edits */}
          {hasServerSbUpdate && (
            <div className="rounded-xl bg-amber-950/50 border border-amber-500/45 px-4 py-2.5 flex items-center justify-between gap-3 flex-wrap text-xs text-amber-200">
              <span>⚠️ 检测到服务端蓝图已被 Agent 更新，但为保护你正在编辑的提示词草稿未自动覆盖。</span>
              <button
                type="button"
                onClick={() => {
                  lastServerSbSigRef.current = JSON.stringify(sb);
                  setDraft(structuredClone(sb));
                  setBlueprintDirty(false);
                  setHasServerSbUpdate(false);
                  showToast('已拉取服务端最新蓝图');
                }}
                className="px-3 py-1 rounded-lg bg-amber-500 hover:bg-amber-400 text-black font-semibold cursor-pointer"
              >
                拉取最新（放弃本地草稿）
              </button>
            </div>
          )}

          {/* TAB 1: FULL CHINESE DIRECTOR BLUEPRINT EDITOR (Simple & Pro Views) */}
          {activeTab === 'design' && (
            <>
              <StoryTimelineCard
                draft={draft || sb}
                saving={blueprintSaving}
                onChangeTimeline={(val) => mutateDraft((cur) => ({ ...cur, story_timeline: val }))}
                onSaveAndNotify={handleSaveStoryTimelineAndNotify}
                onApproveAndNext={handleApproveStoryTimeline}
              />
              <BlueprintEditor
                workId={wid}
                draft={draft || sb}
                mutate={mutateDraft}
                rawMode={rawJsonMode}
                rawText={rawJsonText}
                onChangeRawText={(t) => { setRawJsonText(t); setBlueprintDirty(true); }}
                rawError={rawJsonError}
                assets={assets}
                reference={reference}
                recipes={recipes}
                styleTemplates={styleTemplates}
                lintWarnings={detail.lint_warnings}
                audioAnalysis={detail.audio_analysis}
                onResetItem={resetItem}
                onOpenRegen={openRegenFor}
                onSliceAudioGuides={triggerSliceAudioGuides}
                onAnalyzeAudio={triggerAnalyzeAudio}
                onSeparateAudio={triggerSeparateAudio}
                onSliceGroupPrevis={triggerSliceGroupPrevis}
                onSubmitZhPromptRevision={submitZhPromptRevision}
                onOpenHistory={openHistoryModal}
              />
            </>
          )}

          {/* TAB 2: STYLE ANCHOR + CAST PORTRAITS/DELUXE SHEETS + SCENES/PROPS + BGM + KEYFRAMES */}
          {activeTab === 'storyboard' && (
            <div className="space-y-6">
              {((sb.cast || []).length > 1 || assets.style_anchor_image || assets.cast_lineup_image) && (
                <section>
                  <SectionHeader badge="00" title="风格样张与全员身高合照" subtitle="锚定全片画风与角色体型比例（单集与多集均适用）" />
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {assets.style_anchor_image && (
                      <div className="rounded-2xl bg-[#131722] border border-slate-800 p-3 space-y-2">
                        <div className="text-xs font-semibold text-indigo-300">🎨 全局风格确认样张</div>
                        <div className="h-52 rounded-xl bg-[#090b10] flex items-center justify-center overflow-hidden">
                          <img src={fileUrl(wid, assets.style_anchor_image)} alt="style anchor" className="w-full h-full object-contain" />
                        </div>
                      </div>
                    )}
                    <div className="rounded-2xl bg-[#131722] border border-slate-800 p-3 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <div className="text-xs font-semibold text-indigo-300">👥 全员身高与画风定妆合照（cast_lineup）</div>
                        <button
                          type="button"
                          onClick={() => openRegenFor({
                            targetType: 'cast_image',
                            targetId: 'cast_lineup',
                            targetLabel: '全员身高比例群像定妆图',
                            currentPrompt: sb.style_anchor?.description || sb.style || '',
                            currentProvider: 'agent_image',
                            providerOptions: IMAGE_PROVIDER_LABELS,
                          })}
                          className="px-2 py-0.5 rounded bg-indigo-600/20 hover:bg-indigo-600/40 text-indigo-300 border border-indigo-500/30 text-[11px] cursor-pointer"
                        >
                          {assets.cast_lineup_image ? '🔄 重绘合照' : '🎨 生成群像合照'}
                        </button>
                      </div>
                      <div className="h-52 rounded-xl bg-[#090b10] flex items-center justify-center overflow-hidden">
                        {assets.cast_lineup_image ? (
                          <img src={fileUrl(wid, assets.cast_lineup_image)} alt="cast lineup" className="w-full h-full object-contain" />
                        ) : (
                          <span className="text-xs text-slate-500 px-4 text-center">待生成全员同框比例图（多人同框镜头建议生成，锁定身高差与画风统一）</span>
                        )}
                      </div>
                    </div>
                  </div>
                </section>
              )}

              {(sb.cast || []).length > 0 && (
                <section>
                  <SectionHeader badge="01" title="角色多角度定妆与定音" subtitle="支持主锁脸图 + 多角度三视图 / 精装设定总卡切换，以及换装/形态变体预览" />
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                    {sb.cast.map((c, cIdx) => {
                      const hasVoice = Boolean(assets.cast_voices[c.id]);
                      const hasSheet = Boolean(assets.cast_sheets?.[c.id]);
                      const sheetModeLabel = c.sheet_mode === 'deluxe' ? '精装多角度设定卡' : c.sheet_mode === 'multi_angle_3' ? '多角度无字参考图组' : '标准三视图';
                      const extraRefs = (c.extra_image_paths || []).filter(Boolean);
                      const activeView = castViewTab[c.id] || (hasSheet ? 'sheet' : 'clean');
                      const shownImg = activeView === 'sheet' && hasSheet
                        ? assets.cast_sheets[c.id]
                        : activeView.startsWith('extra:')
                          ? extraRefs[Number(activeView.slice(6))] || assets.cast_images[c.id]
                          : assets.cast_images[c.id];
                      const vp = c.voice_provider || 'bootstrap_first';
                      const variations = c.variations || [];
                      return (
                        <div key={c.id} id={`cast-${c.id}`} className="rounded-2xl bg-[#131722] border border-slate-800 p-3.5 space-y-2.5 flex flex-col justify-between">
                          <div className="space-y-2.5">
                            <div className="h-56 rounded-xl bg-[#090b10] relative flex items-center justify-center overflow-hidden">
                              {shownImg ? (
                                <a href={fileUrl(wid, shownImg)} target="_blank" rel="noreferrer" className="w-full h-full flex items-center justify-center">
                                  <img src={fileUrl(wid, shownImg)} alt={c.name} className="w-full h-full object-contain" />
                                </a>
                              ) : (
                                <span className="text-xs text-slate-600 px-3 text-center">
                                  {activeView === 'sheet'
                                    ? `待生成${sheetModeLabel}（正面 / 侧面 / 背面 + 细节）`
                                    : `待生成定妆照（${labelOf(IMAGE_PROVIDER_LABELS, c.image_provider)}）`}
                                </span>
                              )}
                              <div className="absolute top-1.5 left-1.5 px-2 py-0.5 rounded bg-black/75 border border-slate-700 text-[10px] text-cyan-300">
                                {sheetModeLabel}
                              </div>
                              <div className="absolute top-1.5 right-1.5 inline-flex rounded-lg bg-black/80 border border-slate-700 p-0.5 text-[10px]">
                                <button
                                  type="button"
                                  onClick={() => setCastViewTab((p) => ({ ...p, [c.id]: 'sheet' }))}
                                  className={`px-1.5 py-0.5 rounded cursor-pointer ${activeView === 'sheet' ? 'bg-indigo-600 text-white' : 'text-slate-300'}`}
                                >
                                  多角度卡{hasSheet ? '' : ' (未出)'}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setCastViewTab((p) => ({ ...p, [c.id]: 'clean' }))}
                                  className={`px-1.5 py-0.5 rounded cursor-pointer ${activeView === 'clean' ? 'bg-indigo-600 text-white' : 'text-slate-300'}`}
                                >
                                  锁脸主图
                                </button>
                              </div>
                            </div>
                            <div className="flex items-center justify-between gap-2 flex-wrap">
                              <div className="font-semibold text-sm text-white">{c.name}</div>
                              <div className="flex items-center gap-1">
                                <button
                                  type="button"
                                  onClick={() => openRegenFor({
                                    targetType: 'cast_image',
                                    targetId: `${c.id}_sheet`,
                                    targetLabel: `多角度设定卡 · ${c.name}（${sheetModeLabel}）`,
                                    currentPrompt: c.description_zh || c.description || '',
                                    currentProvider: c.image_provider || 'agent_image',
                                    providerOptions: IMAGE_PROVIDER_LABELS,
                                  })}
                                  className="px-2 py-0.5 rounded bg-cyan-600/20 hover:bg-cyan-600/40 text-cyan-200 border border-cyan-500/35 text-[11px] cursor-pointer"
                                >
                                  🎨 {hasSheet ? '重绘多角度' : '生成多角度'}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => openRegenFor({
                                    targetType: 'cast_image',
                                    targetId: c.id,
                                    targetLabel: `锁脸主图 · ${c.name}`,
                                    currentPrompt: c.description_zh || c.description || '',
                                    currentProvider: c.image_provider || 'agent_image',
                                    providerOptions: IMAGE_PROVIDER_LABELS,
                                  })}
                                  className="px-2 py-0.5 rounded bg-indigo-600/20 hover:bg-indigo-600/40 text-indigo-300 border border-indigo-500/30 text-[11px] cursor-pointer"
                                >
                                  🔄 重绘主图
                                </button>
                              </div>
                            </div>
                            <p className="text-xs text-slate-400 line-clamp-2">{c.description_zh || c.description || c.appearance || '暂无外貌描述'}</p>

                            {extraRefs.length > 0 && (
                              <div className="rounded-xl bg-slate-900/60 border border-indigo-500/25 p-2 space-y-1.5">
                                <div className="flex items-center justify-between text-[11px]">
                                  <span className="text-indigo-300 font-medium">📐 多角度参考图组（共 {1 + extraRefs.length} 张 · 全部送入 H3）</span>
                                </div>
                                <div className="grid grid-cols-3 gap-1.5">
                                  {assets.cast_images[c.id] && (
                                    <button
                                      type="button"
                                      onClick={() => setCastViewTab((p) => ({ ...p, [c.id]: 'clean' }))}
                                      className={`rounded-lg bg-[#090b10] border p-1 space-y-1 cursor-pointer transition ${activeView === 'clean' ? 'border-indigo-400 ring-1 ring-indigo-400/60' : 'border-slate-800 hover:border-slate-600'}`}
                                      title="点击在大图预览主图"
                                    >
                                      <div className="h-16 flex items-center justify-center overflow-hidden rounded">
                                        <img src={fileUrl(wid, assets.cast_images[c.id])} alt={`${c.name} 主图`} className="w-full h-full object-contain" />
                                      </div>
                                      <div className="text-[10px] text-slate-300 text-center truncate">主图 #1</div>
                                    </button>
                                  )}
                                  {extraRefs.map((relPath, eIdx) => {
                                    const tabKey = `extra:${eIdx}`;
                                    return (
                                      <button
                                        key={relPath}
                                        type="button"
                                        onClick={() => setCastViewTab((p) => ({ ...p, [c.id]: tabKey }))}
                                        className={`rounded-lg bg-[#090b10] border p-1 space-y-1 cursor-pointer transition ${activeView === tabKey ? 'border-indigo-400 ring-1 ring-indigo-400/60' : 'border-slate-800 hover:border-slate-600'}`}
                                        title={`点击在大图预览 ${relPath}`}
                                      >
                                        <div className="h-16 flex items-center justify-center overflow-hidden rounded">
                                          <img src={fileUrl(wid, relPath)} alt={`${c.name} 角度 ${eIdx + 2}`} className="w-full h-full object-contain" />
                                        </div>
                                        <div className="text-[10px] text-slate-300 text-center truncate">角度 #{eIdx + 2}</div>
                                      </button>
                                    );
                                  })}
                                </div>
                              </div>
                            )}

                            {variations.length > 0 && (
                              <div className="rounded-xl bg-slate-900/60 border border-slate-800 p-2 space-y-1.5">
                                <div className="text-[11px] text-slate-400 font-medium">👗 造型/角度变体（{variations.length}）</div>
                                <div className="grid grid-cols-2 gap-1.5">
                                  {variations.map((v) => {
                                    const vImg = assets.cast_variation_images?.[`${c.id}:${v.id}`] || v.image_path;
                                    return (
                                      <div key={v.id} className="rounded-lg bg-[#090b10] border border-slate-800 p-1.5 space-y-1">
                                        <div className="h-16 flex items-center justify-center overflow-hidden rounded">
                                          {vImg ? (
                                            <img src={fileUrl(wid, vImg)} alt={v.label || v.id} className="w-full h-full object-contain" />
                                          ) : (
                                            <span className="text-[10px] text-slate-600">待生成</span>
                                          )}
                                        </div>
                                        <div className="text-[10px] text-slate-300 truncate">{v.label || v.id}</div>
                                      </div>
                                    );
                                  })}
                                </div>
                              </div>
                            )}
                          </div>

                          {/* Always-visible Voice Locking Sub-card */}
                          <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-2.5 space-y-2 text-xs">
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-sky-300 font-medium">🎙 角色定音</span>
                              <StatusPill status={hasVoice ? 'done' : (st?.voices?.[c.id]?.status || 'pending')} />
                            </div>
                            <select
                              value={vp}
                              onChange={(e) => quickSwitchCastVoice(cIdx, e.target.value)}
                              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2 py-1 text-[11px] text-slate-200"
                            >
                              {Object.entries(VOICE_PROVIDER_LABELS).map(([k, v]) => (
                                <option key={k} value={k}>{v}</option>
                              ))}
                            </select>
                            {c.voice_prompt && (
                              <div className="text-[11px] text-slate-400">音色要求：{c.voice_prompt}</div>
                            )}
                            {hasVoice ? (
                              <audio controls className="w-full h-8" src={fileUrl(wid, assets.cast_voices[c.id])} />
                            ) : (
                              <div className="text-[11px] text-slate-500">
                                {vp === 'bootstrap_first'
                                  ? '此阶段无需预先录音，将在云端开机阶段 2 自动棚录并拉回试听。'
                                  : vp === 'none'
                                    ? '已设为不锁定音色（由视频模型按镜头自由发挥）。'
                                    : `待按「${labelOf(VOICE_PROVIDER_LABELS, vp)}」方案生成并导入。`}
                              </div>
                            )}
                            <button
                              type="button"
                              onClick={() => openRegenFor({
                                targetType: 'cast_voice',
                                targetId: c.id,
                                targetLabel: `角色定音 · ${c.name}`,
                                currentPrompt: c.voice_prompt || '',
                                currentProvider: vp,
                                providerOptions: VOICE_PROVIDER_LABELS,
                              })}
                              className="w-full py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-[11px] text-amber-300 border border-slate-700 cursor-pointer"
                            >
                              🔄 重新生成 / 修订此角色声音
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </section>
              )}

              {((sb.scenes || []).length > 0 || (sb.props || []).length > 0) && (
                <section>
                  <SectionHeader badge="1B" title="场景空景与关键道具审图" subtitle="无人空景与剧情核心物件" />
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                    {(sb.scenes || []).map((sc) => (
                      <div key={sc.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-3 space-y-2 text-xs">
                        <div className="h-40 rounded-xl bg-[#090b10] flex items-center justify-center overflow-hidden">
                          {assets.scene_images?.[sc.id] ? (
                            <img src={fileUrl(wid, assets.scene_images[sc.id])} alt={sc.name} className="w-full h-full object-contain" />
                          ) : (
                            <span className="text-slate-600">待生成无人空景</span>
                          )}
                        </div>
                        <div className="flex items-center justify-between gap-2">
                          <strong className="text-white">🏞️ {sc.name}</strong>
                          <span className="text-slate-400">{sc.time_of_day || '上午'}</span>
                        </div>
                      </div>
                    ))}
                    {(sb.props || []).map((pr) => (
                      <div key={pr.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-3 space-y-2 text-xs">
                        <div className="h-40 rounded-xl bg-[#090b10] flex items-center justify-center overflow-hidden">
                          {assets.prop_images?.[pr.id] ? (
                            <img src={fileUrl(wid, assets.prop_images[pr.id])} alt={pr.name} className="w-full h-full object-contain" />
                          ) : (
                            <span className="text-slate-600">待生成道具设定图</span>
                          )}
                        </div>
                        <strong className="text-white block">🔑 {pr.name}</strong>
                      </div>
                    ))}
                  </div>
                </section>
              )}

              {/* [02] BGM Pre-flight Status */}
              <section id="bgm-section">
                <SectionHeader badge="02" tone="emerald" title="背景音乐定调" subtitle="查看 BGM 预生成或云端渲染状态" />
                {sb.audio?.mode === 'source_audio' ? (
                  <div className="rounded-xl bg-[#131722] border border-slate-800 p-4 text-xs text-slate-300">
                    当前为「保留参考片原音轨」模式，此阶段无需额外生成 BGM（后期将自动混入原片背景音乐与模型音效）。
                  </div>
                ) : (sb.bgm_segments || []).length === 0 ? (
                  <div className="rounded-xl bg-[#131722] border border-slate-800 p-4 text-xs text-slate-400">
                    无配乐（此阶段无 BGM 生成，成片仅保留视频原生配音与环境音效）。
                  </div>
                ) : (
                  <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                    {sb.bgm_segments.map((b) => {
                      const ready = Boolean(assets.bgm_files[b.id]);
                      return (
                        <div key={b.id} className="rounded-xl bg-[#131722] border border-slate-800 p-3.5 space-y-2 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <strong className="text-slate-100">🎵 {b.id}</strong>
                            <span className="text-[11px] text-emerald-300">{labelOf(BGM_PROVIDER_LABELS, b.provider)}</span>
                          </div>
                          {b.description && <div className="text-slate-400">{b.description}</div>}
                          {ready ? (
                            <audio controls className="w-full h-8" src={fileUrl(wid, assets.bgm_files[b.id])} />
                          ) : b.provider === 'colab_acestep' ? (
                            <div className="text-[11px] text-amber-300/90 bg-amber-950/30 border border-amber-500/20 rounded-lg px-2.5 py-1.5">
                              此阶段无需生成 BGM：将在云端生成视频开机阶段（阶段 1）并行自动生成并拉回试听。
                            </div>
                          ) : (
                            <div className="text-[11px] text-slate-500">待在开机前准备音频文件。</div>
                          )}
                          <button
                            type="button"
                            onClick={() => openRegenFor({
                              targetType: 'bgm',
                              targetId: b.id,
                              targetLabel: `背景音乐 · ${b.id}`,
                              currentPrompt: b.description || '',
                              currentProvider: b.provider || 'colab_acestep',
                              providerOptions: BGM_PROVIDER_LABELS,
                            })}
                            className="w-full py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-[11px] text-amber-300 border border-slate-700 cursor-pointer"
                          >
                            🔄 重新生成 / 修订此段 BGM
                          </button>
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>

              {/* [03] Shot Keyframes & Audio Guide */}
              <section>
                <SectionHeader
                  badge="03"
                  title="逐镜关键帧与音频驱动"
                  subtitle="审阅首帧、可选尾帧锁与 MV 切片"
                  actions={
                    (sb.audio?.mode === 'source_audio' || assets.has_source_audio || shots.some((s) => s.audio_guide || (s.audio_guide_mode && s.audio_guide_mode !== 'none'))) && (
                      <>
                        <button
                          type="button"
                          title="只切分已开启音频驱动的镜头，未开启的空镜会跳过"
                          onClick={() => triggerSliceAudioGuides(false)}
                          className="px-3 py-1 rounded-lg bg-fuchsia-600/25 hover:bg-fuchsia-600/45 text-fuchsia-200 border border-fuchsia-500/40 text-xs cursor-pointer"
                        >
                          ✂️ 仅拆分已开启的镜头
                        </button>
                        <button
                          type="button"
                          title="自动为全片所有分镜开启音频驱动并切分 24kHz WAV"
                          onClick={() => triggerSliceAudioGuides(true)}
                          className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs cursor-pointer"
                        >
                          ⚡ 全部开启并拆分
                        </button>
                      </>
                    )
                  }
                />
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {shots.map((s, sIdx) => {
                    const nextShot = shots[sIdx + 1];
                    const endMode = s.keyframe_end_mode || (s.keyframe_end ? 'ai_generate' : 'none');
                    const hasEndSlot = s.h3_mode === 'fl2va' || endMode !== 'none' || Boolean(s.keyframe_end) || Boolean(assets.shot_keyframes_end?.[s.id]);
                    const isBridgedNext = Boolean(
                      nextShot && (
                        endMode === 'next_start' ||
                        (s.keyframe_end && (s.keyframe_end === nextShot.keyframe_start || s.keyframe_end.includes(`/${nextShot.id}/`)))
                      )
                    );
                    const endImgPath = assets.shot_keyframes_end?.[s.id] || (isBridgedNext ? assets.shot_keyframes?.[nextShot?.id] : '');
                    const continuityTag = s.h3_mode === 'motion_extend' || s.keyframe_start_mode === 'prev_tail'
                      ? '接力上一镜真实尾帧'
                      : isBridgedNext
                        ? `首尾帧 · 桥接 ${nextShot.id} 首帧`
                        : hasEndSlot
                          ? '独立首尾帧（AI 生成 / 指定 2 张图）'
                          : null;
                    return (
                      <div key={s.id} id={`shot-card-${s.id}`} className="rounded-2xl bg-[#131722] border border-slate-800 p-3.5 space-y-2.5">
                        <div className="flex items-center justify-between text-sm gap-2">
                          <span className="font-semibold text-white truncate">
                            {s.id} · {s.title}{s.representative ? ' ⭐' : ''}
                          </span>
                          <div className="flex items-center gap-2 shrink-0">
                            <span className="text-xs text-slate-400">{s.duration_sec}秒 · {labelOf(H3_MODE_LABELS, s.h3_mode || 'ref2va')}</span>
                            <button
                              type="button"
                              onClick={() => openRegenFor({
                                targetType: 'keyframe',
                                targetId: s.id,
                                targetLabel: `关键帧 · ${s.id} (${s.title || ''})`,
                                currentPrompt: s.prompt || '',
                                currentProvider: s.image_provider || 'agent_image',
                                providerOptions: IMAGE_PROVIDER_LABELS,
                              })}
                              className="px-2 py-0.5 rounded-md bg-indigo-600/20 hover:bg-indigo-600/40 text-indigo-300 border border-indigo-500/30 text-[11px] cursor-pointer"
                            >
                              🔄 重新生成关键帧
                            </button>
                          </div>
                        </div>
                        {continuityTag && (
                          <div className="text-[11px]">
                            <span className="px-2 py-0.5 rounded-full bg-indigo-600/20 text-indigo-300 border border-indigo-500/30">
                              {continuityTag}
                            </span>
                          </div>
                        )}
                        {(assets.shot_audio_guides?.[s.id] || (s.audio_guide_mode && s.audio_guide_mode !== 'none')) && (
                          <div className="rounded-xl bg-fuchsia-950/20 border border-fuchsia-500/30 p-2.5 space-y-1.5 text-xs">
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-fuchsia-200 font-medium">
                                🎤 {labelOf(AUDIO_GUIDE_MODE_LABELS, s.audio_guide_mode || 'local_file')}
                              </span>
                              <span className="text-[10px] text-slate-400">
                                {assets.shot_audio_guides?.[s.id] ? '已就绪 · 开机直喂 H3 对口型' : '待点上方「拆分」按钮'}
                              </span>
                            </div>
                            {assets.shot_audio_guides?.[s.id] && (
                              <audio
                                controls
                                className="w-full h-8"
                                src={`/api/works/${encodeURIComponent(wid)}/shot-audio-guide/${encodeURIComponent(s.id)}`}
                              />
                            )}
                          </div>
                        )}
                        <div className={`grid gap-2 ${hasEndSlot ? 'grid-cols-2' : 'grid-cols-1'}`}>
                          <div className="h-60 rounded-xl bg-[#090b10] relative flex items-center justify-center overflow-hidden">
                            {assets.shot_keyframes[s.id] ? (
                              <img src={fileUrl(wid, assets.shot_keyframes[s.id])} alt={s.id} className="w-full h-full object-contain" />
                            ) : (
                              <span className="text-xs text-slate-500 px-3 text-center">
                                {s.h3_mode === 'motion_extend'
                                  ? '动态接力模式（渲染时自动抽上一镜真实尾帧作首帧，无需预画）'
                                  : s.h3_mode === 'video_drive'
                                    ? '视频锁动作模式（无需预画首帧）'
                                    : '待生成首帧'}
                              </span>
                            )}
                            {hasEndSlot && <span className="absolute top-1.5 left-1.5 px-1.5 py-0.5 rounded bg-black/75 text-[10px] text-slate-200">首帧</span>}
                          </div>
                          {hasEndSlot && (
                            <div className="h-60 rounded-xl bg-[#090b10] relative flex items-center justify-center overflow-hidden border border-indigo-500/25">
                              {endImgPath ? (
                                <img src={fileUrl(wid, endImgPath)} alt={`${s.id} end`} className="w-full h-full object-contain" />
                              ) : (
                                <span className="text-xs text-slate-500 px-3 text-center">
                                  {isBridgedNext ? `待 ${nextShot.id} 首帧生成后自动桥接` : '待生成独立尾帧'}
                                </span>
                              )}
                              <span className="absolute top-1.5 left-1.5 px-1.5 py-0.5 rounded bg-indigo-600/85 text-[10px] text-white">
                                {isBridgedNext ? `🔒 自动同步 ${nextShot.id} 首帧（不可单独修改）` : '尾帧锁'}
                              </span>
                            </div>
                          )}
                        </div>
                        <div className="text-xs text-slate-400">台词：{s.dialogue || '（无）'}</div>
                      </div>
                    );
                  })}
                </div>
              </section>
            </div>
          )}

          {/* TAB 3: LIVE PROGRESS */}
          {activeTab === 'progress' && (
            <div className="space-y-6">
              {/* Pre-flight Render Plan & Estimated CU Card */}
              {(() => {
                const pendingCnt = Math.max(0, shots.length - doneCnt);
                const endLockCnt = shots.filter((s) => s.keyframe_end || (s.keyframe_end_mode && s.keyframe_end_mode !== 'none')).length;
                const audioGuideCnt = shots.filter((s) => s.audio_guide || (s.audio_guide_mode && s.audio_guide_mode !== 'none')).length;
                const videoDriveCnt = shots.filter((s) => s.h3_mode === 'video_drive').length;
                const localCodeCnt = shots.filter((s) => ['hyperframes', 'remotion', 'blender_3d', 'local_clip', 'image_kenburns'].includes(s.video_provider) || (s.overlays || []).length > 0).length;
                const needsLocalTts = sb.audio?.mode === 'local_tts' || (sb.cast || []).some((c) => c.voice_provider === 'local_tts');
                const estMin = Math.max(0, Math.round(pendingCnt * 2.2));
                const estCu = (pendingCnt * 0.16).toFixed(2);
                return (
                  <div className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-3">
                    <div className="flex items-center justify-between text-sm flex-wrap gap-2">
                      <span>当前阶段：<strong className="text-indigo-400">{labelOf(PHASE_LABELS, st?.phase || 'draft')}</strong></span>
                      <div className="flex items-center gap-2 flex-wrap">
                        <span>{doneCnt} / {shots.length} 镜 ({pct}%)</span>
                        {needsLocalTts && (
                          <button
                            type="button"
                            onClick={triggerGenerateTts}
                            className="px-3 py-1 rounded-lg bg-emerald-600/30 hover:bg-emerald-600/50 text-emerald-100 border border-emerald-500/40 text-xs font-medium cursor-pointer"
                          >
                            🎙️ 一键生成系统 TTS 配音并校准时长
                          </button>
                        )}
                        {localCodeCnt > 0 && (
                          <button
                            type="button"
                            onClick={triggerLocalCodeRender}
                            className="px-3 py-1 rounded-lg bg-sky-600/30 hover:bg-sky-600/50 text-sky-100 border border-sky-500/40 text-xs font-medium cursor-pointer"
                          >
                            💻 本地 0 算力渲染代码/标注镜头 ({localCodeCnt})
                          </button>
                        )}
                        {doneCnt > 0 && (
                          <button
                            type="button"
                            onClick={() => setViewMode('timeline')}
                            className="px-3 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium cursor-pointer"
                          >
                            ▶ 切到多轨时间轴连续串播
                          </button>
                        )}
                      </div>
                    </div>
                    <div className="h-2.5 rounded-full bg-slate-800 overflow-hidden">
                      <div className="h-full bg-gradient-to-r from-indigo-500 to-sky-400 transition-all" style={{ width: `${pct}%` }} />
                    </div>
                    <div className="flex items-center justify-between gap-2 flex-wrap text-xs text-slate-300 pt-1 border-t border-slate-800/80">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-slate-400">本轮排产摘要：</span>
                        <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700">待渲染 {pendingCnt} 镜</span>
                        {endLockCnt > 0 && <span className="px-2 py-0.5 rounded bg-indigo-950/60 border border-indigo-500/35 text-indigo-200">首尾帧锁 {endLockCnt} 镜</span>}
                        {audioGuideCnt > 0 && <span className="px-2 py-0.5 rounded bg-fuchsia-950/60 border border-fuchsia-500/35 text-fuchsia-200">🎤 音频驱动 {audioGuideCnt} 镜</span>}
                        {videoDriveCnt > 0 && <span className="px-2 py-0.5 rounded bg-violet-950/60 border border-violet-500/35 text-violet-200">视频锁动作 {videoDriveCnt} 镜</span>}
                      </div>
                      <div className="text-slate-400">
                        {pendingCnt > 0 ? `L4 预估剩余耗时 ~${estMin} 分钟 · 约 ${estCu} CU` : '全片分镜已渲染完成'}
                      </div>
                    </div>
                  </div>
                );
              })()}

              {(detail.tasks || []).length > 0 && (
                <section className="rounded-2xl bg-[#131722] border border-cyan-500/30 p-4 space-y-3">
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <div className="text-sm font-semibold text-cyan-200 flex items-center gap-2 flex-wrap">
                      <span>🤝 本作品子 Agent 白模协作工单</span>
                      <span className="text-[11px] font-normal px-2 py-0.5 rounded-full bg-cyan-950/70 border border-cyan-500/35 text-cyan-300">
                        共 {(detail.tasks || []).length} 单 · 门铃实时同步
                      </span>
                    </div>
                  </div>
                  <div className="space-y-2.5">
                    {(detail.tasks || []).map((t) => {
                      const statusMeta = {
                        open: { label: '待认领', cls: 'bg-slate-800 text-slate-200 border-slate-600' },
                        in_progress: { label: '执行中', cls: 'bg-sky-950/70 text-sky-200 border-sky-500/40' },
                        in_review: { label: '待验收', cls: 'bg-amber-950/70 text-amber-200 border-amber-500/45' },
                        changes_requested: { label: '打回修改', cls: 'bg-rose-950/70 text-rose-200 border-rose-500/45' },
                        approved: { label: '已验收', cls: 'bg-emerald-950/70 text-emerald-200 border-emerald-500/45' },
                      }[t.status] || { label: t.status, cls: 'bg-slate-800 text-slate-300 border-slate-700' };
                      return (
                        <div key={t.id} className="rounded-xl bg-[#0d111a] border border-slate-800 p-3 space-y-2">
                          <div className="flex items-center justify-between gap-2 flex-wrap">
                            <div className="flex items-center gap-2 flex-wrap text-xs">
                              <span className={`px-2 py-0.5 rounded-full border font-medium ${statusMeta.cls}`}>{statusMeta.label}</span>
                              <span className="font-mono text-cyan-300">{t.kind}</span>
                              {t.shot_id && <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-200 font-mono">{t.shot_id}</span>}
                              <strong className="text-slate-100">{t.title}</strong>
                              <span className="text-slate-400">第 {t.round || 1} 轮</span>
                              {t.assignee && <span className="text-slate-400">· 执行者：<span className="text-slate-200">{t.assignee}</span></span>}
                            </div>
                            {t.status === 'in_review' && (
                              <div className="flex items-center gap-1.5">
                                <button
                                  type="button"
                                  onClick={() => reviewAgentTask(t.id, 'approve')}
                                  className="px-2.5 py-1 rounded-lg bg-emerald-600/30 hover:bg-emerald-600/50 text-emerald-100 border border-emerald-500/40 text-xs cursor-pointer"
                                >
                                  ✅ 验收通过
                                </button>
                                <button
                                  type="button"
                                  onClick={() => { setRejectingTaskId(t.id); setRejectFeedback(''); }}
                                  className="px-2.5 py-1 rounded-lg bg-rose-600/25 hover:bg-rose-600/45 text-rose-100 border border-rose-500/40 text-xs cursor-pointer"
                                >
                                  🔁 打回修改
                                </button>
                              </div>
                            )}
                          </div>
                          {rejectingTaskId === t.id && (
                            <div className="rounded-lg bg-rose-950/35 border border-rose-500/40 p-2.5 flex items-center gap-2 flex-wrap">
                              <input
                                value={rejectFeedback}
                                onChange={(e) => setRejectFeedback(e.target.value)}
                                placeholder="填写具体打回意见（提交后瞬间按响子 Agent 门铃返工）…"
                                className="flex-1 min-w-[200px] bg-slate-950 border border-rose-500/40 rounded-lg px-2.5 py-1.5 text-xs text-slate-100"
                              />
                              <button
                                type="button"
                                onClick={() => reviewAgentTask(t.id, 'request_changes', rejectFeedback)}
                                className="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-xs font-medium cursor-pointer"
                              >
                                确认打回并按铃
                              </button>
                              <button
                                type="button"
                                onClick={() => { setRejectingTaskId(''); setRejectFeedback(''); }}
                                className="px-2.5 py-1.5 rounded-lg bg-slate-800 text-slate-300 text-xs cursor-pointer"
                              >
                                取消
                              </button>
                            </div>
                          )}
                          {t.brief && <div className="text-xs text-slate-400">{t.brief}</div>}
                          {t.latest_summary && (
                            <div className="text-xs text-slate-200 bg-slate-900/70 border border-slate-800 rounded-lg px-2.5 py-1.5">
                              <span className="text-slate-400">最新上报：</span>{t.latest_summary}
                            </div>
                          )}
                          {t.latest_feedback && (
                            <div className="text-xs text-rose-200 bg-rose-950/35 border border-rose-500/30 rounded-lg px-2.5 py-1.5">
                              <span className="text-rose-300">最新修改意见：</span>{t.latest_feedback}
                            </div>
                          )}
                          {(t.artifacts || []).length > 0 && (
                            <div className="flex items-center gap-2 flex-wrap text-xs">
                              <span className="text-slate-400">产出物：</span>
                              {t.artifacts.map((art, i) => {
                                const isRel = art && !art.startsWith('/') && !/^[A-Za-z]:[\\/]/.test(art);
                                const href = isRel ? `/api/works/${encodeURIComponent(wid)}/files/${art.replace(/\\/g, '/')}` : null;
                                return href ? (
                                  <a
                                    key={`${t.id}-art-${i}`}
                                    href={href}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="px-2 py-0.5 rounded bg-indigo-950/60 border border-indigo-500/35 text-indigo-200 hover:bg-indigo-900/70 font-mono"
                                  >
                                    📎 {art}
                                  </a>
                                ) : (
                                  <span key={`${t.id}-art-${i}`} className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300 font-mono">
                                    📎 {art}
                                  </span>
                                );
                              })}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </section>
              )}

              {(sb.bgm_segments || []).length > 0 && (
                <section>
                  <SectionHeader badge="01" tone="emerald" title="背景音乐实时试听" subtitle="BGM 生成进度与试听" />
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                    {sb.bgm_segments.map((b) => (
                      <div key={b.id} className="rounded-xl bg-[#131722] border border-slate-800 p-3 space-y-2">
                        <div className="flex items-center justify-between text-xs">
                          <strong className="text-slate-100">{b.id}</strong>
                          <StatusPill status={st?.bgm?.[b.id]?.status || (assets.bgm_files[b.id] ? 'done' : 'pending')} />
                        </div>
                        <div className="text-[11px] text-slate-400">{(b.mood || []).join(', ')} {b.description}</div>
                        {assets.bgm_files[b.id] && <audio controls className="w-full h-8" src={fileUrl(wid, assets.bgm_files[b.id])} />}
                        <button
                          type="button"
                          onClick={() => openRegenFor({
                            targetType: 'bgm',
                            targetId: b.id,
                            targetLabel: `背景音乐 · ${b.id}`,
                            currentPrompt: b.description || '',
                            currentProvider: b.provider || 'colab_acestep',
                            providerOptions: BGM_PROVIDER_LABELS,
                          })}
                          className="w-full py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-[11px] text-amber-300 border border-slate-700 cursor-pointer"
                        >
                          🔄 重新生成 BGM
                        </button>
                  </div>
                ))}
              </div>
            </section>
          )}

          {(sb.audio?.vocal_remix?.enabled || st?.vocal_remix || assets.cover_song) && (
            <section>
              <SectionHeader
                badge="🎤"
                tone="amber"
                title="原曲改词翻唱实时试听与热机确认（Gate 3.2）"
                subtitle="先在热机阶段听清翻唱成品与新干声，确认满意后再开跑分镜视频（支持标重唱或局部 Repaint）"
              />
              <div className="rounded-2xl bg-[#131722] border border-amber-500/35 p-4 space-y-3 text-xs">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div className="flex items-center gap-2 flex-wrap">
                    <strong className="text-sm text-white">ACE-Step 1.5 改词翻唱产物</strong>
                    <StatusPill status={st?.vocal_remix?.status || (assets.cover_song ? 'done' : 'pending')} />
                    {st?.vocal_remix?.seed && <span className="font-mono text-[11px] text-slate-400">seed={st.vocal_remix.seed}</span>}
                    {st?.vocal_remix?.elapsed_sec && <span className="text-[11px] text-emerald-300">耗时 {st.vocal_remix.elapsed_sec}s</span>}
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => resetItem('vocal_remix', 'cover')}
                      className="px-2.5 py-1 rounded-lg bg-amber-600/25 hover:bg-amber-600/45 text-amber-200 border border-amber-500/40 cursor-pointer"
                    >
                      🔁 标重唱（换种子）
                    </button>
                    <button
                      type="button"
                      onClick={() => openRegenFor({
                        targetType: 'bgm',
                        targetId: 'vocal_remix',
                        targetLabel: '原曲改词翻唱 · 改词 / 局部 Repaint',
                        currentPrompt: sb.audio?.vocal_remix?.lyrics || '',
                        currentProvider: sb.audio?.vocal_remix?.provider || 'colab_acemusic_flash_orig_inst',
                        providerOptions: {
                          colab_acemusic_flash_orig_inst: '🏆 S级 · Flash 干声 + RoFormer 满血原伴奏（拍点对齐 + 满血混音 · 推荐）',
                          colab_soulx_singer_cover: '🎤 方案 1 · SoulX-Singer 纯干声改词换声（克隆原唱/角色音色 + 原伴奏）',
                          colab_acemusic_flash_cover: '🎸 方案 3 · ACE-Music-V1-Flash 48kHz 整曲重编直出',
                          colab_acemusic_flash_song: '✨ 模式 3 · ACE-Music-V1-Flash 从零自造原创歌曲',
                          local_file: '📁 外部翻唱音频',
                        },
                      })}
                      className="px-2.5 py-1 rounded-lg bg-indigo-600/30 hover:bg-indigo-600/50 text-indigo-200 border border-indigo-500/40 cursor-pointer"
                    >
                      ✏️ 提改词 / 局部 Repaint 修订
                    </button>
                  </div>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  <div className="rounded-xl bg-slate-950/75 border border-slate-800 p-3 space-y-1.5">
                    <div className="text-[11px] text-slate-400 font-medium">📀 原曲对照</div>
                    {assets.original_song ? (
                      <audio controls className="w-full h-8" src={fileUrl(wid, assets.original_song)} />
                    ) : (
                      <div className="text-[11px] text-slate-500">{sb.audio?.vocal_remix?.source_song_path || '未上传原曲'}</div>
                    )}
                  </div>
                  <div className="rounded-xl bg-amber-950/20 border border-amber-500/35 p-3 space-y-1.5">
                    <div className="text-[11px] text-amber-300 font-medium">🎵 改词翻唱成品（cover_song.wav）</div>
                    {assets.cover_song ? (
                      <audio controls className="w-full h-8" src={fileUrl(wid, assets.cover_song)} />
                    ) : (
                      <div className="text-[11px] text-slate-500">等待云端 L4 ACE-Step 1.5 生成…</div>
                    )}
                  </div>
                  <div className="rounded-xl bg-cyan-950/20 border border-cyan-500/35 p-3 space-y-1.5">
                    <div className="text-[11px] text-cyan-300 font-medium">🎙️ 新纯人声干声（用于 H3 对口型）</div>
                    {assets.cover_vocals ? (
                      <audio controls className="w-full h-8" src={fileUrl(wid, assets.cover_vocals)} />
                    ) : (
                      <div className="text-[11px] text-slate-500">翻唱生成后由 L4 Demucs 自动提取</div>
                    )}
                  </div>
                </div>
              </div>
            </section>
          )}

          {(sb.cast || []).length > 0 && (
            <section>
              <SectionHeader badge="02" title="角色声纹锚点试听" subtitle="棚录锁音实时回传" />
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                {sb.cast.map((c) => (
                  <div key={c.id} className="rounded-xl bg-[#131722] border border-slate-800 p-3 space-y-2">
                    <div className="flex items-center justify-between text-xs">
                      <strong className="text-slate-100">{c.name}</strong>
                      <StatusPill status={st?.voices?.[c.id]?.status || (assets.cast_voices[c.id] ? 'done' : 'pending')} />
                    </div>
                    {assets.cast_voices[c.id] && <audio controls className="w-full h-8" src={fileUrl(wid, assets.cast_voices[c.id])} />}
                    <button
                      type="button"
                      onClick={() => openRegenFor({
                        targetType: 'cast_voice',
                        targetId: c.id,
                        targetLabel: `角色定音 · ${c.name}`,
                        currentPrompt: c.voice_prompt || '',
                        currentProvider: c.voice_provider || 'bootstrap_first',
                        providerOptions: VOICE_PROVIDER_LABELS,
                      })}
                      className="w-full py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-[11px] text-amber-300 border border-slate-700 cursor-pointer"
                    >
                      🔄 重新生成声音
                    </button>
                  </div>
                ))}
              </div>
            </section>
          )}

          <section>
            <SectionHeader badge="03" title="分镜视频实时预览" subtitle="逐镜渲染进度与单镜重抽" />
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {shots.map((s) => {
                const sst = st?.shots?.[s.id] || {};
                return (
                  <div key={s.id} id={`shot-card-${s.id}`} className="rounded-2xl bg-[#131722] border border-slate-800 p-3.5 space-y-2.5">
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <strong className="text-sm text-white truncate">{s.id} · {s.title}</strong>
                      <div className="flex items-center gap-1.5 shrink-0">
                        {sst.elapsed_sec != null && <span className="text-slate-400">{sst.elapsed_sec}s</span>}
                        <StatusPill status={sst.status || (assets.shot_videos[s.id] ? 'done' : 'pending')} />
                        <button
                          type="button"
                          onClick={() => openRegenFor({
                            targetType: 'shot_video',
                            targetId: s.id,
                            targetLabel: `分镜视频 · ${s.id} (${s.title || ''})`,
                            currentPrompt: s.prompt || '',
                            currentProvider: s.video_provider || 'colab_h3',
                            providerOptions: VIDEO_PROVIDER_LABELS,
                          })}
                          className="px-2 py-0.5 rounded-md bg-indigo-600/20 hover:bg-indigo-600/40 text-indigo-300 border border-indigo-500/30 text-[11px] cursor-pointer"
                        >
                          🔄 重新生成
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

          {detail.gpu_telemetry && (
            <GpuTelemetryChart telemetry={detail.gpu_telemetry} />
          )}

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
        </>
      )}
      </div>

      {/* RIGHT SIDEBAR: Top Director Console + GPU Monitor + Revision Rounds */}
      <RevisionSidebar
        revisions={revisions}
        reviewSession={reviewSession}
        gpuTelemetry={detail.gpu_telemetry}
        renderedShotCount={renderedShotCount}
        blueprintDirty={blueprintDirty}
        blueprintSaving={blueprintSaving}
        rawJsonMode={rawJsonMode}
        onSaveBlueprint={handleSaveDraft}
        onDiscardBlueprint={handleDiscardDraft}
        onToggleRawJson={handleToggleRawJson}
        onAddQuickNote={(comment) => addRevisionItem({
          target_type: 'general',
          target_id: 'general',
          target_label: '整片 / 通用意见',
          mode: 'ai_revise',
          comment,
          prompt: '',
          mark_pending: false,
        })}
        onUpdateItem={updateRevisionItem}
        onDeleteItem={deleteRevisionItem}
        onExtendReview={extendReview}
        onReviewAction={handleReviewAction}
        onOpenScriptRevise={() => openRegenFor({
          targetType: 'script',
          targetId: 'script',
          targetLabel: '整片剧本与总方案',
          currentPrompt: sb.logline || '',
          defaultMode: 'ai_revise',
        })}
        collapsed={rightCollapsed}
        onToggleCollapse={() => setRightCollapsed((v) => !v)}
      />

      {/* Universal Regenerate / AI Revise Prompt Modal */}
      <RegenerateModal
        config={regenModal}
        onClose={() => setRegenModal(null)}
        onConfirm={addRevisionItem}
      />

      {/* MV Audio Cut Preview & 2-Choice Alignment Modal */}
      {audioPlanModal && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setAudioPlanModal(null)}
        >
          <div
            className="w-full max-w-3xl rounded-2xl bg-[#131722] border border-slate-700 p-5 space-y-4 shadow-2xl max-h-[84vh] flex flex-col"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-white">🎼 MV 歌词句界与重拍切点分析预览</h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  BPM ≈ <strong className="text-indigo-300">{audioPlanModal.bpm}</strong> · 总长 {audioPlanModal.total_duration_sec}s · 推荐 <strong className="text-fuchsia-300">{audioPlanModal.segment_count}</strong> 段（当前已有 <strong className="text-white">{shots.length}</strong> 镜）
                </p>
              </div>
              <button
                type="button"
                onClick={() => setAudioPlanModal(null)}
                className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 cursor-pointer"
              >
                关闭
              </button>
            </div>

            <div className="overflow-y-auto space-y-1.5 flex-1 text-xs">
              {(audioPlanModal.segments || []).map((seg, i) => {
                const curShot = shots[i];
                return (
                  <div key={seg.shot_id} className="rounded-xl bg-slate-900/80 border border-slate-800 px-3 py-2 flex items-center justify-between gap-3">
                    <div className="min-w-0 space-y-0.5">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="font-mono text-indigo-300 font-semibold">{seg.shot_id}</span>
                        <span className="font-mono text-slate-300">{seg.start_sec.toFixed(2)}s – {seg.end_sec.toFixed(2)}s（{seg.duration_sec.toFixed(2)}s）</span>
                        <span className={`px-1.5 py-0.5 rounded text-[10px] ${seg.has_vocals ? 'bg-fuchsia-500/20 text-fuchsia-200' : 'bg-slate-800 text-slate-300'}`}>
                          {seg.has_vocals ? '🎤 人声段' : '🎵 纯音乐段'}
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-400 truncate">
                        识别歌词：{seg.lyrics || '（纯音乐前奏/间奏/尾奏）'}
                      </div>
                    </div>
                    <div className="text-right text-[11px] text-slate-400 shrink-0">
                      {curShot ? `原 ${curShot.id}: ${curShot.target_duration_sec || curShot.duration_sec}s` : '（新增段）'}
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3 text-[11px] text-slate-300 space-y-1">
              <div>• <strong className="text-indigo-300">方案 A（直接校准时长并切片）</strong>：不改现有分镜提示词，只把推荐时长覆盖进现有分镜并重切 WAV（适合镜数一致、仅微调毫秒时；覆盖前会自动留存历史快照）。</div>
              <div>• <strong className="text-fuchsia-300">方案 B（交给 Agent 按新切点重拆/合并）</strong>：把上述切点表和歌词提交到右侧修订队列，由 Agent 统筹合并或重拆分镜并同步对齐画面提示词（推荐在镜数不一致或已写完提示词时使用）。</div>
            </div>

            <div className="flex items-center justify-end gap-2 flex-wrap">
              <button
                type="button"
                onClick={applyAudioPlanDirect}
                className="px-3.5 py-1.5 rounded-xl bg-indigo-600/30 hover:bg-indigo-600/50 border border-indigo-500/40 text-xs font-medium text-indigo-100 cursor-pointer"
              >
                方案 A：直接校准现有分镜时长并切片
              </button>
              <button
                type="button"
                onClick={submitAudioPlanToAgent}
                className="px-4 py-1.5 rounded-xl bg-fuchsia-600 hover:bg-fuchsia-500 text-xs font-medium text-white cursor-pointer"
              >
                方案 B：生成修订意见交给 Agent 重拆/合并
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Blueprint & Prompt History Snapshot Modal (1-Click Rollback) */}
      {historyOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setHistoryOpen(false)}
        >
          <div
            className="w-full max-w-2xl rounded-2xl bg-[#131722] border border-slate-700 p-5 space-y-4 shadow-2xl max-h-[80vh] flex flex-col"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-sm font-semibold text-white">🕓 蓝图与提示词历史快照（一键回退）</h3>
                <p className="text-xs text-slate-400 mt-0.5">每次保存或应用分析前自动留存最近 20 个版本，改砸了随时秒退</p>
              </div>
              <button
                type="button"
                onClick={() => setHistoryOpen(false)}
                className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 cursor-pointer"
              >
                关闭
              </button>
            </div>
            <div className="overflow-y-auto space-y-2 flex-1">
              {historyList.length === 0 ? (
                <div className="text-xs text-slate-500 py-8 text-center">暂无历史快照（每次点击「保存全部修改」会自动留存上一版）。</div>
              ) : (
                historyList.map((snap) => (
                  <div key={snap.id} className="rounded-xl bg-slate-900/80 border border-slate-800 p-3 flex items-center justify-between gap-3 text-xs">
                    <div className="min-w-0">
                      <div className="font-mono text-indigo-300 font-semibold">{snap.id} <span className="text-slate-400 font-sans font-normal">· {snap.shot_count} 镜 · {snap.reason}</span></div>
                      <div className="text-[11px] text-slate-400 truncate mt-0.5">{new Date(snap.saved_at).toLocaleString()} · {snap.title}</div>
                    </div>
                    <button
                      type="button"
                      onClick={() => restoreSnapshot(snap.id)}
                      className="px-3 py-1 rounded-lg bg-amber-500/20 hover:bg-amber-500/35 text-amber-200 border border-amber-500/40 shrink-0 cursor-pointer"
                    >
                      回退到此版
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function RecipesView({ recipes, onSaved, showToast }) {
  const [name, setName] = useState('');
  const [title, setTitle] = useState('');
  const [desc, setDesc] = useState('');
  const [pacing, setPacing] = useState('');
  const [confirmDelete, setConfirmDelete] = useState(null);
  const [deleting, setDeleting] = useState(false);

  const handleDeleteRecipe = async () => {
    if (!confirmDelete) return;
    setDeleting(true);
    try {
      await api(`/api/recipes/${encodeURIComponent(confirmDelete.name)}`, { method: 'DELETE' });
      showToast(`已删除自定义配方「${confirmDelete.title || confirmDelete.name}」`);
      setConfirmDelete(null);
      onSaved();
    } catch (err) {
      showToast(`删除失败: ${err.message}`);
    } finally {
      setDeleting(false);
    }
  };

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
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {recipes.map((r) => {
          const defs = r.defaults || {};
          const res = defs.resolution || {};
          const ro = defs.render_options || {};
          const steps = r.pipeline_steps || [];
          const fields = r.input_fields || [];
          return (
            <div key={r.name} className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-3 text-xs">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <strong className="text-sm text-white block">{r.title}</strong>
                  <span className="text-[10px] font-mono text-slate-500">{r.name}</span>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  {r.category && <span className="text-[10px] px-2 py-0.5 rounded-full bg-indigo-950/70 border border-indigo-500/35 text-indigo-300">{r.category}</span>}
                  <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-800 text-slate-300">{r._source}</span>
                  {r._source === 'user' && (
                    <button
                      type="button"
                      onClick={() => setConfirmDelete(r)}
                      className="text-[10px] px-2 py-0.5 rounded bg-rose-950/60 hover:bg-rose-800/80 border border-rose-500/35 text-rose-300 cursor-pointer"
                    >
                      删除
                    </button>
                  )}
                </div>
              </div>
              <p className="text-slate-400 leading-relaxed">{r.description}</p>

              {/* Pre-configured Defaults */}
              <div className="flex items-center gap-1.5 flex-wrap text-[10px] font-mono">
                {res.width && <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-cyan-300">{res.width}×{res.height} @ {res.fps || 24}fps</span>}
                {ro.quality_preset && <span className="px-2 py-0.5 rounded bg-amber-950/60 border border-amber-500/35 text-amber-200">☁️ {ro.quality_preset}</span>}
                {ro.workflow_template_id && <span className="px-2 py-0.5 rounded bg-emerald-950/60 border border-emerald-500/35 text-emerald-200">🧩 {ro.workflow_template_id}</span>}
                {defs.style_template_id && defs.style_template_id !== 'none' && <span className="px-2 py-0.5 rounded bg-indigo-950/60 border border-indigo-500/35 text-indigo-200">🎨 {defs.style_template_id}</span>}
                {defs.video_provider && defs.video_provider !== 'colab_h3' && <span className="px-2 py-0.5 rounded bg-sky-950/60 border border-sky-500/35 text-sky-200">💻 {defs.video_provider}</span>}
              </div>

              {/* Pre-defined Pipeline Steps */}
              {steps.length > 0 && (
                <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-2.5 space-y-1.5">
                  <div className="text-[11px] text-indigo-300 font-medium">🛤️ 预制生产流程（共 {steps.length} 步）</div>
                  <div className="flex items-center gap-1.5 flex-wrap">
                    {steps.map((st) => (
                      <span
                        key={st.id}
                        title={st.desc}
                        className={`px-2 py-0.5 rounded-lg border text-[10px] ${
                          st.optional
                            ? 'bg-amber-950/30 border-amber-500/35 text-amber-200'
                            : 'bg-slate-900 border-slate-700 text-slate-200'
                        }`}
                      >
                        {st.label}{st.optional ? '（可选）' : ''}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {fields.length > 0 && (
                <div className="text-[11px] text-slate-400">
                  🎛️ 建作品可选参数：{fields.map((f) => f.label.split('（')[0]).join(' · ')}
                </div>
              )}

              {r.rhythm_template?.pacing && (
                <div className="bg-slate-900/80 border border-slate-800 rounded-lg p-2 text-slate-300">
                  <strong>节奏：</strong>{r.rhythm_template.pacing}
                </div>
              )}
              {(r.prompt_rules || []).length > 0 && (
                <ul className="text-slate-400 list-disc pl-4 space-y-1">
                  {r.prompt_rules.slice(0, 3).map((pr, i) => <li key={i}>{pr}</li>)}
                </ul>
              )}
            </div>
          );
        })}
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

      {confirmDelete && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4" onClick={() => !deleting && setConfirmDelete(null)}>
          <div className="w-full max-w-md rounded-2xl bg-[#131722] border border-rose-500/40 p-5 space-y-4 shadow-2xl text-xs" onClick={(e) => e.stopPropagation()}>
            <h3 className="text-base font-semibold text-white">确认删除自定义配方？</h3>
            <p className="text-slate-300 leading-relaxed">
              即将永久删除自定义配方 <strong className="text-white">「{confirmDelete.title || confirmDelete.name}」</strong>（<code className="text-rose-300">{confirmDelete.name}</code>）。已创建的作品不会受影响。
            </p>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" disabled={deleting} onClick={() => setConfirmDelete(null)} className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer">取消</button>
              <button type="button" disabled={deleting} onClick={handleDeleteRecipe} className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-medium cursor-pointer disabled:opacity-50">
                {deleting ? '删除中...' : '确认删除'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function CreateWorkView({ recipes, onCreated, showToast }) {
  const [workId, setWorkId] = useState('');
  const [title, setTitle] = useState('');
  const [recipe, setRecipe] = useState(recipes[0]?.name || 'comedy-short-drama');
  const [logline, setLogline] = useState('');
  const [style, setStyle] = useState('');
  const [useRea, setUseRea] = useState(false);
  const [reaDir, setReaDir] = useState('');
  const [sourceVideo, setSourceVideo] = useState('');
  const [remakeNotes, setRemakeNotes] = useState('');
  const [globalAssets, setGlobalAssets] = useState([]);
  const [pickedAssetIds, setPickedAssetIds] = useState([]);
  const [recipeInputs, setRecipeInputs] = useState({});

  const activeRecipeName = useRea ? 'video-drive-remake' : recipe;
  const activeRecipe = recipes.find((r) => r.name === activeRecipeName) || recipes[0] || null;

  useEffect(() => {
    const next = {};
    (activeRecipe?.input_fields || []).forEach((f) => {
      next[f.key] = f.default ?? (f.type === 'checkbox' ? false : '');
    });
    setRecipeInputs(next);
  }, [activeRecipeName, recipes.length]);

  useEffect(() => {
    api('/api/assets')
      .then((res) => setGlobalAssets(res?.assets || []))
      .catch(() => {});
  }, []);

  const toggleAssetPick = (aid) => {
    setPickedAssetIds((prev) => (prev.includes(aid) ? prev.filter((x) => x !== aid) : [...prev, aid]));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    try {
      const wid = workId.trim();
      const payload = {
        work_id: wid,
        title: title.trim(),
        recipe: activeRecipeName,
        recipe_inputs: recipeInputs,
        logline,
        style,
      };
      if (useRea && reaDir.trim()) {
        payload.rea_dir = reaDir.trim();
        if (sourceVideo.trim()) payload.source_video = sourceVideo.trim();
        if (remakeNotes.trim()) payload.remake_notes = remakeNotes.trim();
      }
      await api('/api/works', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      // Attach any selected global assets directly by asset_id (cast first so voice can bind if selected)
      const ordered = [...pickedAssetIds].sort((a, b) => {
        const ka = globalAssets.find((x) => x.id === a)?.kind === 'voice' ? 1 : 0;
        const kb = globalAssets.find((x) => x.id === b)?.kind === 'voice' ? 1 : 0;
        return ka - kb;
      });
      for (const aid of ordered) {
        try {
          await api(`/api/works/${encodeURIComponent(wid)}/attach-asset`, {
            method: 'POST',
            body: JSON.stringify({ asset_id: aid }),
          });
        } catch {
          // ignore non-fatal attach error
        }
      }
      onCreated(wid);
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
          <select value={useRea ? 'video-drive-remake' : recipe} onChange={(e) => setRecipe(e.target.value)} disabled={useRea} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm">
            {recipes.map((r) => <option key={r.name} value={r.name}>{r.title}</option>)}
          </select>
        </div>
      </div>
      <div>
        <label className="block text-xs text-slate-400 mb-1">作品标题</label>
        <input required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="例如：雪王大战瑞幸鹿 第二集" className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm" />
      </div>

      {/* Dynamic Recipe Playbook Preview & Configurable Input Fields */}
      {activeRecipe && (
        <div className="rounded-xl bg-indigo-950/25 border border-indigo-500/35 p-4 space-y-3 text-xs">
          <div className="flex items-start justify-between gap-2 flex-wrap">
            <div>
              <div className="font-semibold text-indigo-200">📋 配方方案：{activeRecipe.title}</div>
              <div className="text-[11px] text-slate-400 mt-0.5">{activeRecipe.description}</div>
            </div>
            <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-cyan-300 shrink-0">
              {activeRecipe.name}
            </span>
          </div>

          {(activeRecipe.pipeline_steps || []).length > 0 && (
            <div className="flex items-center gap-1.5 flex-wrap">
              {(activeRecipe.pipeline_steps || []).map((st) => (
                <span
                  key={st.id}
                  title={st.desc}
                  className={`px-2 py-0.5 rounded-lg border text-[10px] ${
                    st.optional
                      ? 'bg-amber-950/35 border-amber-500/35 text-amber-200'
                      : 'bg-slate-900/90 border-slate-700 text-slate-200'
                  }`}
                >
                  {st.label}{st.optional ? '（可选）' : ''}
                </span>
              ))}
            </div>
          )}

          {(activeRecipe.input_fields || []).length > 0 && (
            <div className="space-y-2.5 pt-2 border-t border-indigo-500/20">
              <div className="text-[11px] text-cyan-300 font-medium">🎛️ 配方预制参数与可选输入（创建后仍可在 Gate 1 随时修改）</div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                {(activeRecipe.input_fields || []).map((f) => {
                  const val = recipeInputs[f.key] ?? f.default ?? '';
                  if (f.type === 'checkbox') {
                    return (
                      <label key={f.key} className="md:col-span-2 flex items-center gap-2 rounded-lg bg-slate-900/80 border border-slate-700 px-3 py-2 cursor-pointer text-slate-200">
                        <input
                          type="checkbox"
                          checked={Boolean(val)}
                          onChange={(e) => setRecipeInputs((prev) => ({ ...prev, [f.key]: e.target.checked }))}
                        />
                        <span>{f.label}</span>
                      </label>
                    );
                  }
                  if (f.type === 'textarea') {
                    return (
                      <div key={f.key} className="md:col-span-2">
                        <label className="block text-slate-400 mb-1">{f.label}</label>
                        <textarea
                          rows={2}
                          value={val}
                          placeholder={f.placeholder || ''}
                          onChange={(e) => setRecipeInputs((prev) => ({ ...prev, [f.key]: e.target.value }))}
                          className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                        />
                      </div>
                    );
                  }
                  if (f.type === 'select' && Array.isArray(f.options)) {
                    return (
                      <div key={f.key}>
                        <label className="block text-slate-400 mb-1">{f.label}</label>
                        <select
                          value={val}
                          onChange={(e) => setRecipeInputs((prev) => ({ ...prev, [f.key]: e.target.value }))}
                          className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100"
                        >
                          {f.options.map((opt) => (
                            <option key={opt.value} value={opt.value}>{opt.label}</option>
                          ))}
                        </select>
                      </div>
                    );
                  }
                  return (
                    <div key={f.key}>
                      <label className="block text-slate-400 mb-1">{f.label}</label>
                      <input
                        type={f.type === 'number' ? 'number' : 'text'}
                        value={val}
                        placeholder={f.placeholder || ''}
                        onChange={(e) => setRecipeInputs((prev) => ({ ...prev, [f.key]: f.type === 'number' ? Number(e.target.value) : e.target.value }))}
                        className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100"
                      />
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Optional rea-video Remake Import Block */}
      <div className="rounded-xl bg-violet-950/25 border border-violet-500/35 p-4 space-y-3">
        <label className="flex items-center gap-2 text-xs text-violet-200 font-medium cursor-pointer">
          <input type="checkbox" checked={useRea} onChange={(e) => setUseRea(e.target.checked)} />
          <span>基于已有 rea-video 拆解目录进行仿拍 / 重制（自动留存原片对照快照，供 Agent 拉取解析）</span>
        </label>
        {useRea && (
          <div className="space-y-2.5 text-xs">
            <div>
              <label className="block text-slate-400 mb-1">rea-video 输出目录绝对路径</label>
              <input
                required={useRea}
                value={reaDir}
                onChange={(e) => setReaDir(e.target.value)}
                placeholder="例如：/path/to/rea_out/sample_fight"
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 font-mono text-slate-100"
              />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">原参考视频路径（可选）</label>
              <input
                value={sourceVideo}
                onChange={(e) => setSourceVideo(e.target.value)}
                placeholder="例如：/path/to/sample.mp4"
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 font-mono text-slate-100"
              />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">你的改编要求（Agent 通过 MCP 拉取后按此生成完整蓝图）</label>
              <textarea
                rows={2}
                value={remakeNotes}
                onChange={(e) => setRemakeNotes(e.target.value)}
                placeholder="例如：把原片主角换成蜜雪冰城雪王，兵器换成巨型冰淇淋勺，保留原片打斗节奏和 BGM"
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-slate-100"
              />
            </div>
          </div>
        )}
      </div>

      <div>
        <label className="block text-xs text-slate-400 mb-1">故事梗概 / 创意说明</label>
        <textarea rows={3} value={logline} onChange={(e) => setLogline(e.target.value)} placeholder="输入你的创意或参考视频要求，创建后让你的 AI Agent 接手展开导演级分镜…" className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm" />
      </div>

      {globalAssets.length > 0 && (
        <div className="rounded-xl bg-emerald-950/20 border border-emerald-500/30 p-3.5 space-y-2 text-xs">
          <div className="flex items-center justify-between">
            <span className="text-emerald-300 font-medium">📚 直接引用全局资产（可选，创建后自动写入 asset_id 关联）</span>
            <span className="text-[11px] text-slate-400">已选 {pickedAssetIds.length} 项</span>
          </div>
          <div className="flex items-center gap-1.5 flex-wrap max-h-32 overflow-y-auto">
            {globalAssets.map((a) => {
              const on = pickedAssetIds.includes(a.id);
              const icon = { cast: '👤', voice: '🎙️', bgm: '🎵', scene: '🏞️', prop: '🔑' }[a.kind] || '📦';
              return (
                <button
                  key={a.id}
                  type="button"
                  onClick={() => toggleAssetPick(a.id)}
                  className={`px-2.5 py-1 rounded-lg border text-[11px] cursor-pointer transition ${
                    on
                      ? 'bg-emerald-600 border-emerald-400 text-white'
                      : 'bg-slate-900 border-slate-700 text-slate-300 hover:border-emerald-500/50'
                  }`}
                >
                  {icon} {a.name}
                </button>
              );
            })}
          </div>
        </div>
      )}
      <div>
        <label className="block text-xs text-slate-400 mb-1">期望画风（可选）</label>
        <input value={style} onChange={(e) => setStyle(e.target.value)} placeholder="例如：好莱坞 IMAX 实拍 / 2D 日式热血作画 / 3D 皮克斯" className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm" />
      </div>
      <button type="submit" className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-semibold cursor-pointer">
        创建作品并进入制片台
      </button>
    </form>
  );
}

function SettingsView({ config, onSaved }) {
  const [subTab, setSubTab] = useState('storage'); // storage | tts | models
  const [st, setSt] = useState(config?.storage || {});
  const [tts, setTts] = useState(config?.tts || { provider: 'edge_tts' });
  const [modelReg, setModelReg] = useState({ categories: [], models: [] });
  const [copiedId, setCopiedId] = useState('');
  useEffect(() => {
    if (config?.storage) setSt(config.storage);
    if (config?.tts) setTts(config.tts);
  }, [config]);
  useEffect(() => {
    api('/api/models').then(setModelReg).catch(() => {});
  }, []);

  const handleSave = async (e) => {
    e.preventDefault();
    const updated = await api('/api/config', { method: 'PUT', body: JSON.stringify({ storage: st, tts }) });
    onSaved(updated);
  };

  return (
    <div className={`${subTab === 'models' ? 'max-w-5xl' : 'max-w-3xl'} mx-auto space-y-5`}>
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold text-white">系统配置</h1>
          <p className="text-xs text-slate-400 mt-1">统一管理数据目录/SQLite 数据库、TTS 语音供应方与云端模型维护清单</p>
        </div>
        <div className="inline-flex rounded-xl bg-slate-900 border border-slate-800 p-1 text-xs">
          {[
            { id: 'storage', label: '💾 存储与数据库' },
            { id: 'tts', label: '🎙️ TTS 语音供应方' },
            { id: 'models', label: `🧠 模型维护清单 (${(modelReg.models || []).length})` },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setSubTab(t.id)}
              className={`px-3 py-1.5 rounded-lg font-medium transition cursor-pointer ${
                subTab === t.id ? 'bg-indigo-600 text-white shadow' : 'text-slate-400 hover:text-slate-100'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

    <form onSubmit={handleSave} className="space-y-5">
      <div className={`rounded-2xl bg-[#131722] border border-slate-800 p-6 space-y-4 ${subTab !== 'storage' ? 'hidden' : ''}`}>
        <div>
          <h2 className="text-lg font-bold text-white">💾 存储模式与统一数据目录</h2>
          <p className="text-xs text-slate-400 mt-1">所有用户数据（作品、连续剧、自定义配方、模板媒体与 SQLite 数据库）均归拢在同一数据根目录下</p>
        </div>
        {(config?.resolved_data_root || config?.resolved_db_path) && (
          <div className="rounded-xl bg-slate-950/80 border border-slate-800 px-3.5 py-2.5 text-[11px] font-mono text-slate-300 space-y-1">
            <div>📁 数据根目录：<span className="text-cyan-300">{config.resolved_data_root}</span></div>
            <div>🗄️ SQLite 模板库：<span className="text-emerald-300">{config.resolved_db_path}</span></div>
          </div>
        )}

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
      </div>

      {/* Multi-Provider TTS Configuration Card (Used by both Studio UI & studio_generate_tts MCP!) */}
      <div className={`rounded-2xl bg-[#131722] border border-slate-800 p-6 space-y-4 ${subTab !== 'tts' ? 'hidden' : ''}`}>
        <div>
          <h2 className="text-lg font-bold text-white">🎙️ TTS 语音合成供应方配置（MCP 与工作台共用）</h2>
          <p className="text-xs text-slate-400 mt-1">
            配置后，前端一键生成配音与 Agent 调用 <code className="text-indigo-300">studio_generate_tts</code> MCP 工具时将自动使用这里的供应方
          </p>
        </div>

        <div>
          <label className="block text-xs text-slate-400 mb-1">默认 TTS 供应方</label>
          <select
            value={tts.provider || 'edge_tts'}
            onChange={(e) => setTts({ ...tts, provider: e.target.value })}
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-100"
          >
            <option value="edge_tts">Edge TTS（微软免费高音质中英文，免 Key）</option>
            <option value="google_gemini_tts">Google Gemini TTS（gemini-2.5-flash-preview-tts）</option>
            <option value="google_cloud_tts">Google Cloud Text-to-Speech（Wavenet / Neural2）</option>
            <option value="openai_compat">OpenAI 兼容接口（OpenAI / Kokoro-FastAPI / CosyVoice / Fish-Speech）</option>
            <option value="system_offline">纯离线兜底（Windows SAPI 本地语音，零网络依赖）</option>
          </select>
        </div>

        {tts.provider === 'edge_tts' && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            <div>
              <label className="block text-slate-400 mb-1">默认音色（Voice）</label>
              <input value={tts.voice || ''} onChange={(e) => setTts({ ...tts, voice: e.target.value })} placeholder="zh-CN-XiaoxiaoNeural" className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 font-mono text-slate-100" />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">语速调整（Rate）</label>
              <input value={tts.rate || '+0%'} onChange={(e) => setTts({ ...tts, rate: e.target.value })} placeholder="+0%" className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 font-mono text-slate-100" />
            </div>
          </div>
        )}

        {(tts.provider === 'google_gemini_tts' || tts.provider === 'google_cloud_tts') && (
          <div className="space-y-3 text-xs">
            <div>
              <label className="block text-slate-400 mb-1">Google API Key（也可留空读取系统环境变量 GEMINI_API_KEY / GOOGLE_API_KEY）</label>
              <input type="password" value={tts.google_api_key || ''} onChange={(e) => setTts({ ...tts, google_api_key: e.target.value })} placeholder="AIza..." className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 font-mono text-slate-100" />
            </div>
            {tts.provider === 'google_gemini_tts' ? (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-400 mb-1">Gemini TTS 模型</label>
                  <input value={tts.google_gemini_model || 'gemini-2.5-flash-preview-tts'} onChange={(e) => setTts({ ...tts, google_gemini_model: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 font-mono text-slate-100" />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">预置音色（Kore / Puck / Charon / Fenrir / Aoede…）</label>
                  <input value={tts.google_gemini_voice || 'Kore'} onChange={(e) => setTts({ ...tts, google_gemini_voice: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 font-mono text-slate-100" />
                </div>
              </div>
            ) : (
              <div>
                <label className="block text-slate-400 mb-1">Google Cloud Voice 名称</label>
                <input value={tts.google_cloud_voice || 'cmn-CN-Wavenet-A'} onChange={(e) => setTts({ ...tts, google_cloud_voice: e.target.value })} placeholder="cmn-CN-Wavenet-A" className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 font-mono text-slate-100" />
              </div>
            )}
          </div>
        )}

        {tts.provider === 'openai_compat' && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            <div className="md:col-span-2">
              <label className="block text-slate-400 mb-1">API Base URL（支持本地 Kokoro / CosyVoice / OpenAI 兼容网关）</label>
              <input value={tts.openai_base_url || ''} onChange={(e) => setTts({ ...tts, openai_base_url: e.target.value })} placeholder="https://api.openai.com/v1" className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 font-mono text-slate-100" />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">API Key（本地服务可留空）</label>
              <input type="password" value={tts.openai_api_key || ''} onChange={(e) => setTts({ ...tts, openai_api_key: e.target.value })} placeholder="sk-..." className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 font-mono text-slate-100" />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">模型名 & 音色</label>
              <div className="grid grid-cols-2 gap-2">
                <input value={tts.openai_model || 'tts-1'} onChange={(e) => setTts({ ...tts, openai_model: e.target.value })} placeholder="tts-1" className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 font-mono text-slate-100" />
                <input value={tts.openai_voice || 'alloy'} onChange={(e) => setTts({ ...tts, openai_voice: e.target.value })} placeholder="alloy" className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 font-mono text-slate-100" />
              </div>
            </div>
          </div>
        )}
      </div>

      {subTab !== 'models' && (
        <button type="submit" className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-semibold cursor-pointer">
          保存全部系统配置（存储 + TTS 供应方）
        </button>
      )}
    </form>

    {subTab === 'models' && (
      <div className="space-y-6">
        <div className="rounded-2xl bg-[#131722] border border-slate-800 p-4 text-xs text-slate-300 flex items-center justify-between gap-3 flex-wrap">
          <div>
            <strong className="text-white text-sm block mb-0.5">🧠 云端 MiniMax-H3 支持模型维护清单</strong>
            所有已登记模型均支持在工作流模板 <code className="text-cyan-300">unet_name</code> / <code className="text-cyan-300">lora_name</code> 下拉切换并在 Colab L4 自动按需下载（也支持直接粘贴任意 HuggingFace <code className="text-emerald-300">.safetensors</code> 直链）。
          </div>
          <span className="px-2.5 py-1 rounded-xl bg-slate-900 border border-slate-700 font-mono text-[11px] text-indigo-300">
            共 {(modelReg.models || []).length} 个已维护模型
          </span>
        </div>

        {(modelReg.categories || []).map((cat) => {
          const items = (modelReg.models || []).filter((m) => m.category === cat.id);
          if (items.length === 0) return null;
          return (
            <section key={cat.id} className="space-y-3">
              <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                <span>{cat.label}</span>
                <span className="text-[11px] text-slate-500 font-normal">({items.length})</span>
              </h2>
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                {items.map((m) => (
                  <div key={m.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-3 text-xs flex flex-col justify-between">
                    <div className="space-y-2.5">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <strong className="text-sm text-white block">{m.name}</strong>
                          <div className="text-[10px] text-slate-400 mt-0.5">{m.provider} · {m.size_gb} GB</div>
                        </div>
                        <span className={`text-[10px] px-2 py-0.5 rounded-full shrink-0 border ${
                          m.status === 'recommended'
                            ? 'bg-emerald-950/70 border-emerald-500/40 text-emerald-300'
                            : m.status === 'required'
                              ? 'bg-indigo-950/70 border-indigo-500/40 text-indigo-300'
                              : m.status === 'legacy'
                                ? 'bg-slate-800 border-slate-700 text-slate-400'
                                : 'bg-cyan-950/60 border-cyan-500/35 text-cyan-200'
                        }`}>
                          {m.badge}
                        </span>
                      </div>

                      <div className="rounded-lg bg-slate-950 border border-slate-800 px-2.5 py-1.5 font-mono text-[10px] text-cyan-300 break-all flex items-center justify-between gap-2">
                        <span>{m.filename}</span>
                        <button
                          type="button"
                          onClick={() => { navigator.clipboard?.writeText(m.filename); setCopiedId(m.id); setTimeout(() => setCopiedId(''), 1500); }}
                          className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 shrink-0 cursor-pointer"
                        >
                          {copiedId === m.id ? '已复制' : '复制'}
                        </button>
                      </div>

                      <p className="text-slate-300 leading-relaxed">{m.features}</p>

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <div className="rounded-xl bg-emerald-950/25 border border-emerald-500/25 p-2.5 space-y-1">
                          <div className="text-[11px] font-medium text-emerald-300">✅ 优点</div>
                          <ul className="list-disc pl-3.5 space-y-0.5 text-[11px] text-slate-300">
                            {(m.pros || []).map((p, i) => <li key={i}>{p}</li>)}
                          </ul>
                        </div>
                        <div className="rounded-xl bg-amber-950/25 border border-amber-500/25 p-2.5 space-y-1">
                          <div className="text-[11px] font-medium text-amber-300">⚠️ 缺点 / 注意</div>
                          <ul className="list-disc pl-3.5 space-y-0.5 text-[11px] text-slate-300">
                            {(m.cons || []).map((c, i) => <li key={i}>{c}</li>)}
                          </ul>
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-800/80 text-[11px] text-slate-400">
                      <span className="truncate" title={m.best_for}>🎯 适用：{m.best_for}</span>
                      {m.download_url && (
                        <a href={m.download_url} target="_blank" rel="noreferrer" className="text-indigo-400 hover:text-indigo-300 shrink-0">
                          HF 源 ↗
                        </a>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          );
        })}
      </div>
    )}
    </div>
  );
}
