import React, { useEffect, useState } from 'react';
import SectionHeader from './SectionHeader';

export default function GlobalAssetsView({ api, onOpenSeries, onOpenWork, showToast }) {
  const [data, setData] = useState({ characters: [], scenes: [], props: [] });
  const [tab, setTab] = useState('characters');
  const [query, setQuery] = useState('');

  useEffect(() => {
    api('/api/global-assets')
      .then((res) => setData(res))
      .catch((err) => showToast(`加载资产库失败：${err.message}`));
  }, []);

  const q = query.trim().toLowerCase();
  const filterItem = (it) =>
    !q ||
    (it.name || '').toLowerCase().includes(q) ||
    (it.source_title || '').toLowerCase().includes(q) ||
    (it.description || '').toLowerCase().includes(q) ||
    (it.description_zh || '').toLowerCase().includes(q);

  const chars = (data.characters || []).filter(filterItem);
  const scenes = (data.scenes || []).filter(filterItem);
  const props = (data.props || []).filter(filterItem);

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold text-white">全局共享资产库（Characters / Scenes / Props）</h1>
          <p className="text-xs text-slate-400 mt-1">
            汇总所有连续剧与单集作品中的角色定妆照、锁定声纹、无人空景场景与关键道具，方便跨剧复用与检索
          </p>
        </div>
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="搜索角色 / 场景 / 道具 / 所属作品…"
          className="w-64 bg-slate-900 border border-slate-700 rounded-xl px-3 py-1.5 text-xs text-slate-100"
        />
      </div>

      <div className="flex items-center gap-1 border-b border-slate-800">
        {[
          { id: 'characters', label: `👤 角色与声纹 (${chars.length})` },
          { id: 'scenes', label: `🏞️ 无人空景场景 (${scenes.length})` },
          { id: 'props', label: `🔑 关键道具 (${props.length})` },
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

      {tab === 'characters' && (
        <section>
          <SectionHeader badge="01" title="全站角色与锁定音色" subtitle={`共 ${chars.length} 位角色`} />
          {chars.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-800 p-12 text-center text-xs text-slate-500">暂无角色资产</div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {chars.map((c, i) => (
                <div key={`${c.source_id}-${c.id}-${i}`} className="rounded-2xl bg-[#131722] border border-slate-800 p-3.5 space-y-2.5 text-xs">
                  <div className="h-48 rounded-xl bg-[#090b10] flex items-center justify-center overflow-hidden">
                    {c.sheet_url || c.image_url ? (
                      <img src={c.sheet_url || c.image_url} alt={c.name} className="w-full h-full object-contain" />
                    ) : (
                      <span className="text-slate-600">暂无定妆照</span>
                    )}
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <strong className="text-sm text-white truncate">{c.name}</strong>
                    <button
                      type="button"
                      onClick={() => (c.source_kind === 'series' ? onOpenSeries(c.source_id) : onOpenWork(c.source_id))}
                      className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[10px] text-indigo-300 shrink-0 cursor-pointer"
                    >
                      {c.source_kind === 'series' ? '📺 ' : '🎬 '}{c.source_title}
                    </button>
                  </div>
                  <p className="text-slate-400 line-clamp-2">{c.description_zh || c.description || '—'}</p>
                  {c.voice_url && <audio controls className="w-full h-8" src={c.voice_url} />}
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {tab === 'scenes' && (
        <section>
          <SectionHeader badge="02" title="全站无人空景场景" subtitle={`共 ${scenes.length} 个场景`} />
          {scenes.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-800 p-12 text-center text-xs text-slate-500">暂无场景资产</div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 text-xs">
              {scenes.map((sc, i) => (
                <div key={`${sc.source_id}-${sc.id}-${i}`} className="rounded-2xl bg-[#131722] border border-slate-800 p-3.5 space-y-2">
                  <div className="h-40 rounded-xl bg-[#090b10] flex items-center justify-center overflow-hidden">
                    {sc.image_url ? <img src={sc.image_url} alt={sc.name} className="w-full h-full object-contain" /> : <span className="text-slate-600">暂无场景图</span>}
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <strong className="text-white">🏞️ {sc.name} ({sc.time_of_day || '上午'})</strong>
                    <button
                      type="button"
                      onClick={() => (sc.source_kind === 'series' ? onOpenSeries(sc.source_id) : onOpenWork(sc.source_id))}
                      className="text-[10px] text-indigo-300 hover:underline cursor-pointer"
                    >
                      {sc.source_title}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {tab === 'props' && (
        <section>
          <SectionHeader badge="03" title="全站关键道具" subtitle={`共 ${props.length} 件道具`} />
          {props.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-800 p-12 text-center text-xs text-slate-500">暂无道具资产</div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 text-xs">
              {props.map((pr, i) => (
                <div key={`${pr.source_id}-${pr.id}-${i}`} className="rounded-2xl bg-[#131722] border border-slate-800 p-3.5 space-y-2">
                  <div className="h-40 rounded-xl bg-[#090b10] flex items-center justify-center overflow-hidden">
                    {pr.image_url ? <img src={pr.image_url} alt={pr.name} className="w-full h-full object-contain" /> : <span className="text-slate-600">暂无道具图</span>}
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <strong className="text-white">🔑 {pr.name}</strong>
                    <button
                      type="button"
                      onClick={() => (pr.source_kind === 'series' ? onOpenSeries(pr.source_id) : onOpenWork(pr.source_id))}
                      className="text-[10px] text-indigo-300 hover:underline cursor-pointer"
                    >
                      {pr.source_title}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
