import React, { useEffect, useState } from 'react';

export default function CommunityTemplatesPanel({ api, showToast }) {
  const [source, setSource] = useState('all'); // all | bsai | beatapi
  const [favoritesOnly, setFavoritesOnly] = useState(false);
  const [category, setCategory] = useState('all');
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [syncingId, setSyncingId] = useState('');
  const [data, setData] = useState({ items: [], total: 0, page: 1, page_size: 24, categories: [], favorite_count: 0, sources: [] });
  const [detailItem, setDetailItem] = useState(null);

  const loadList = async (opts = {}) => {
    const s = opts.source !== undefined ? opts.source : source;
    const f = opts.favoritesOnly !== undefined ? opts.favoritesOnly : favoritesOnly;
    const c = opts.category !== undefined ? opts.category : category;
    const q = opts.query !== undefined ? opts.query : query;
    const p = opts.page !== undefined ? opts.page : page;
    setLoading(true);
    try {
      const qs = new URLSearchParams({
        source: s,
        category: c,
        q: q.trim(),
        favorites_only: f ? '1' : '0',
        page: String(p),
        page_size: '24',
      });
      const res = await api(`/api/community-templates?${qs.toString()}`);
      setData(res);
    } catch (err) {
      showToast(`加载社区模板失败：${err.message}`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadList();
  }, [source, favoritesOnly, category, page]);

  const handleSync = async (sid, gitPull = false) => {
    setSyncingId(sid);
    try {
      const res = await api(`/api/template-sources/${encodeURIComponent(sid)}/sync`, {
        method: 'POST',
        body: JSON.stringify({ git_pull: gitPull, force: false }),
      });
      if (res.skipped) {
        showToast(`${sid} 已是最新（Commit ${res.last_commit_short || '-'}，共 ${res.total_count} 条，无需重复导入）`);
      } else {
        showToast(`✅ ${sid} 同步完成：Commit ${res.last_commit_short} · 新增 ${res.added} / 更新 ${res.updated}（共 ${res.total_count} 条）`);
      }
      await loadList({ page: 1 });
    } catch (err) {
      showToast(`同步失败：${err.message}`);
    } finally {
      setSyncingId('');
    }
  };

  const toggleFavorite = async (item) => {
    const nextFav = !item.is_favorite;
    try {
      const res = await api('/api/community-templates/favorite', {
        method: 'POST',
        body: JSON.stringify({ source_id: item.source_id, template_id: item.template_id, favorite: nextFav }),
      });
      setData((prev) => ({
        ...prev,
        favorite_count: res.favorite_count,
        items: prev.items.map((it) =>
          it.source_id === item.source_id && it.template_id === item.template_id ? { ...it, is_favorite: nextFav } : it
        ),
      }));
      if (detailItem && detailItem.id === item.id) {
        setDetailItem({ ...detailItem, is_favorite: nextFav });
      }
      showToast(nextFav ? `⭐ 已收藏「${item.name}」（现已对 MCP 可用）` : `已取消收藏「${item.name}」（已从 MCP 列表移出）`);
    } catch (err) {
      showToast(`操作失败：${err.message}`);
    }
  };

  const totalPages = Math.max(1, Math.ceil((data.total || 0) / (data.page_size || 24)));

  return (
    <div className="space-y-4">
      {/* Sources & Commit Management Bar */}
      <div className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-3">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div>
            <div className="text-sm font-semibold text-white">📦 模板库来源管理（Commit 断点追踪 · 增量同步）</div>
            <p className="text-[11px] text-slate-400 mt-0.5">
              外部仓库模板默认<strong className="text-amber-300">不对 MCP 暴露</strong>以防上下文爆炸；点卡片右上角 <strong className="text-amber-300">⭐ 收藏</strong>（仅存引用关系）后即自动进入 MCP 可用白名单！
            </p>
          </div>
          <div className="text-xs px-2.5 py-1 rounded-xl bg-amber-950/50 border border-amber-500/35 text-amber-200 font-medium">
            ⭐ 已收藏（MCP 可用）：{data.favorite_count || 0} 条
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          {(data.sources || []).map((s) => (
            <div key={s.source_id} className="rounded-xl bg-slate-950/80 border border-slate-800 p-3 flex flex-col justify-between gap-2">
              <div className="space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <strong className="text-white truncate">{s.name}</strong>
                  <span className={`text-[10px] px-2 py-0.5 rounded-full shrink-0 ${
                    s.source_id === 'builtin'
                      ? 'bg-emerald-950/70 text-emerald-300 border border-emerald-500/35'
                      : s.status === 'synced'
                        ? 'bg-indigo-950/70 text-indigo-300 border border-indigo-500/35'
                        : 'bg-slate-800 text-slate-400'
                  }`}>
                    {s.source_id === 'builtin' ? '自带 · 默认启用' : s.status === 'synced' ? `已导入 ${s.total_count} 条` : '未同步'}
                  </span>
                </div>
                <p className="text-[11px] text-slate-400 line-clamp-2">{s.description}</p>
                {s.source_id !== 'builtin' && (
                  <div className="text-[10px] font-mono text-slate-400 space-y-0.5 pt-1">
                    <div>
                      导入 Commit：<span className="text-cyan-300">{s.last_commit_short || '未导入'}</span>
                      {s.has_new_commit && <span className="ml-1.5 text-amber-300">（本地有新提交 {s.head_commit_short}）</span>}
                    </div>
                    {s.last_commit_msg && <div className="truncate text-slate-500" title={s.last_commit_msg}>日志：{s.last_commit_msg}</div>}
                    <div>已收藏：<span className="text-amber-300">{s.favorite_count || 0}</span> 条</div>
                  </div>
                )}
              </div>
              {s.source_id !== 'builtin' && (
                <div className="flex items-center gap-1.5 pt-1">
                  <button
                    type="button"
                    disabled={syncingId === s.source_id}
                    onClick={() => handleSync(s.source_id, false)}
                    className="flex-1 px-2.5 py-1.5 rounded-lg bg-indigo-600/80 hover:bg-indigo-500 text-white text-[11px] font-medium cursor-pointer disabled:opacity-50"
                  >
                    {syncingId === s.source_id ? '同步中…' : '🔄 增量导入'}
                  </button>
                  <button
                    type="button"
                    disabled={syncingId === s.source_id}
                    onClick={() => handleSync(s.source_id, true)}
                    className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px] cursor-pointer disabled:opacity-50"
                    title="先 git pull 拉取远端新提交再增量导入"
                  >
                    ⬇️ Pull+同步
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Filter & Search Bar */}
      <div className="flex items-center justify-between gap-2 flex-wrap text-xs">
        <div className="flex items-center gap-1.5 flex-wrap">
          {[
            { id: 'all', label: '全部外部仓库' },
            { id: 'bsai', label: 'BSAI (750+)' },
            { id: 'beatapi', label: 'BeatAPI (550+)' },
          ].map((btn) => (
            <button
              key={btn.id}
              type="button"
              onClick={() => { setSource(btn.id); setCategory('all'); setPage(1); }}
              className={`px-3 py-1.5 rounded-full border cursor-pointer ${
                source === btn.id && !favoritesOnly
                  ? 'bg-indigo-600 border-indigo-500 text-white font-medium'
                  : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
              }`}
            >
              {btn.label}
            </button>
          ))}
          <button
            type="button"
            onClick={() => { setFavoritesOnly((v) => !v); setPage(1); }}
            className={`px-3 py-1.5 rounded-full border cursor-pointer ${
              favoritesOnly
                ? 'bg-amber-600 border-amber-500 text-white font-medium'
                : 'bg-slate-900 border-slate-800 text-amber-300 hover:border-amber-500/50'
            }`}
          >
            ⭐ 仅看已收藏 ({data.favorite_count || 0})
          </button>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <select
            value={category}
            onChange={(e) => { setCategory(e.target.value); setPage(1); }}
            className="bg-slate-900 border border-slate-700 rounded-xl px-2.5 py-1.5 text-slate-200"
          >
            <option value="all">全部分类（{data.categories?.length || 0}）</option>
            {(data.categories || []).map((c) => (
              <option key={c.id} value={c.id}>{c.label} ({c.count})</option>
            ))}
          </select>
          <form
            onSubmit={(e) => { e.preventDefault(); setPage(1); loadList({ page: 1 }); }}
            className="flex items-center gap-1.5"
          >
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="搜关键词：武打 / 特效 / 变装 / anime…"
              className="w-56 bg-slate-900 border border-slate-700 rounded-xl px-3 py-1.5 text-slate-100"
            />
            <button type="submit" className="px-3 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white cursor-pointer">
              搜索
            </button>
          </form>
        </div>
      </div>

      {/* Results Grid */}
      {loading ? (
        <div className="text-center py-12 text-xs text-slate-400">正在加载社区模板库…</div>
      ) : (data.items || []).length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-800 p-12 text-center text-xs text-slate-400">
          {favoritesOnly
            ? '暂无已收藏的社区模板。取消勾选「仅看已收藏」，在社区库里点 ⭐ 收藏后即可供 MCP 调用！'
            : '暂无匹配条目（若刚接入，请点击上方对应仓库的「🔄 增量导入」）。'}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {(data.items || []).map((it) => (
            <div
              key={it.id}
              className={`rounded-2xl bg-[#131722] border p-3.5 space-y-2.5 flex flex-col justify-between text-xs ${
                it.is_favorite ? 'border-amber-500/60 shadow-lg shadow-amber-950/20' : 'border-slate-800'
              }`}
            >
              <div className="space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-semibold text-sm text-white truncate" title={it.name}>{it.name}</div>
                    <div className="text-[10px] font-mono text-slate-500 truncate">{it.id}</div>
                  </div>
                  <button
                    type="button"
                    onClick={() => toggleFavorite(it)}
                    className={`px-2 py-1 rounded-lg border text-[11px] shrink-0 cursor-pointer transition ${
                      it.is_favorite
                        ? 'bg-amber-500/20 border-amber-400/60 text-amber-200 font-medium'
                        : 'bg-slate-900 border-slate-700 text-slate-400 hover:text-amber-200 hover:border-amber-500/40'
                    }`}
                    title={it.is_favorite ? '取消收藏（从 MCP 移除）' : '收藏到 MCP 白名单（纯引用）'}
                  >
                    {it.is_favorite ? '⭐ 已收藏' : '☆ 收藏'}
                  </button>
                </div>

                {(it.video_url || it.preview_url) && (
                  <div className="w-full aspect-video rounded-xl overflow-hidden bg-black border border-slate-800 flex items-center justify-center">
                    {it.video_url ? (
                      <video
                        src={it.video_url}
                        poster={it.preview_url || undefined}
                        controls
                        preload="none"
                        className="w-full h-full object-contain"
                      />
                    ) : (
                      <img src={it.preview_url} alt={it.name} loading="lazy" className="w-full h-full object-contain" />
                    )}
                  </div>
                )}

                <div className="flex items-center gap-1.5 flex-wrap text-[10px]">
                  <span className="px-2 py-0.5 rounded-full bg-slate-800 text-cyan-300">{it.source_id.toUpperCase()}</span>
                  <span className="px-2 py-0.5 rounded-full bg-indigo-950/70 text-indigo-200">{it.category_label}</span>
                  {it.mode && <span className="px-2 py-0.5 rounded-full bg-slate-900 border border-slate-700 text-slate-300">{it.mode}</span>}
                  {it.duration && <span className="px-2 py-0.5 rounded-full bg-slate-900 text-slate-400">{it.duration}</span>}
                </div>

                <p className="text-slate-400 line-clamp-2 leading-relaxed">{it.description_zh || it.description_en || it.prompt}</p>
              </div>

              <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-800/80">
                <span className="text-[10px] font-mono text-emerald-300 truncate" title="推荐联动工作流">
                  🧩 {it.recommended_workflow_id}
                </span>
                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => setDetailItem(it)}
                    className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px] cursor-pointer"
                  >
                    查看提示词
                  </button>
                  <button
                    type="button"
                    onClick={() => { navigator.clipboard?.writeText(it.prompt || ''); showToast('已复制英文提示词'); }}
                    className="px-2.5 py-1 rounded-lg bg-indigo-600/80 hover:bg-indigo-500 text-white text-[11px] cursor-pointer"
                  >
                    复制
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex items-center justify-center gap-3 pt-2 text-xs">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 disabled:opacity-40 cursor-pointer"
          >
            上一页
          </button>
          <span className="text-slate-400">第 {page} / {totalPages} 页（共 {data.total} 条）</span>
          <button
            type="button"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 disabled:opacity-40 cursor-pointer"
          >
            下一页
          </button>
        </div>
      )}

      {/* Full Prompt Modal */}
      {detailItem && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4" onClick={() => setDetailItem(null)}>
          <div className="w-full max-w-3xl max-h-[85vh] overflow-y-auto rounded-2xl bg-[#131722] border border-slate-700 p-5 space-y-3 shadow-2xl text-xs" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="text-base font-semibold text-white">{detailItem.name}</h3>
                <div className="text-[11px] font-mono text-slate-400">{detailItem.id} · 推荐工作流：{detailItem.recommended_workflow_id}</div>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => toggleFavorite(detailItem)}
                  className={`px-3 py-1.5 rounded-xl border cursor-pointer ${
                    detailItem.is_favorite ? 'bg-amber-500/20 border-amber-400 text-amber-200' : 'bg-slate-800 border-slate-700 text-slate-300'
                  }`}
                >
                  {detailItem.is_favorite ? '⭐ 已收藏（MCP 可用）' : '☆ 收藏到 MCP'}
                </button>
                <button type="button" onClick={() => setDetailItem(null)} className="px-3 py-1.5 rounded-xl bg-slate-800 text-slate-300 cursor-pointer">
                  关闭
                </button>
              </div>
            </div>
            {detailItem.prompt_zh && (
              <div className="rounded-xl bg-slate-950 border border-slate-800 p-3 space-y-1">
                <div className="text-[11px] text-cyan-300 font-medium">中文提示词</div>
                <pre className="whitespace-pre-wrap text-slate-200 font-sans leading-relaxed">{detailItem.prompt_zh}</pre>
              </div>
            )}
            <div className="rounded-xl bg-slate-950 border border-slate-800 p-3 space-y-1">
              <div className="flex items-center justify-between">
                <span className="text-[11px] text-indigo-300 font-medium">完整英文 H3 Prompt</span>
                <button
                  type="button"
                  onClick={() => { navigator.clipboard?.writeText(detailItem.prompt || ''); showToast('已复制完整提示词'); }}
                  className="px-2 py-0.5 rounded bg-indigo-600 text-white text-[10px] cursor-pointer"
                >
                  一键复制
                </button>
              </div>
              <pre className="whitespace-pre-wrap text-slate-200 font-mono leading-relaxed">{detailItem.prompt}</pre>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
