import { useState, useMemo } from 'react';
import {
  Camera,
  Check,
  Clock,
  Image as ImageIcon,
  Maximize2,
  Moon,
  Settings,
  Shuffle,
  Sparkles,
  Sun,
} from 'lucide-react';
import { resolveScenarioBackdrop, resolveTimeOfDayPhase, TIME_OF_DAY_GRADES } from '../../theme/backgrounds';
import {
  AUTO_SCENARIO_WALLPAPER_ID,
  FOCAL_OBJECT_CLASS,
  IPHONE_DEFAULT_WALLPAPER_ID,
  SCENARIO_PHONE_WALLPAPERS,
  extractNpcPhotoWallpapers,
  extractSessionSceneWallpapers,
  getBuiltinWallpaperEntry,
} from './phoneWallpapers';

const PhoneSettingsApp = ({
  displayTime,
  session,
  mediaGallery = [],
  phonePrefs,
  setPhonePref,
  setSessionPhoneWallpaper,
  clockFormat,
  setClockFormat,
  activeWallpaper,
  onShuffleCarousel,
  t,
}) => {
  const [wpTab, setWpTab] = useState('builtin'); // 'builtin' | 'npc' | 'scenes'

  const sessionId = session?.id != null ? String(session.id) : null;
  const activeOverride = sessionId ? phonePrefs?.sessionWallpapers?.[sessionId] : null;
  const matchedScenarioId = resolveScenarioBackdrop(session);

  const npcWallpapers = useMemo(
    () => extractNpcPhotoWallpapers(mediaGallery, { includeIntimate: true }),
    [mediaGallery]
  );
  const sceneWallpapers = useMemo(
    () => extractSessionSceneWallpapers(session),
    [session]
  );
  const allCustomPoolItems = useMemo(
    () => [
      getBuiltinWallpaperEntry(IPHONE_DEFAULT_WALLPAPER_ID),
      ...SCENARIO_PHONE_WALLPAPERS.map((w) => getBuiltinWallpaperEntry(w.id)),
      ...extractNpcPhotoWallpapers(mediaGallery, {
        includeIntimate: Boolean(phonePrefs?.includeIntimateInCarousel),
      }),
      ...sceneWallpapers,
    ],
    [mediaGallery, phonePrefs?.includeIntimateInCarousel, sceneWallpapers]
  );

  const timePhase = resolveTimeOfDayPhase(displayTime, session?.current_minute);
  const timeGrade = TIME_OF_DAY_GRADES[timePhase] || 'none';
  const dimAlpha = Math.max(0, Math.min(0.7, (phonePrefs?.wallpaperDim ?? 25) / 100));
  const focalCls = FOCAL_OBJECT_CLASS[phonePrefs?.wallpaperFocal || 'center'] || 'object-center';
  const phoneSize = phonePrefs?.phoneSize === 'compact' ? 'compact' : 'large';

  const handleSelectBuiltin = (wpId) => {
    if (sessionId && activeOverride) {
      setSessionPhoneWallpaper(sessionId, null);
    }
    setPhonePref('wallpaperId', wpId);
    if (phonePrefs?.carouselEnabled) {
      setPhonePref('carouselEnabled', false);
    }
  };

  const handleSelectSessionMedia = (entry) => {
    if (!sessionId || !entry) return;
    setSessionPhoneWallpaper(sessionId, {
      type: entry.type,
      id: entry.id,
      url: entry.url,
      label: entry.label,
    });
    if (phonePrefs?.carouselEnabled) {
      setPhonePref('carouselEnabled', false);
    }
  };

  const toggleCustomPoolId = (itemKey) => {
    const curr = Array.isArray(phonePrefs?.carouselCustomIds) ? phonePrefs.carouselCustomIds : [];
    const next = curr.includes(itemKey) ? curr.filter((k) => k !== itemKey) : [...curr, itemKey];
    setPhonePref('carouselCustomIds', next);
  };

  return (
    <div className="flex flex-col h-full min-h-0">
      {/* Unified Header */}
      <div className="flex items-center justify-between pb-2.5 shrink-0 gap-2">
        <h4 className="font-bold text-base text-gray-100 flex items-center gap-1.5">
          <Settings size={16} className="text-sky-300" aria-hidden="true" />
          <span>{t('phone.apps.settings', 'Settings')}</span>
        </h4>
        <span
          title={activeWallpaper?.label || t('phone.wallpapers.iphone_default', 'Aurora Silk')}
          className="text-[11px] font-mono text-gray-300 truncate max-w-[140px]"
        >
          {activeWallpaper?.label || t('phone.wallpapers.iphone_default', 'Aurora Silk')}
        </span>
      </div>

      <div className="overflow-y-auto custom-scrollbar pr-0.5 flex-1 min-h-0 border-t border-fantasy-border/40">
        {/* Static Mini Preview (zero duplicate blur animation) */}
        <div className="hk-phone-row py-3 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-[11px] uppercase font-bold tracking-wider text-gray-300">
              {t('phone.settings.live_preview', 'Live Preview')}
            </span>
            <span className="text-[11px] font-mono text-sky-300">
              {t('phone.settings.ratio_badge', '19.5:9')}
            </span>
          </div>

          <div className="relative h-32 rounded-2xl overflow-hidden border border-white/15 flex flex-col justify-between p-2.5 select-none">
            {activeWallpaper?.url ? (
              <img
                src={activeWallpaper.url}
                alt=""
                className={`absolute inset-0 w-full h-full object-cover ${focalCls} pointer-events-none`}
              />
            ) : (
              <div className="absolute inset-0 hk-phone-preview-aurora pointer-events-none" />
            )}

            {phonePrefs?.dynamicTimeTint && timeGrade !== 'none' && (
              <div className="absolute inset-0 pointer-events-none" style={{ backgroundImage: timeGrade }} />
            )}
            <div
              className="absolute inset-0 pointer-events-none"
              style={{ backgroundColor: `rgba(0, 0, 0, ${dimAlpha})` }}
            />

            <div className="relative z-10 flex flex-col items-center pt-0.5">
              <span
                className={`text-2xl leading-none hk-phone-home-text tabular-nums ${
                  phonePrefs?.clockStyle === 'serif'
                    ? 'font-rpg font-semibold tracking-wide'
                    : 'font-sans font-light tracking-tight'
                }`}
              >
                {displayTime}
              </span>
            </div>

            <div className="relative z-10 hk-phone-home-card rounded-xl px-2.5 py-1.5 flex items-center justify-between">
              <div className="flex items-center gap-1.5 min-w-0">
                <Sparkles size={12} className="text-sky-300 shrink-0" aria-hidden="true" />
                <span className="text-xs font-semibold text-gray-100">
                  {t('phone.settings.preview_sample', 'Wallpaper Active')}
                </span>
              </div>
              <div className="flex items-center gap-1 shrink-0">
                <span className="w-2.5 h-2.5 rounded-full bg-emerald-400" />
                <span className="w-2.5 h-2.5 rounded-full bg-pink-400" />
                <span className="w-2.5 h-2.5 rounded-full bg-violet-400" />
              </div>
            </div>
          </div>
        </div>

        {/* Display Size (both strictly 19.5:9) */}
        <div className="hk-phone-row py-3 space-y-2">
          <div className="flex items-center gap-1.5 text-xs font-bold text-gray-100">
            <Maximize2 size={13} className="text-sky-300" aria-hidden="true" />
            <span>{t('phone.settings.display_size', 'Display Size')}</span>
          </div>
          <div className="grid grid-cols-2 gap-2">
            {[
              { id: 'compact', label: t('phone.settings.size_compact', 'Compact') },
              { id: 'large', label: t('phone.settings.size_large', 'Large') },
            ].map((opt) => {
              const active = phoneSize === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setPhonePref('phoneSize', opt.id)}
                  className={`py-2 px-3 rounded-xl border text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors cursor-pointer ${
                    active
                      ? 'bg-sky-500/25 border-sky-400/55 text-sky-100'
                      : 'bg-white/[0.06] border-white/10 text-gray-300 hover:text-gray-100'
                  }`}
                >
                  {active && <Check size={12} className="text-sky-300 shrink-0" aria-hidden="true" />}
                  <span>{opt.label}</span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Wallpaper Picker */}
        <div className="hk-phone-row py-3 space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-bold text-gray-100">
              <ImageIcon size={13} className="text-pink-300" aria-hidden="true" />
              <span>{t('phone.settings.wallpaper_picker', 'Wallpaper')}</span>
            </div>
            {phonePrefs?.carouselEnabled && (
              <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-pink-500/20 text-pink-200 border border-pink-400/45">
                {t('phone.settings.carousel_active_badge', 'Carousel')}
              </span>
            )}
          </div>

          <div className="grid grid-cols-3 gap-1 p-1 rounded-xl bg-white/[0.06]">
            {[
              { id: 'builtin', label: t('phone.settings.tab_builtin', 'Built-in') },
              { id: 'npc', label: t('phone.settings.tab_npc', 'NPC ({{count}})', { count: npcWallpapers.length }) },
              { id: 'scenes', label: t('phone.settings.tab_scenes', 'Scenes ({{count}})', { count: sceneWallpapers.length }) },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                aria-pressed={wpTab === tab.id}
                onClick={() => setWpTab(tab.id)}
                className={`py-1.5 px-2 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                  wpTab === tab.id
                    ? 'bg-pink-500/25 text-pink-100'
                    : 'text-gray-300 hover:text-gray-100'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {wpTab === 'builtin' && (
            <div className="space-y-2">
              <div className="grid grid-cols-2 gap-2">
                {[
                  {
                    id: IPHONE_DEFAULT_WALLPAPER_ID,
                    title: t('phone.wallpapers.iphone_default', 'Aurora Silk'),
                    previewCls: 'hk-phone-preview-aurora',
                    url: null,
                  },
                  {
                    id: AUTO_SCENARIO_WALLPAPER_ID,
                    title: t('phone.wallpapers.auto_scenario', 'Match Scenario'),
                    previewCls: '',
                    url: getBuiltinWallpaperEntry(matchedScenarioId).url,
                  },
                ].map((sp) => {
                  const selected =
                    !activeOverride &&
                    !phonePrefs?.carouselEnabled &&
                    (phonePrefs?.wallpaperId || IPHONE_DEFAULT_WALLPAPER_ID) === sp.id;
                  return (
                    <button
                      key={sp.id}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => handleSelectBuiltin(sp.id)}
                      className={`relative h-20 rounded-xl overflow-hidden border text-left p-2 flex flex-col justify-end cursor-pointer transition-colors ${
                        selected ? 'border-pink-400 ring-2 ring-pink-500/40' : 'border-white/15 hover:border-white/35'
                      }`}
                    >
                      {sp.url ? (
                        <img src={sp.url} alt="" className="absolute inset-0 w-full h-full object-cover pointer-events-none" />
                      ) : (
                        <div className={`absolute inset-0 ${sp.previewCls} pointer-events-none`} />
                      )}
                      <div className="absolute inset-0 hk-phone-thumb-scrim pointer-events-none" />
                      {selected && (
                        <span className="absolute top-1.5 right-1.5 w-4 h-4 rounded-full bg-pink-500 hk-phone-icon-glyph flex items-center justify-center">
                          <Check size={10} aria-hidden="true" />
                        </span>
                      )}
                      <span className="relative z-10 text-xs font-bold hk-phone-home-text leading-tight">
                        {sp.title}
                      </span>
                    </button>
                  );
                })}
              </div>

              <div className="grid grid-cols-3 gap-2">
                {SCENARIO_PHONE_WALLPAPERS.map((wp) => {
                  const selected =
                    !activeOverride &&
                    !phonePrefs?.carouselEnabled &&
                    phonePrefs?.wallpaperId === wp.id;
                  return (
                    <button
                      key={wp.id}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => handleSelectBuiltin(wp.id)}
                      className={`relative h-28 rounded-xl overflow-hidden border text-left p-1.5 flex flex-col justify-end cursor-pointer transition-colors ${
                        selected ? 'border-pink-400 ring-2 ring-pink-500/40' : 'border-white/15 hover:border-white/35'
                      }`}
                    >
                      <img
                        src={wp.url}
                        alt={t(wp.labelKey, wp.defaultLabel)}
                        loading="lazy"
                        className="absolute inset-0 w-full h-full object-cover pointer-events-none"
                      />
                      <div className="absolute inset-0 hk-phone-thumb-scrim pointer-events-none" />
                      {selected && (
                        <span className="absolute top-1.5 right-1.5 w-4 h-4 rounded-full bg-pink-500 hk-phone-icon-glyph flex items-center justify-center">
                          <Check size={10} aria-hidden="true" />
                        </span>
                      )}
                      <span className="relative z-10 text-[11px] font-bold hk-phone-home-text leading-tight">
                        {t(wp.labelKey, wp.defaultLabel)}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {wpTab === 'npc' && (
            npcWallpapers.length === 0 ? (
              <div className="text-center py-6 px-3 space-y-1.5">
                <Camera size={22} className="mx-auto text-pink-300" aria-hidden="true" />
                <p className="text-xs font-medium text-gray-200">
                  {t('phone.settings.no_npc_photos', 'No generated NPC photos yet.')}
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-3 gap-2">
                {npcWallpapers.map((wp) => {
                  const selected =
                    activeOverride?.type === 'npc_photo' &&
                    (String(activeOverride.id) === String(wp.id) || activeOverride.url === wp.url);
                  return (
                    <button
                      key={wp.key}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => handleSelectSessionMedia(wp)}
                      className={`relative h-28 rounded-xl overflow-hidden border text-left p-1.5 flex flex-col justify-end cursor-pointer transition-colors ${
                        selected ? 'border-pink-400 ring-2 ring-pink-500/40' : 'border-white/15 hover:border-white/35'
                      }`}
                    >
                      <img
                        src={wp.url}
                        alt={wp.label}
                        loading="lazy"
                        className="absolute inset-0 w-full h-full object-cover object-top pointer-events-none"
                      />
                      <div className="absolute inset-0 hk-phone-thumb-scrim pointer-events-none" />
                      {wp.isIntimate && (
                        <span className="absolute top-1 left-1 text-[11px] px-1 py-0.5 bg-rose-950/85 text-rose-200 rounded border border-rose-500/45 font-bold leading-none">
                          18+
                        </span>
                      )}
                      {selected && (
                        <span className="absolute top-1.5 right-1.5 w-4 h-4 rounded-full bg-pink-500 hk-phone-icon-glyph flex items-center justify-center">
                          <Check size={10} aria-hidden="true" />
                        </span>
                      )}
                      <span title={wp.label} className="relative z-10 text-[11px] font-bold hk-phone-home-text leading-tight truncate">
                        {wp.label}
                      </span>
                    </button>
                  );
                })}
              </div>
            )
          )}

          {wpTab === 'scenes' && (
            sceneWallpapers.length === 0 ? (
              <div className="text-center py-6 px-3 space-y-1.5">
                <ImageIcon size={22} className="mx-auto text-sky-300" aria-hidden="true" />
                <p className="text-xs font-medium text-gray-200">
                  {t('phone.settings.no_scene_images', 'No generated campaign scenes yet.')}
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-2">
                {sceneWallpapers.map((wp) => {
                  const selected = activeOverride?.type === 'scene' && activeOverride.url === wp.url;
                  return (
                    <button
                      key={wp.key}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => handleSelectSessionMedia(wp)}
                      className={`relative h-24 rounded-xl overflow-hidden border text-left p-2 flex flex-col justify-end cursor-pointer transition-colors ${
                        selected ? 'border-pink-400 ring-2 ring-pink-500/40' : 'border-white/15 hover:border-white/35'
                      }`}
                    >
                      <img
                        src={wp.url}
                        alt={wp.label}
                        loading="lazy"
                        className={`absolute inset-0 w-full h-full object-cover ${focalCls} pointer-events-none`}
                      />
                      <div className="absolute inset-0 hk-phone-thumb-scrim pointer-events-none" />
                      {selected && (
                        <span className="absolute top-1.5 right-1.5 w-4 h-4 rounded-full bg-pink-500 hk-phone-icon-glyph flex items-center justify-center">
                          <Check size={10} aria-hidden="true" />
                        </span>
                      )}
                      <span title={wp.label} className="relative z-10 text-[11px] font-bold hk-phone-home-text leading-tight line-clamp-2">
                        {wp.label}
                      </span>
                    </button>
                  );
                })}
              </div>
            )
          )}
        </div>

        {/* Wallpaper Carousel */}
        <div className="hk-phone-row py-3 space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-bold text-gray-100">
              <Shuffle size={13} className="text-emerald-300 shrink-0" aria-hidden="true" />
              <span>{t('phone.settings.carousel_title', 'Wallpaper Carousel')}</span>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={Boolean(phonePrefs?.carouselEnabled)}
              aria-label={t('phone.settings.carousel_title', 'Wallpaper Carousel')}
              onClick={() => setPhonePref('carouselEnabled', !phonePrefs?.carouselEnabled)}
              className={`w-10 h-6 rounded-full transition-colors p-0.5 shrink-0 cursor-pointer flex items-center ${
                phonePrefs?.carouselEnabled ? 'bg-emerald-500 justify-end' : 'bg-white/20 justify-start'
              }`}
            >
              <span className="w-5 h-5 rounded-full bg-white shadow" />
            </button>
          </div>

          {phonePrefs?.carouselEnabled && (
            <div className="space-y-2.5 pt-1">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium text-gray-300">
                  {t('phone.settings.carousel_pool', 'Rotation Pool')}
                </span>
                <button
                  type="button"
                  onClick={onShuffleCarousel}
                  className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-500/25 hover:bg-emerald-500/40 text-emerald-100 border border-emerald-400/45 text-xs font-semibold cursor-pointer"
                >
                  <Shuffle size={11} aria-hidden="true" />
                  <span>{t('phone.settings.next_wallpaper', 'Next')}</span>
                </button>
              </div>

              <div className="grid grid-cols-2 gap-1.5">
                {[
                  { id: 'all_builtin', label: t('phone.settings.pool_all_builtin', 'All Built-in') },
                  { id: 'scenario_and_photos', label: t('phone.settings.pool_scenario_photos', 'Scenario + Photos') },
                  { id: 'photos_only', label: t('phone.settings.pool_photos_only', 'Generated Photos') },
                  { id: 'custom', label: t('phone.settings.pool_custom', 'Custom Picks') },
                ].map((pool) => {
                  const active = (phonePrefs?.carouselPool || 'all_builtin') === pool.id;
                  return (
                    <button
                      key={pool.id}
                      type="button"
                      aria-pressed={active}
                      onClick={() => setPhonePref('carouselPool', pool.id)}
                      className={`py-1.5 px-2.5 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
                        active
                          ? 'bg-emerald-500/25 text-emerald-100 border-emerald-400/50'
                          : 'bg-white/[0.06] text-gray-300 border-white/10 hover:text-gray-100'
                      }`}
                    >
                      {pool.label}
                    </button>
                  );
                })}
              </div>

              {phonePrefs?.carouselPool === 'custom' && (
                <div className="flex flex-wrap gap-1.5">
                  {allCustomPoolItems.map((item) => {
                    const checked = (phonePrefs?.carouselCustomIds || []).includes(item.key);
                    const labelText = item.labelKey ? t(item.labelKey, item.label) : item.label;
                    return (
                      <button
                        key={item.key}
                        type="button"
                        aria-pressed={checked}
                        onClick={() => toggleCustomPoolId(item.key)}
                        className={`px-2 py-1 rounded-lg text-xs font-medium border flex items-center gap-1 cursor-pointer transition-colors ${
                          checked
                            ? 'bg-emerald-500/25 text-emerald-100 border-emerald-400/50'
                            : 'bg-white/[0.06] text-gray-300 border-white/10 hover:text-gray-100'
                        }`}
                      >
                        {checked && <Check size={11} className="shrink-0" aria-hidden="true" />}
                        <span title={labelText}>{labelText}</span>
                      </button>
                    );
                  })}
                </div>
              )}

              <label className="flex items-center justify-between gap-2 pt-1 cursor-pointer">
                <span className="text-xs text-gray-200">
                  {t('phone.settings.include_intimate', 'Include 18+ intimate photos')}
                </span>
                <input
                  type="checkbox"
                  checked={Boolean(phonePrefs?.includeIntimateInCarousel)}
                  onChange={(e) => setPhonePref('includeIntimateInCarousel', e.target.checked)}
                  className="rounded accent-pink-500 cursor-pointer"
                />
              </label>
            </div>
          )}
        </div>

        {/* Display & Clock */}
        <div className="hk-phone-row py-3 space-y-3">
          <div className="flex items-center gap-1.5 text-xs font-bold text-gray-100">
            <Sun size={13} className="text-amber-300" aria-hidden="true" />
            <span>{t('phone.settings.display_clock', 'Display & Clock')}</span>
          </div>

          <div className="space-y-1">
            <div className="flex items-center justify-between text-xs">
              <span className="text-gray-200 font-medium">
                {t('phone.settings.wallpaper_dim', 'Wallpaper Dimming')}
              </span>
              <span className="font-mono tabular-nums text-amber-200 font-bold">
                {phonePrefs?.wallpaperDim ?? 25}%
              </span>
            </div>
            <input
              type="range"
              min={0}
              max={70}
              step={5}
              aria-label={t('phone.settings.wallpaper_dim', 'Wallpaper Dimming')}
              value={phonePrefs?.wallpaperDim ?? 25}
              onChange={(e) => setPhonePref('wallpaperDim', Number(e.target.value))}
              className="w-full accent-pink-500 cursor-pointer"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs text-gray-200 font-medium">
              {t('phone.settings.framing', 'Framing')}
            </span>
            <div className="flex bg-white/[0.06] p-0.5 rounded-lg gap-0.5">
              {[
                { id: 'top', label: t('phone.settings.focal_top', 'Top') },
                { id: 'center', label: t('phone.settings.focal_center', 'Center') },
                { id: 'bottom', label: t('phone.settings.focal_bottom', 'Bottom') },
              ].map((f) => {
                const active = (phonePrefs?.wallpaperFocal || 'center') === f.id;
                return (
                  <button
                    key={f.id}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setPhonePref('wallpaperFocal', f.id)}
                    className={`px-2.5 py-1 rounded-md text-xs font-semibold cursor-pointer transition-colors ${
                      active ? 'bg-pink-500/30 text-pink-100' : 'text-gray-300 hover:text-gray-100'
                    }`}
                  >
                    {f.label}
                  </button>
                );
              })}
            </div>
          </div>

          <label className="flex items-center justify-between gap-2 cursor-pointer">
            <span className="text-xs text-gray-200 font-medium">
              {t('phone.settings.blur_in_apps', 'Blur wallpaper inside apps')}
            </span>
            <input
              type="checkbox"
              checked={phonePrefs?.blurInApps !== false}
              onChange={(e) => setPhonePref('blurInApps', e.target.checked)}
              className="rounded accent-pink-500 cursor-pointer"
            />
          </label>

          <label className="flex items-center justify-between gap-2 cursor-pointer">
            <span className="text-xs text-gray-200 font-medium flex items-center gap-1.5">
              <Moon size={12} className="text-indigo-300" aria-hidden="true" />
              <span>{t('phone.settings.dynamic_tint', 'Dynamic day/night tint')}</span>
            </span>
            <input
              type="checkbox"
              checked={Boolean(phonePrefs?.dynamicTimeTint)}
              onChange={(e) => setPhonePref('dynamicTimeTint', e.target.checked)}
              className="rounded accent-indigo-500 cursor-pointer"
            />
          </label>

          <div className="grid grid-cols-2 gap-2 pt-1">
            <div className="space-y-1">
              <span className="text-xs text-gray-300 block">
                {t('phone.settings.clock_style', 'Clock Style')}
              </span>
              <div className="flex bg-white/[0.06] p-0.5 rounded-lg gap-0.5">
                {[
                  { id: 'modern', label: t('phone.settings.clock_modern', 'Modern') },
                  { id: 'serif', label: t('phone.settings.clock_serif', 'Serif') },
                ].map((cs) => {
                  const active = (phonePrefs?.clockStyle || 'modern') === cs.id;
                  return (
                    <button
                      key={cs.id}
                      type="button"
                      aria-pressed={active}
                      onClick={() => setPhonePref('clockStyle', cs.id)}
                      className={`flex-1 py-1 rounded-md text-xs font-semibold cursor-pointer transition-colors ${
                        active ? 'bg-sky-500/30 text-sky-100' : 'text-gray-300 hover:text-gray-100'
                      }`}
                    >
                      {cs.label}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="space-y-1">
              <span className="text-xs text-gray-300 flex items-center gap-1">
                <Clock size={11} aria-hidden="true" />
                <span>{t('phone.settings.clock_format', 'Clock Format')}</span>
              </span>
              <div className="flex bg-white/[0.06] p-0.5 rounded-lg gap-0.5">
                {['12h', '24h'].map((fmt) => {
                  const active = clockFormat === fmt;
                  return (
                    <button
                      key={fmt}
                      type="button"
                      aria-pressed={active}
                      onClick={() => setClockFormat(fmt)}
                      className={`flex-1 py-1 rounded-md text-xs font-semibold uppercase cursor-pointer transition-colors ${
                        active ? 'bg-sky-500/30 text-sky-100' : 'text-gray-300 hover:text-gray-100'
                      }`}
                    >
                      {fmt}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default PhoneSettingsApp;
