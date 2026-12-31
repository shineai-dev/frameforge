import React, { useState } from 'react';

const PHASE_LABELS = {
  queued: '排队初始化',
  bgm: 'Stage 1 · BGM/翻唱',
  voices: 'Stage 2 · 角色定音',
  shots: 'Stage 3 · 分镜视频推理',
  enhancing: 'Stage 3+ · 1080p超分/RIFE补帧',
  done: '已完成',
};

function fmtDur(sec) {
  const s = Math.max(0, Math.round(Number(sec) || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  if (h > 0) return `${h}h ${m}m ${r}s`;
  if (m > 0) return `${m}m ${r}s`;
  return `${r}s`;
}

export default function GpuTelemetryChart({ telemetry }) {
  const [hoverIdx, setHoverIdx] = useState(null);

  if (!telemetry || !Array.isArray(telemetry.points) || telemetry.points.length === 0) {
    return (
      <div className="rounded-2xl bg-[#131722] border border-slate-800 p-4 text-xs text-slate-400">
        <div className="flex items-center justify-between gap-2 mb-1">
          <span className="font-semibold text-slate-200">📊 云端 GPU 与显存利用率监控</span>
          <span className="text-[11px] text-slate-500">5s 采样 · 暂无数据</span>
        </div>
        <p className="text-[11px] text-slate-500">
          启动云端渲染后将每 5 秒记录一次 GPU 算力利用率与显存占用曲线，帮助你直观排查空转或 CPU 瓶颈环节。
        </p>
      </div>
    );
  }

  const pts = telemetry.points;
  const maxT = Math.max(1, pts[pts.length - 1]?.t_sec || telemetry.duration_sec || 1);
  const W = 760;
  const H = 190;
  const padL = 38;
  const padR = 14;
  const padT = 14;
  const padB = 26;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const xOf = (t) => padL + (t / maxT) * plotW;
  const yOf = (pct) => padT + (1 - Math.max(0, Math.min(100, pct)) / 100) * plotH;

  const gpuPath = pts
    .map((p, i) => `${i === 0 ? 'M' : 'L'}${xOf(p.t_sec).toFixed(1)},${yOf(p.gpu_util).toFixed(1)}`)
    .join(' ');
  const vramPath = pts
    .map((p, i) => `${i === 0 ? 'M' : 'L'}${xOf(p.t_sec).toFixed(1)},${yOf(p.vram_pct).toFixed(1)}`)
    .join(' ');
  const gpuArea = `${gpuPath} L${xOf(pts[pts.length - 1].t_sec).toFixed(1)},${(padT + plotH).toFixed(1)} L${xOf(pts[0].t_sec).toFixed(1)},${(padT + plotH).toFixed(1)} Z`;

  const hov = hoverIdx !== null && pts[hoverIdx] ? pts[hoverIdx] : null;
  const vramTotGb = telemetry.vram_total_mb ? (telemetry.vram_total_mb / 1024).toFixed(1) : '—';
  const avgVramGb = (telemetry.avg_vram_mb / 1024).toFixed(1);
  const peakVramGb = (telemetry.peak_vram_mb / 1024).toFixed(1);

  return (
    <div className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-sm font-semibold text-white">📊 云端 GPU 与显存利用率监控</span>
          <span className="px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 text-[11px]">
            {telemetry.sample_count} 采样点 · 总时长 {fmtDur(telemetry.duration_sec)}
          </span>
        </div>
        <div className="flex items-center gap-3 text-[11px]">
          <span className="flex items-center gap-1 text-sky-300">
            <span className="inline-block w-2.5 h-0.5 bg-sky-400 rounded" /> GPU 算力 (%)
          </span>
          <span className="flex items-center gap-1 text-violet-300">
            <span className="inline-block w-2.5 h-0.5 bg-violet-400 rounded" /> 显存占用 (%)
          </span>
        </div>
      </div>

      {/* KPI Row */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
        <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-2.5">
          <div className="text-[11px] text-slate-400">平均 GPU 利用率</div>
          <div className={`text-lg font-bold mt-0.5 ${telemetry.avg_gpu_util >= 70 ? 'text-emerald-300' : telemetry.avg_gpu_util >= 40 ? 'text-amber-300' : 'text-rose-400'}`}>
            {telemetry.avg_gpu_util}%
          </div>
          <div className="text-[10px] text-slate-500">峰值 {telemetry.max_gpu_util}%</div>
        </div>
        <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-2.5">
          <div className="text-[11px] text-slate-400">平均 / 峰值显存</div>
          <div className="text-lg font-bold text-violet-300 mt-0.5">
            {avgVramGb} / {peakVramGb} GB
          </div>
          <div className="text-[10px] text-slate-500">总显存 {vramTotGb} GB（均占 {telemetry.avg_vram_pct}%）</div>
        </div>
        <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-2.5">
          <div className="text-[11px] text-slate-400">GPU 空转（&lt;10%）</div>
          <div className={`text-lg font-bold mt-0.5 ${telemetry.idle_pct >= 30 ? 'text-rose-400' : telemetry.idle_pct >= 15 ? 'text-amber-300' : 'text-emerald-300'}`}>
            {telemetry.idle_pct}%
          </div>
          <div className="text-[10px] text-slate-500">约 {fmtDur(telemetry.idle_sec)} 空闲</div>
        </div>
        <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-2.5">
          <div className="text-[11px] text-slate-400">阶段数 / 采样间隔</div>
          <div className="text-lg font-bold text-sky-300 mt-0.5">{(telemetry.by_stage || []).length} 阶段</div>
          <div className="text-[10px] text-slate-500">每 5 秒 nvidia-smi 采集</div>
        </div>
      </div>

      {/* Native SVG Dual-Line Chart */}
      <div className="relative rounded-xl bg-slate-950/80 border border-slate-800/80 p-2 overflow-x-auto">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="w-full h-44 select-none"
          onMouseLeave={() => setHoverIdx(null)}
          onMouseMove={(e) => {
            const rect = e.currentTarget.getBoundingClientRect();
            const relX = ((e.clientX - rect.left) / rect.width) * W;
            const frac = Math.max(0, Math.min(1, (relX - padL) / plotW));
            const targetT = frac * maxT;
            let best = 0;
            let bestDist = Infinity;
            for (let i = 0; i < pts.length; i += 1) {
              const d = Math.abs(pts[i].t_sec - targetT);
              if (d < bestDist) {
                bestDist = d;
                best = i;
              }
            }
            setHoverIdx(best);
          }}
        >
          {/* Horizontal grid lines */}
          {[0, 25, 50, 75, 100].map((v) => (
            <g key={v}>
              <line x1={padL} y1={yOf(v)} x2={W - padR} y2={yOf(v)} stroke="#1e293b" strokeDasharray={v === 0 ? '' : '3 3'} />
              <text x={padL - 6} y={yOf(v) + 3} textAnchor="end" fontSize="9" fill="#64748b">
                {v}%
              </text>
            </g>
          ))}
          {/* X axis labels */}
          {[0, 0.25, 0.5, 0.75, 1].map((f) => {
            const t = maxT * f;
            return (
              <text key={f} x={xOf(t)} y={H - 6} textAnchor="middle" fontSize="9" fill="#64748b">
                {fmtDur(t)}
              </text>
            );
          })}

          {/* Idle warning band (<10%) */}
          <rect x={padL} y={yOf(10)} width={plotW} height={yOf(0) - yOf(10)} fill="rgba(244,63,94,0.06)" />

          {/* GPU area + line */}
          <path d={gpuArea} fill="rgba(56,189,248,0.12)" />
          <path d={gpuPath} fill="none" stroke="#38bdf8" strokeWidth="1.8" strokeLinejoin="round" />

          {/* VRAM line */}
          <path d={vramPath} fill="none" stroke="#a78bfa" strokeWidth="1.6" strokeDasharray="4 2" strokeLinejoin="round" />

          {/* Hover cursor */}
          {hov && (
            <g>
              <line x1={xOf(hov.t_sec)} y1={padT} x2={xOf(hov.t_sec)} y2={padT + plotH} stroke="#94a3b8" strokeDasharray="2 2" />
              <circle cx={xOf(hov.t_sec)} cy={yOf(hov.gpu_util)} r="3.5" fill="#38bdf8" stroke="#0f172a" strokeWidth="1.5" />
              <circle cx={xOf(hov.t_sec)} cy={yOf(hov.vram_pct)} r="3.5" fill="#a78bfa" stroke="#0f172a" strokeWidth="1.5" />
            </g>
          )}
        </svg>

        {hov && (
          <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-[11px] text-slate-200">
            <span>⏱️ {fmtDur(hov.t_sec)}</span>
            <span className="text-sky-300">GPU: <strong>{hov.gpu_util}%</strong></span>
            <span className="text-violet-300">
              显存: <strong>{(hov.vram_used_mb / 1024).toFixed(1)} GB ({hov.vram_pct}%)</strong>
            </span>
            <span className="text-slate-400">
              阶段: {PHASE_LABELS[hov.phase] || hov.phase || '—'}{hov.active_item ? ` · ${hov.active_item}` : ''}
            </span>
          </div>
        )}
      </div>

      {/* Per-Stage Breakdown Table */}
      {(telemetry.by_stage || []).length > 0 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2 text-[11px]">
          {telemetry.by_stage.map((st) => (
            <div key={st.phase} className="rounded-lg bg-slate-900/70 border border-slate-800 px-2.5 py-2 flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="text-slate-200 font-medium truncate">{PHASE_LABELS[st.phase] || st.phase}</div>
                <div className="text-[10px] text-slate-500">
                  耗时 {fmtDur(st.duration_sec)} · 均显存 {(st.avg_vram_mb / 1024).toFixed(1)} GB
                </div>
              </div>
              <div className="text-right shrink-0">
                <div className={`font-bold ${st.avg_gpu_util >= 70 ? 'text-emerald-300' : st.avg_gpu_util >= 35 ? 'text-amber-300' : 'text-rose-400'}`}>
                  GPU {st.avg_gpu_util}%
                </div>
                <div className="text-[10px] text-slate-500">空转 {st.idle_pct}%</div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
