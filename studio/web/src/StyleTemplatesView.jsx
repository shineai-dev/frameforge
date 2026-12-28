import React, { useState } from 'react';
import SectionHeader from './SectionHeader';

function StyleSwatchPreview({ palette = ['#1e293b', '#4f46e5', '#06b6d4'], previewImage = '', name = '' }) {
  const c0 = palette[0] || '#1e293b';
  const c1 = palette[1] || '#4f46e5';
  const c2 = palette[2] || '#06b6d4';
  if (previewImage) {
    return (
      <div className="h-28 rounded-xl overflow-hidden bg-black relative border border-slate-800">
        <img src={previewImage} alt={name} className="w-full h-full object-cover" />
      </div>
    );
  }
  return (
    <div
      className="h-24 rounded-xl relative overflow-hidden border border-white/10 flex flex-col justify-between p-3"
      style={{ background: `linear-gradient(135deg, ${c0} 0%, ${c1} 55%, ${c2} 100%)` }}
    >
      <div className="flex items-center gap-1.5">
        {palette.slice(0, 4).map((hex, i) => (
          <span
            key={i}
            className="w-4 h-4 rounded-full border border-white/40 shadow"
            style={{ backgroundColor: hex }}
            title={hex}
          />
        ))}
      </div>
      <div className="text-[11px] font-semibold text-white drop-shadow bg-black/35 backdrop-blur-xs px-2 py-0.5 rounded-md self-start">
        {name}
      </div>
    </div>
  );
}

export default function StyleTemplatesView({
  styleTemplates = { image_styles: [], video_styles: [], quality_presets: [] },
  api,
  onReload,
  showToast,
  renderRecipesContent,
}) {
  const [subTab, setSubTab] = useState('image_styles'); // recipes | image_styles | video_styles
  const [imgCat, setImgCat] = useState('全部');
  const [vidCat, setVidCat] = useState('全部');
  const [searchText, setSearchText] = useState('');
  const [editorKind, setEditorKind] = useState(''); // '' | 'image_styles' | 'video_styles'
  const [form, setForm] = useState({});
  const [saving, setSaving] = useState(false);

  const imageStyles = styleTemplates.image_styles || [];
  const videoStyles = styleTemplates.video_styles || [];
  const qualityPresets = styleTemplates.quality_presets || [];

  const imgCats = ['全部', ...Array.from(new Set(imageStyles.map((x) => x.category || '其他')))];
  const vidCats = ['全部', ...Array.from(new Set(videoStyles.map((x) => x.category || '其他')))];

  const q = searchText.trim().toLowerCase();
  const matchQuery = (x) => !q || JSON.stringify(x).toLowerCase().includes(q);
  const filteredImg = (imgCat === '全部' ? imageStyles : imageStyles.filter((x) => (x.category || '其他') === imgCat)).filter(matchQuery);
  const filteredVid = (vidCat === '全部' ? videoStyles : videoStyles.filter((x) => (x.category || '其他') === vidCat)).filter(matchQuery);

  const openNewImageStyle = () => {
    setEditorKind('image_styles');
    setForm({
      id: `custom_img_${Date.now() % 10000}`,
      name: '',
      category: '自定义',
      palette: ['#1e293b', '#6366f1', '#22d3ee'],
      preview_image: '',
      style_anchor_zh: '',
      style_anchor_en: '',
      prompt_prefix: '',
      prompt_suffix: '',
      negative_prompt: 'text, watermark, blurry',
      recommended_for: '',
    });
  };

  const openNewVideoStyle = () => {
    setEditorKind('video_styles');
    setForm({
      id: `custom_vid_${Date.now() % 10000}`,
      name: '',
      category: '自定义',
      recommended_quality: 'balanced_cinema',
      camera_recipe: '',
      prompt_skeleton_zh: '',
      prompt_skeleton: '',
      tips: '',
    });
  };

  const saveCustom = async (e) => {
    e.preventDefault();
    if (!form.id?.trim() || !form.name?.trim()) {
      showToast('请填写模板 ID 和名称');
      return;
    }
    setSaving(true);
    try {
      await api(`/api/style-templates/${editorKind}`, {
        method: 'POST',
        body: JSON.stringify(form),
      });
      setEditorKind('');
      showToast('已保存自定义模板！');
      onReload?.();
    } catch (err) {
      showToast(`保存失败：${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  const deleteCustom = async (kind, id) => {
    try {
      await api(`/api/style-templates/${kind}/${encodeURIComponent(id)}`, { method: 'DELETE' });
      showToast('已删除自定义模板');
      onReload?.();
    } catch (err) {
      showToast(`删除失败：${err.message}`);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold text-white">模板与风格库</h1>
          <p className="text-xs text-slate-400 mt-1">
            统一管理生图画风（{imageStyles.length} 套精选内置 + 自定义）、生视频单镜拍法（{videoStyles.length} 套，严格对齐 MiniMax-H3 官方规范）、云端画质档位与全片导演配方
          </p>
        </div>
        <div className="inline-flex rounded-xl bg-slate-900 border border-slate-800 p-1 text-xs">
          {[
            { id: 'image_styles', label: `🎨 生图风格 (${imageStyles.length})` },
            { id: 'video_styles', label: `🎬 生视频与画质 (${videoStyles.length})` },
            { id: 'recipes', label: '📋 全片导演配方' },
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

      {/* SUB-TAB: IMAGE STYLE TEMPLATES */}
      {subTab === 'image_styles' && (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <div className="flex items-center gap-1.5 flex-wrap text-xs">
              {imgCats.map((cat) => (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setImgCat(cat)}
                  className={`px-3 py-1 rounded-full border cursor-pointer transition ${
                    imgCat === cat
                      ? 'bg-indigo-600 border-indigo-500 text-white'
                      : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {cat}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <input
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                placeholder="🔍 搜索画风关键词（如 胶片/动漫/水墨/赛博）…"
                className="bg-slate-900 border border-slate-700 rounded-xl px-3 py-1.5 text-xs text-slate-100 w-60"
              />
              <button
                type="button"
                onClick={openNewImageStyle}
                className="px-3.5 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium cursor-pointer"
              >
                + 新建生图风格
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {filteredImg.map((st) => (
              <div key={st.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-3 flex flex-col justify-between">
                <div className="space-y-2.5">
                  <StyleSwatchPreview palette={st.palette} previewImage={st.preview_image} name={st.name} />
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] px-2 py-0.5 rounded-full bg-slate-800 text-indigo-300">{st.category}</span>
                    <span className="text-[10px] font-mono text-slate-500">{st.id}</span>
                  </div>
                  <p className="text-xs text-slate-200 leading-relaxed">{st.style_anchor_zh || st.style_anchor_en || '自由发挥'}</p>
                  {st.style_anchor_en && (
                    <p className="text-[11px] text-slate-400 font-mono line-clamp-2">{st.style_anchor_en}</p>
                  )}
                </div>
                <div className="pt-2 border-t border-slate-800/80 flex items-center justify-between gap-2 text-[11px]">
                  <span className="text-slate-400 truncate">适用：{st.recommended_for || '通用'}</span>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => { setEditorKind('image_styles'); setForm(structuredClone(st)); }}
                      className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
                    >
                      编辑
                    </button>
                    {st.source === 'user' && (
                      <button
                        type="button"
                        onClick={() => deleteCustom('image_styles', st.id)}
                        className="px-2 py-0.5 rounded bg-rose-950/60 text-rose-300 border border-rose-500/30 cursor-pointer"
                      >
                        删
                      </button>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* SUB-TAB: VIDEO SHOT STYLES & CLOUD QUALITY PRESETS */}
      {subTab === 'video_styles' && (
        <div className="space-y-6">
          <section className="space-y-3">
            <SectionHeader badge="01" title="云端 MiniMax-H3 画质与采样预设（可全局设置或单镜覆盖）" subtitle="文戏省 CU、打戏/一镜到底开高清 er_sde + 关闭稀疏注意力" className="" />
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {qualityPresets.map((qp) => (
                <div key={qp.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-2 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <strong className="text-sm text-white">{qp.name}</strong>
                    <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-indigo-950/70 border border-indigo-500/35 text-indigo-200">
                      ~{qp.est_cu_per_shot} CU/镜
                    </span>
                  </div>
                  <p className="text-slate-400 leading-relaxed">{qp.description}</p>
                  <div className="flex items-center gap-1.5 flex-wrap pt-1 text-[11px] font-mono text-cyan-300">
                    <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700">{qp.steps} steps</span>
                    <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700">{qp.sampler_name}</span>
                    <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700">{qp.megapixels} MP</span>
                    <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700">
                      {qp.use_sparse_attn ? `稀疏 start=${qp.sparse_start_percent}` : '全密集注意力 (关稀疏)'}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section className="space-y-3">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div className="flex items-center gap-1.5 flex-wrap text-xs">
                {vidCats.map((cat) => (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => setVidCat(cat)}
                    className={`px-3 py-1 rounded-full border cursor-pointer transition ${
                      vidCat === cat
                        ? 'bg-cyan-600 border-cyan-500 text-white'
                        : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    {cat}
                  </button>
                ))}
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                <input
                  value={searchText}
                  onChange={(e) => setSearchText(e.target.value)}
                  placeholder="🔍 搜索拍法关键词（如 武打/俯拍/变身/过肩）…"
                  className="bg-slate-900 border border-slate-700 rounded-xl px-3 py-1.5 text-xs text-slate-100 w-60"
                />
                <button
                  type="button"
                  onClick={openNewVideoStyle}
                  className="px-3.5 py-1.5 rounded-xl bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-medium cursor-pointer"
                >
                  + 新建单镜拍法模板
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {filteredVid.map((vs) => (
                <div key={vs.id} className="rounded-2xl bg-[#131722] border border-slate-800 p-4 space-y-2.5 text-xs flex flex-col justify-between">
                  <div className="space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <strong className="text-sm text-white">{vs.name}</strong>
                      <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-800 text-cyan-300 shrink-0">{vs.category}</span>
                    </div>
                    <div className="text-[11px] text-indigo-300 bg-indigo-950/35 border border-indigo-500/25 rounded-lg px-2.5 py-1.5">
                      🎥 运镜公式：{vs.camera_recipe}
                    </div>
                    <p className="text-slate-300 leading-relaxed">{vs.prompt_skeleton_zh || vs.prompt_skeleton}</p>
                    {vs.tips && <p className="text-[11px] text-slate-400">💡 {vs.tips}</p>}
                  </div>
                  <div className="pt-2 border-t border-slate-800/80 flex items-center justify-between gap-2 text-[11px]">
                    <span className="text-slate-400">推荐画质：<code className="text-cyan-300">{vs.recommended_quality || 'balanced_cinema'}</code></span>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => { setEditorKind('video_styles'); setForm(structuredClone(vs)); }}
                        className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
                      >
                        编辑
                      </button>
                      {vs.source === 'user' && (
                        <button
                          type="button"
                          onClick={() => deleteCustom('video_styles', vs.id)}
                          className="px-2 py-0.5 rounded bg-rose-950/60 text-rose-300 border border-rose-500/30 cursor-pointer"
                        >
                          删
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}

      {/* SUB-TAB: FULL-FILM RECIPES */}
      {subTab === 'recipes' && renderRecipesContent?.()}

      {/* CUSTOM STYLE EDITOR MODAL */}
      {editorKind && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4" onClick={() => setEditorKind('')}>
          <form
            onSubmit={saveCustom}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-xl rounded-2xl bg-[#131722] border border-slate-700 p-5 space-y-3 text-xs max-h-[85vh] overflow-y-auto"
          >
            <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
              <h2 className="text-base font-bold text-white">
                {editorKind === 'image_styles' ? '🎨 编辑 / 新建生图风格模板' : '🎬 编辑 / 新建生视频单镜模板'}
              </h2>
              <button type="button" onClick={() => setEditorKind('')} className="px-2 py-1 rounded bg-slate-800 text-slate-300 cursor-pointer">✕</button>
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block text-slate-400 mb-1">模板 ID（英文）</label>
                <input value={form.id || ''} onChange={(e) => setForm({ ...form, id: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100" />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">显示名称</label>
                <input value={form.name || ''} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
              </div>
            </div>
            {editorKind === 'image_styles' ? (
              <>
                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <label className="block text-slate-400 mb-1">分类</label>
                    <input value={form.category || ''} onChange={(e) => setForm({ ...form, category: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">预览样张 URL（可选，留空用色卡）</label>
                    <input value={form.preview_image || ''} onChange={(e) => setForm({ ...form, preview_image: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
                  </div>
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">中文画风锚点描述</label>
                  <textarea rows={2} value={form.style_anchor_zh || ''} onChange={(e) => setForm({ ...form, style_anchor_zh: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">英文画风锚点（喂给生图/视频模型）</label>
                  <textarea rows={3} value={form.style_anchor_en || ''} onChange={(e) => setForm({ ...form, style_anchor_en: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100" />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">负向避坑词（Negative Prompt）</label>
                  <input value={form.negative_prompt || ''} onChange={(e) => setForm({ ...form, negative_prompt: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-200" />
                </div>
              </>
            ) : (
              <>
                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <label className="block text-slate-400 mb-1">分类</label>
                    <input value={form.category || ''} onChange={(e) => setForm({ ...form, category: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">推荐云端画质档位</label>
                    <select value={form.recommended_quality || 'balanced_cinema'} onChange={(e) => setForm({ ...form, recommended_quality: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100">
                      {qualityPresets.map((q) => <option key={q.id} value={q.id}>{q.name}</option>)}
                    </select>
                  </div>
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">官方运镜公式（Motion Type + Amplitude + Speed）</label>
                  <input value={form.camera_recipe || ''} onChange={(e) => setForm({ ...form, camera_recipe: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">中文拍法说明</label>
                  <textarea rows={2} value={form.prompt_skeleton_zh || ''} onChange={(e) => setForm({ ...form, prompt_skeleton_zh: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-100" />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">英文 H3 提示词骨架</label>
                  <textarea rows={3} value={form.prompt_skeleton || ''} onChange={(e) => setForm({ ...form, prompt_skeleton: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100" />
                </div>
              </>
            )}
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-800">
              <button type="button" onClick={() => setEditorKind('')} className="px-3.5 py-1.5 rounded-xl bg-slate-800 text-slate-300 cursor-pointer">取消</button>
              <button type="submit" disabled={saving} className="px-4 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-medium cursor-pointer disabled:opacity-50">
                {saving ? '保存中…' : '保存模板'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
