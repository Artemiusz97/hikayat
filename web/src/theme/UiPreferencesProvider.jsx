import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { apiCall } from '../api/client';
import {
  THEME_DEFAULT_FONT_ID,
  applyFontVariables,
  syncCustomFontFaces,
} from '../utils/fonts';
import { configureAudio } from '../utils/audioEngine';
import { DEFAULT_BACKDROP_MODE, isValidBackdropMode } from './backgrounds';

const STORAGE_KEY = 'hikayat_ui_prefs_v1';
export const PREFS_VERSION = 2;

export const ACRYLIC_MODES = ['full', 'focused', 'solid'];
export const HUD_LAYOUT_STYLES = ['style_1', 'style_2', 'style_3'];
export const DEFAULT_HUD_LAYOUT_STYLE = 'style_1';
export const READING_MODES = ['scene', 'continuous'];
export const CLOCK_FORMATS = ['12h', '24h'];
export const DEFAULT_CLOCK_FORMAT = '24h';
export const TIME_SKIP_CONTROLS = ['slider', 'dial'];
export const DEFAULT_TIME_SKIP_CONTROL = 'dial';
export const EXCITEMENT_METER_MODES = ['numeric', 'qualitative'];
export const DEFAULT_EXCITEMENT_METER_MODE = 'numeric';
export const PHONE_UI_STYLES = ['glass', 'classic'];
export const PHONE_SIZES = ['compact', 'large'];
export const PHONE_CAROUSEL_POOLS = ['all_builtin', 'scenario_and_photos', 'photos_only', 'custom'];
export const PHONE_WALLPAPER_FOCALS = ['top', 'center', 'bottom'];
export const PHONE_CLOCK_STYLES = ['modern', 'serif'];
export const MIN_WALLPAPER_DIM = 0;
export const MAX_WALLPAPER_DIM = 70;
export const DEFAULT_WALLPAPER_DIM = 25;
const MAX_STORED_SESSION_WALLPAPERS = 30;
export const MIN_ACRYLIC_OPACITY = 5;
export const MAX_ACRYLIC_OPACITY = 95;
export const DEFAULT_ACRYLIC_OPACITY = 50;
export const MIN_BACKDROP_SCRIM_INTENSITY = 0;
export const MAX_BACKDROP_SCRIM_INTENSITY = 100;
export const DEFAULT_BACKDROP_SCRIM_INTENSITY = 100;
export const MIN_TEXT_SCALE = 70;
export const MAX_TEXT_SCALE = 130;
export const DEFAULT_TEXT_SCALE = 100;
export const TEXT_SCALE_STEP = 5;
export const DEFAULT_SFX_VOLUME = 0.35;
export const MIN_TTS_RATE = 0.75;
export const MAX_TTS_RATE = 1.6;
export const DEFAULT_TTS_RATE = 1.0;
export const MIN_TTS_PITCH = 0.6;
export const MAX_TTS_PITCH = 1.4;
export const DEFAULT_TTS_PITCH = 1.0;

const clampOpacity = (value) => {
  const num = Number(value);
  if (!Number.isFinite(num)) return DEFAULT_ACRYLIC_OPACITY;
  return Math.min(MAX_ACRYLIC_OPACITY, Math.max(MIN_ACRYLIC_OPACITY, Math.round(num)));
};

const clampBackdropScrimIntensity = (value) => {
  const num = Number(value);
  if (!Number.isFinite(num)) return DEFAULT_BACKDROP_SCRIM_INTENSITY;
  return Math.min(
    MAX_BACKDROP_SCRIM_INTENSITY,
    Math.max(MIN_BACKDROP_SCRIM_INTENSITY, Math.round(num))
  );
};

const clampTextScale = (value) => {
  const num = Number(value);
  if (!Number.isFinite(num)) return DEFAULT_TEXT_SCALE;
  return Math.min(MAX_TEXT_SCALE, Math.max(MIN_TEXT_SCALE, Math.round(num)));
};

const clampWallpaperDim = (value) => {
  const num = Number(value);
  if (!Number.isFinite(num)) return DEFAULT_WALLPAPER_DIM;
  return Math.min(MAX_WALLPAPER_DIM, Math.max(MIN_WALLPAPER_DIM, Math.round(num)));
};

const clampSfxVolume = (value) => {
  const num = Number(value);
  if (!Number.isFinite(num)) return DEFAULT_SFX_VOLUME;
  return Math.min(1, Math.max(0, Math.round(num * 100) / 100));
};

const clampTtsRate = (value) => {
  const num = Number(value);
  if (!Number.isFinite(num)) return DEFAULT_TTS_RATE;
  return Math.min(MAX_TTS_RATE, Math.max(MIN_TTS_RATE, Math.round(num * 20) / 20));
};

const clampTtsPitch = (value) => {
  const num = Number(value);
  if (!Number.isFinite(num)) return DEFAULT_TTS_PITCH;
  return Math.min(MAX_TTS_PITCH, Math.max(MIN_TTS_PITCH, Math.round(num * 20) / 20));
};

const sanitizeSessionWallpapers = (rawMap) => {
  if (!rawMap || typeof rawMap !== 'object') return {};
  const entries = Object.entries(rawMap)
    .filter(
      ([sid, val]) =>
        sid &&
        val &&
        typeof val === 'object' &&
        (val.type === 'npc_photo' || val.type === 'scene') &&
        typeof val.url === 'string' &&
        val.url.trim()
    )
    .map(([sid, val], idx) => [sid, val, Number(val.updatedAt) || 0, idx])
    .sort((a, b) => (a[2] !== b[2] ? a[2] - b[2] : a[3] - b[3]))
    .slice(-MAX_STORED_SESSION_WALLPAPERS)
    .map(([sid, val]) => [sid, val]);
  return Object.fromEntries(entries);
};

export const DEFAULT_PHONE_PREFS = {
  uiStyle: 'glass',
  phoneSize: 'large',
  wallpaperId: 'iphone_default',
  sessionWallpapers: {},
  carouselEnabled: false,
  carouselPool: 'all_builtin',
  carouselCustomIds: [],
  includeIntimateInCarousel: false,
  wallpaperDim: DEFAULT_WALLPAPER_DIM,
  blurInApps: true,
  dynamicTimeTint: false,
  wallpaperFocal: 'center',
  clockStyle: 'modern',
  docked: false,
};

const DEFAULT_HUD = {
  leftPanel: null, // null | 'utility' | 'map'
  actionBarCollapsed: false,
  actionsDockCollapsed: false,
  debugDockCollapsed: true,
  npcsCollapsed: false,
  outcomeCollapsed: false,
  epistemicCollapsed: false,
  zenFocus: false,
};

const DEFAULT_PREFS = {
  acrylicMode: 'full',
  hudLayoutStyle: DEFAULT_HUD_LAYOUT_STYLE,
  acrylicOpacity: DEFAULT_ACRYLIC_OPACITY,
  backdropScrimIntensity: DEFAULT_BACKDROP_SCRIM_INTENSITY,
  textScale: DEFAULT_TEXT_SCALE,
  illustratedBackdrops: true,
  backdropMode: DEFAULT_BACKDROP_MODE,
  readingMode: 'continuous',
  clockFormat: DEFAULT_CLOCK_FORMAT,
  timeSkipControl: DEFAULT_TIME_SKIP_CONTROL,
  excitementMeterMode: DEFAULT_EXCITEMENT_METER_MODE,
  uiFont: THEME_DEFAULT_FONT_ID,
  narrationFont: THEME_DEFAULT_FONT_ID,
  ambientSceneBackdrop: false,
  weatherAmbientParticles: true,
  reducedEffects: false,
  rollRevealAnimation: true,
  proseEntityLinks: true,
  hotkeysEnabled: true,
  autosavePeriodic: true,
  exportIncludeArt: true,
  sfxEnabled: true,
  sfxVolume: DEFAULT_SFX_VOLUME,
  ttsVoiceUri: '',
  ttsRate: DEFAULT_TTS_RATE,
  ttsPitch: DEFAULT_TTS_PITCH,
  ttsAutoRead: false,
  notificationsEnabled: false,
  notificationPreviews: false,
  hud: DEFAULT_HUD,
  phone: DEFAULT_PHONE_PREFS,
};

export const readStoredPrefs = () => {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_PREFS;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object') return DEFAULT_PREFS;

    const storedVersion = Number(parsed.version) || 1;
    const acrylicMode = ACRYLIC_MODES.includes(parsed.acrylicMode)
      ? parsed.acrylicMode
      : DEFAULT_PREFS.acrylicMode;
    const hudLayoutStyle = HUD_LAYOUT_STYLES.includes(parsed.hudLayoutStyle)
      ? parsed.hudLayoutStyle
      : DEFAULT_PREFS.hudLayoutStyle;
    const acrylicOpacity =
      parsed.acrylicOpacity === undefined || parsed.acrylicOpacity === null
        ? DEFAULT_ACRYLIC_OPACITY
        : clampOpacity(parsed.acrylicOpacity);
    const backdropScrimIntensity =
      parsed.backdropScrimIntensity === undefined || parsed.backdropScrimIntensity === null
        ? DEFAULT_BACKDROP_SCRIM_INTENSITY
        : clampBackdropScrimIntensity(parsed.backdropScrimIntensity);
    const textScale =
      parsed.textScale === undefined || parsed.textScale === null
        ? DEFAULT_TEXT_SCALE
        : clampTextScale(parsed.textScale);
    const illustratedBackdrops =
      typeof parsed.illustratedBackdrops === 'boolean'
        ? parsed.illustratedBackdrops
        : DEFAULT_PREFS.illustratedBackdrops;
    const backdropMode = isValidBackdropMode(parsed.backdropMode)
      ? parsed.backdropMode
      : DEFAULT_PREFS.backdropMode;
    const rawReadingMode = READING_MODES.includes(parsed.readingMode)
      ? parsed.readingMode
      : DEFAULT_PREFS.readingMode;
    const readingMode =
      storedVersion < PREFS_VERSION && rawReadingMode === 'scene'
        ? 'continuous'
        : rawReadingMode;
    const clockFormat = CLOCK_FORMATS.includes(parsed.clockFormat)
      ? parsed.clockFormat
      : DEFAULT_PREFS.clockFormat;
    const timeSkipControl = TIME_SKIP_CONTROLS.includes(parsed.timeSkipControl)
      ? parsed.timeSkipControl
      : DEFAULT_PREFS.timeSkipControl;
    const excitementMeterMode = EXCITEMENT_METER_MODES.includes(parsed.excitementMeterMode)
      ? parsed.excitementMeterMode
      : DEFAULT_PREFS.excitementMeterMode;
    const uiFont =
      typeof parsed.uiFont === 'string' && parsed.uiFont.trim()
        ? parsed.uiFont.trim()
        : DEFAULT_PREFS.uiFont;
    const narrationFont =
      typeof parsed.narrationFont === 'string' && parsed.narrationFont.trim()
        ? parsed.narrationFont.trim()
        : DEFAULT_PREFS.narrationFont;
    const ambientSceneBackdrop =
      typeof parsed.ambientSceneBackdrop === 'boolean'
        ? parsed.ambientSceneBackdrop
        : DEFAULT_PREFS.ambientSceneBackdrop;
    const weatherAmbientParticles =
      typeof parsed.weatherAmbientParticles === 'boolean'
        ? parsed.weatherAmbientParticles
        : DEFAULT_PREFS.weatherAmbientParticles;
    const reducedEffects =
      typeof parsed.reducedEffects === 'boolean'
        ? parsed.reducedEffects
        : DEFAULT_PREFS.reducedEffects;
    const rollRevealAnimation =
      typeof parsed.rollRevealAnimation === 'boolean'
        ? parsed.rollRevealAnimation
        : DEFAULT_PREFS.rollRevealAnimation;
    const proseEntityLinks =
      typeof parsed.proseEntityLinks === 'boolean'
        ? parsed.proseEntityLinks
        : DEFAULT_PREFS.proseEntityLinks;
    const hotkeysEnabled =
      typeof parsed.hotkeysEnabled === 'boolean'
        ? parsed.hotkeysEnabled
        : DEFAULT_PREFS.hotkeysEnabled;
    const autosavePeriodic =
      typeof parsed.autosavePeriodic === 'boolean'
        ? parsed.autosavePeriodic
        : DEFAULT_PREFS.autosavePeriodic;
    const exportIncludeArt =
      typeof parsed.exportIncludeArt === 'boolean'
        ? parsed.exportIncludeArt
        : DEFAULT_PREFS.exportIncludeArt;
    const sfxEnabled =
      typeof parsed.sfxEnabled === 'boolean'
        ? parsed.sfxEnabled
        : DEFAULT_PREFS.sfxEnabled;
    const sfxVolume =
      parsed.sfxVolume === undefined || parsed.sfxVolume === null
        ? DEFAULT_SFX_VOLUME
        : clampSfxVolume(parsed.sfxVolume);
    const ttsVoiceUri =
      typeof parsed.ttsVoiceUri === 'string'
        ? parsed.ttsVoiceUri
        : DEFAULT_PREFS.ttsVoiceUri;
    const ttsRate =
      parsed.ttsRate === undefined || parsed.ttsRate === null
        ? DEFAULT_TTS_RATE
        : clampTtsRate(parsed.ttsRate);
    const ttsPitch =
      parsed.ttsPitch === undefined || parsed.ttsPitch === null
        ? DEFAULT_TTS_PITCH
        : clampTtsPitch(parsed.ttsPitch);
    const ttsAutoRead =
      typeof parsed.ttsAutoRead === 'boolean'
        ? parsed.ttsAutoRead
        : DEFAULT_PREFS.ttsAutoRead;
    const notificationsEnabled =
      typeof parsed.notificationsEnabled === 'boolean'
        ? parsed.notificationsEnabled
        : DEFAULT_PREFS.notificationsEnabled;
    const notificationPreviews =
      typeof parsed.notificationPreviews === 'boolean'
        ? parsed.notificationPreviews
        : DEFAULT_PREFS.notificationPreviews;

    const rawHud = parsed.hud && typeof parsed.hud === 'object' ? parsed.hud : {};
    const leftPanel =
      rawHud.leftPanel === 'utility' || rawHud.leftPanel === 'map'
        ? rawHud.leftPanel
        : null;

    const rawPhone = parsed.phone && typeof parsed.phone === 'object' ? parsed.phone : {};
    const phone = {
      uiStyle: 'glass',
      phoneSize: PHONE_SIZES.includes(rawPhone.phoneSize)
        ? rawPhone.phoneSize
        : DEFAULT_PHONE_PREFS.phoneSize,
      wallpaperId:
        typeof rawPhone.wallpaperId === 'string' && rawPhone.wallpaperId.trim()
          ? rawPhone.wallpaperId.trim()
          : DEFAULT_PHONE_PREFS.wallpaperId,
      sessionWallpapers: sanitizeSessionWallpapers(rawPhone.sessionWallpapers),
      carouselEnabled: Boolean(rawPhone.carouselEnabled),
      carouselPool: PHONE_CAROUSEL_POOLS.includes(rawPhone.carouselPool)
        ? rawPhone.carouselPool
        : DEFAULT_PHONE_PREFS.carouselPool,
      carouselCustomIds: Array.isArray(rawPhone.carouselCustomIds)
        ? rawPhone.carouselCustomIds.map((x) => String(x)).filter(Boolean).slice(0, 60)
        : [],
      includeIntimateInCarousel: Boolean(rawPhone.includeIntimateInCarousel),
      wallpaperDim:
        rawPhone.wallpaperDim === undefined || rawPhone.wallpaperDim === null
          ? DEFAULT_WALLPAPER_DIM
          : clampWallpaperDim(rawPhone.wallpaperDim),
      blurInApps:
        typeof rawPhone.blurInApps === 'boolean'
          ? rawPhone.blurInApps
          : DEFAULT_PHONE_PREFS.blurInApps,
      dynamicTimeTint: Boolean(rawPhone.dynamicTimeTint),
      wallpaperFocal: PHONE_WALLPAPER_FOCALS.includes(rawPhone.wallpaperFocal)
        ? rawPhone.wallpaperFocal
        : DEFAULT_PHONE_PREFS.wallpaperFocal,
      clockStyle: PHONE_CLOCK_STYLES.includes(rawPhone.clockStyle)
        ? rawPhone.clockStyle
        : DEFAULT_PHONE_PREFS.clockStyle,
      docked: Boolean(rawPhone.docked),
    };

    return {
      acrylicMode,
      hudLayoutStyle,
      acrylicOpacity,
      backdropScrimIntensity,
      textScale,
      illustratedBackdrops,
      backdropMode,
      readingMode,
      clockFormat,
      timeSkipControl,
      excitementMeterMode,
      uiFont,
      narrationFont,
      ambientSceneBackdrop,
      weatherAmbientParticles,
      reducedEffects,
      rollRevealAnimation,
      proseEntityLinks,
      hotkeysEnabled,
      autosavePeriodic,
      exportIncludeArt,
      sfxEnabled,
      sfxVolume,
      ttsVoiceUri,
      ttsRate,
      ttsPitch,
      ttsAutoRead,
      notificationsEnabled,
      notificationPreviews,
      hud: {
        leftPanel,
        actionBarCollapsed: Boolean(rawHud.actionBarCollapsed),
        actionsDockCollapsed: Boolean(rawHud.actionsDockCollapsed),
        debugDockCollapsed: rawHud.debugDockCollapsed === undefined ? true : Boolean(rawHud.debugDockCollapsed),
        npcsCollapsed: Boolean(rawHud.npcsCollapsed),
        outcomeCollapsed: Boolean(rawHud.outcomeCollapsed),
        epistemicCollapsed: Boolean(rawHud.epistemicCollapsed),
        zenFocus: Boolean(rawHud.zenFocus),
      },
      phone,
    };
  } catch {
    return DEFAULT_PREFS;
  }
};

const UiPreferencesContext = createContext(null);

export const UiPreferencesProvider = ({ children }) => {
  const [prefs, setPrefs] = useState(readStoredPrefs);
  const [customFonts, setCustomFonts] = useState([]);
  const [customFontsLoaded, setCustomFontsLoaded] = useState(false);
  const [customFontsLoading, setCustomFontsLoading] = useState(false);

  const refreshCustomFonts = useCallback(async () => {
    setCustomFontsLoading(true);
    try {
      const data = await apiCall('/api/fonts', { cache: 'no-store' });
      const list = Array.isArray(data?.fonts) ? data.fonts : [];
      setCustomFonts(list);
      syncCustomFontFaces(list);
      setCustomFontsLoaded(true);
    } catch {
      // ignore fetch failures (e.g. offline / server starting)
    } finally {
      setCustomFontsLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshCustomFonts();
  }, [refreshCustomFonts]);

  useEffect(() => {
    configureAudio({ enabled: prefs.sfxEnabled, volume: prefs.sfxVolume });
  }, [prefs.sfxEnabled, prefs.sfxVolume]);

  useEffect(() => {
    const effectiveAcrylic = prefs.reducedEffects ? 'solid' : prefs.acrylicMode;
    document.documentElement.dataset.acrylic = effectiveAcrylic;
    if (prefs.reducedEffects) {
      document.documentElement.dataset.reducedEffects = '1';
    } else {
      delete document.documentElement.dataset.reducedEffects;
    }
    document.documentElement.style.setProperty(
      '--acrylic-alpha',
      (prefs.acrylicOpacity / 100).toFixed(2)
    );
    document.documentElement.style.setProperty(
      '--backdrop-scrim-opacity',
      (prefs.backdropScrimIntensity / 100).toFixed(2)
    );
    document.documentElement.style.setProperty(
      '--ui-text-scale',
      (prefs.textScale / 100).toFixed(2)
    );
    try {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ ...prefs, version: PREFS_VERSION })
      );
    } catch {
      // ignore storage failures (private mode / quota)
    }
  }, [prefs]);

  useEffect(() => {
    applyFontVariables(prefs.uiFont, prefs.narrationFont, customFonts);
    if (customFontsLoaded) {
      const validIds = new Set(customFonts.map((f) => f?.id).filter(Boolean));
      const needsUiReset =
        typeof prefs.uiFont === 'string' &&
        prefs.uiFont.startsWith('custom:') &&
        !validIds.has(prefs.uiFont);
      const needsNarrationReset =
        typeof prefs.narrationFont === 'string' &&
        prefs.narrationFont.startsWith('custom:') &&
        !validIds.has(prefs.narrationFont);
      if (needsUiReset || needsNarrationReset) {
        setPrefs((prev) => ({
          ...prev,
          uiFont: needsUiReset ? THEME_DEFAULT_FONT_ID : prev.uiFont,
          narrationFont: needsNarrationReset ? THEME_DEFAULT_FONT_ID : prev.narrationFont,
        }));
      }
    }
  }, [prefs.uiFont, prefs.narrationFont, customFonts, customFontsLoaded]);

  const setAcrylicMode = useCallback((mode) => {
    if (!ACRYLIC_MODES.includes(mode)) return;
    setPrefs((prev) =>
      prev.acrylicMode === mode ? prev : { ...prev, acrylicMode: mode }
    );
  }, []);

  const cycleAcrylicMode = useCallback(() => {
    setPrefs((prev) => {
      const idx = ACRYLIC_MODES.indexOf(prev.acrylicMode);
      const next = ACRYLIC_MODES[(idx + 1) % ACRYLIC_MODES.length];
      return { ...prev, acrylicMode: next };
    });
  }, []);

  const setHudLayoutStyle = useCallback((style) => {
    if (!HUD_LAYOUT_STYLES.includes(style)) return;
    setPrefs((prev) =>
      prev.hudLayoutStyle === style ? prev : { ...prev, hudLayoutStyle: style }
    );
  }, []);

  const cycleHudLayoutStyle = useCallback(() => {
    setPrefs((prev) => {
      const idx = HUD_LAYOUT_STYLES.indexOf(prev.hudLayoutStyle);
      const next = HUD_LAYOUT_STYLES[(idx + 1) % HUD_LAYOUT_STYLES.length];
      return { ...prev, hudLayoutStyle: next };
    });
  }, []);

  const setAcrylicOpacity = useCallback((opacity) => {
    const next = clampOpacity(opacity);
    setPrefs((prev) =>
      prev.acrylicOpacity === next ? prev : { ...prev, acrylicOpacity: next }
    );
  }, []);

  const setBackdropScrimIntensity = useCallback((intensity) => {
    const next = clampBackdropScrimIntensity(intensity);
    setPrefs((prev) =>
      prev.backdropScrimIntensity === next
        ? prev
        : { ...prev, backdropScrimIntensity: next }
    );
  }, []);

  const setIllustratedBackdrops = useCallback((enabled) => {
    const next = Boolean(enabled);
    setPrefs((prev) =>
      prev.illustratedBackdrops === next
        ? prev
        : { ...prev, illustratedBackdrops: next }
    );
  }, []);

  const setBackdropMode = useCallback((mode) => {
    if (!isValidBackdropMode(mode)) return;
    setPrefs((prev) =>
      prev.backdropMode === mode ? prev : { ...prev, backdropMode: mode }
    );
  }, []);

  const selectBackdrop = useCallback((mode) => {
    if (!isValidBackdropMode(mode)) return;
    setPrefs((prev) =>
      prev.backdropMode === mode && prev.illustratedBackdrops === true
        ? prev
        : { ...prev, backdropMode: mode, illustratedBackdrops: true }
    );
  }, []);

  const setReadingMode = useCallback((mode) => {
    if (!READING_MODES.includes(mode)) return;
    setPrefs((prev) =>
      prev.readingMode === mode ? prev : { ...prev, readingMode: mode }
    );
  }, []);

  const setClockFormat = useCallback((format) => {
    if (!CLOCK_FORMATS.includes(format)) return;
    setPrefs((prev) =>
      prev.clockFormat === format ? prev : { ...prev, clockFormat: format }
    );
  }, []);

  const setTimeSkipControl = useCallback((control) => {
    if (!TIME_SKIP_CONTROLS.includes(control)) return;
    setPrefs((prev) =>
      prev.timeSkipControl === control ? prev : { ...prev, timeSkipControl: control }
    );
  }, []);

  const setExcitementMeterMode = useCallback((mode) => {
    if (!EXCITEMENT_METER_MODES.includes(mode)) return;
    setPrefs((prev) =>
      prev.excitementMeterMode === mode
        ? prev
        : { ...prev, excitementMeterMode: mode }
    );
  }, []);

  const setTextScale = useCallback((scale) => {
    const next = clampTextScale(scale);
    setPrefs((prev) =>
      prev.textScale === next ? prev : { ...prev, textScale: next }
    );
  }, []);

  const setUiFont = useCallback((fontId) => {
    const next =
      typeof fontId === 'string' && fontId.trim()
        ? fontId.trim()
        : THEME_DEFAULT_FONT_ID;
    setPrefs((prev) => (prev.uiFont === next ? prev : { ...prev, uiFont: next }));
  }, []);

  const setNarrationFont = useCallback((fontId) => {
    const next =
      typeof fontId === 'string' && fontId.trim()
        ? fontId.trim()
        : THEME_DEFAULT_FONT_ID;
    setPrefs((prev) =>
      prev.narrationFont === next ? prev : { ...prev, narrationFont: next }
    );
  }, []);

  const setAmbientSceneBackdrop = useCallback((enabled) => {
    const next = Boolean(enabled);
    setPrefs((prev) =>
      prev.ambientSceneBackdrop === next
        ? prev
        : { ...prev, ambientSceneBackdrop: next }
    );
  }, []);

  const setWeatherAmbientParticles = useCallback((enabled) => {
    const next = Boolean(enabled);
    setPrefs((prev) =>
      prev.weatherAmbientParticles === next
        ? prev
        : { ...prev, weatherAmbientParticles: next }
    );
  }, []);

  const setReducedEffects = useCallback((enabled) => {
    const next = Boolean(enabled);
    setPrefs((prev) =>
      prev.reducedEffects === next ? prev : { ...prev, reducedEffects: next }
    );
  }, []);

  const setRollRevealAnimation = useCallback((enabled) => {
    const next = Boolean(enabled);
    setPrefs((prev) =>
      prev.rollRevealAnimation === next
        ? prev
        : { ...prev, rollRevealAnimation: next }
    );
  }, []);

  const setProseEntityLinks = useCallback((enabled) => {
    const next = Boolean(enabled);
    setPrefs((prev) =>
      prev.proseEntityLinks === next
        ? prev
        : { ...prev, proseEntityLinks: next }
    );
  }, []);

  const setHotkeysEnabled = useCallback((enabled) => {
    const next = Boolean(enabled);
    setPrefs((prev) =>
      prev.hotkeysEnabled === next
        ? prev
        : { ...prev, hotkeysEnabled: next }
    );
  }, []);

  const setAutosavePeriodic = useCallback((enabled) => {
    const next = Boolean(enabled);
    setPrefs((prev) =>
      prev.autosavePeriodic === next
        ? prev
        : { ...prev, autosavePeriodic: next }
    );
  }, []);

  const setExportIncludeArt = useCallback((enabled) => {
    const next = Boolean(enabled);
    setPrefs((prev) =>
      prev.exportIncludeArt === next
        ? prev
        : { ...prev, exportIncludeArt: next }
    );
  }, []);

  const setSfxEnabled = useCallback((enabled) => {
    const next = Boolean(enabled);
    setPrefs((prev) => (prev.sfxEnabled === next ? prev : { ...prev, sfxEnabled: next }));
  }, []);

  const toggleSfxEnabled = useCallback(() => {
    setPrefs((prev) => ({ ...prev, sfxEnabled: !prev.sfxEnabled }));
  }, []);

  const setSfxVolume = useCallback((vol) => {
    const next = clampSfxVolume(vol);
    setPrefs((prev) => (prev.sfxVolume === next ? prev : { ...prev, sfxVolume: next }));
  }, []);

  const setTtsVoiceUri = useCallback((uri) => {
    const next = typeof uri === 'string' ? uri : '';
    setPrefs((prev) => (prev.ttsVoiceUri === next ? prev : { ...prev, ttsVoiceUri: next }));
  }, []);

  const setTtsRate = useCallback((rate) => {
    const next = clampTtsRate(rate);
    setPrefs((prev) => (prev.ttsRate === next ? prev : { ...prev, ttsRate: next }));
  }, []);

  const setTtsPitch = useCallback((pitch) => {
    const next = clampTtsPitch(pitch);
    setPrefs((prev) => (prev.ttsPitch === next ? prev : { ...prev, ttsPitch: next }));
  }, []);

  const setTtsAutoRead = useCallback((enabled) => {
    const next = Boolean(enabled);
    setPrefs((prev) => (prev.ttsAutoRead === next ? prev : { ...prev, ttsAutoRead: next }));
  }, []);

  const setNotificationsEnabled = useCallback((enabled) => {
    const next = Boolean(enabled);
    setPrefs((prev) =>
      prev.notificationsEnabled === next ? prev : { ...prev, notificationsEnabled: next }
    );
  }, []);

  const setNotificationPreviews = useCallback((enabled) => {
    const next = Boolean(enabled);
    setPrefs((prev) =>
      prev.notificationPreviews === next ? prev : { ...prev, notificationPreviews: next }
    );
  }, []);

  const setHudField = useCallback((key, value) => {
    if (!(key in DEFAULT_HUD)) return;
    setPrefs((prev) => ({
      ...prev,
      hud: { ...prev.hud, [key]: value },
    }));
  }, []);

  const toggleHudField = useCallback((key) => {
    if (!(key in DEFAULT_HUD) || key === 'leftPanel') return;
    setPrefs((prev) => ({
      ...prev,
      hud: { ...prev.hud, [key]: !prev.hud[key] },
    }));
  }, []);

  const toggleLeftPanel = useCallback((panel) => {
    if (panel !== 'utility' && panel !== 'map' && panel !== null) return;
    setPrefs((prev) => ({
      ...prev,
      hud: {
        ...prev.hud,
        leftPanel: prev.hud.leftPanel === panel ? null : panel,
      },
    }));
  }, []);

  const setPhonePref = useCallback((key, value) => {
    if (!(key in DEFAULT_PHONE_PREFS)) return;
    let nextVal = value;
    if (key === 'uiStyle') nextVal = 'glass';
    if (key === 'phoneSize' && !PHONE_SIZES.includes(value)) return;
    if (key === 'carouselPool' && !PHONE_CAROUSEL_POOLS.includes(value)) return;
    if (key === 'wallpaperFocal' && !PHONE_WALLPAPER_FOCALS.includes(value)) return;
    if (key === 'clockStyle' && !PHONE_CLOCK_STYLES.includes(value)) return;
    if (key === 'wallpaperDim') nextVal = clampWallpaperDim(value);
    if (
      key === 'carouselEnabled' ||
      key === 'includeIntimateInCarousel' ||
      key === 'blurInApps' ||
      key === 'dynamicTimeTint' ||
      key === 'docked'
    ) {
      nextVal = Boolean(value);
    }
    if (key === 'carouselCustomIds') {
      nextVal = Array.isArray(value) ? value.map(String).filter(Boolean).slice(0, 60) : [];
    }
    if (key === 'wallpaperId') {
      nextVal = typeof value === 'string' && value.trim() ? value.trim() : DEFAULT_PHONE_PREFS.wallpaperId;
    }
    setPrefs((prev) => ({
      ...prev,
      phone: {
        ...prev.phone,
        [key]: nextVal,
      },
    }));
  }, []);

  const setSessionPhoneWallpaper = useCallback((sessionId, wallpaperEntryOrNull) => {
    if (sessionId == null || sessionId === '') return;
    const sidKey = String(sessionId);
    setPrefs((prev) => {
      const currentMap = { ...(prev.phone?.sessionWallpapers || {}) };
      if (!wallpaperEntryOrNull || typeof wallpaperEntryOrNull !== 'object' || !wallpaperEntryOrNull.url) {
        if (!(sidKey in currentMap)) return prev;
        delete currentMap[sidKey];
      } else {
        const maxUpdatedAt = Object.values(currentMap).reduce(
          (acc, entry) => Math.max(acc, Number(entry?.updatedAt) || 0),
          0
        );
        delete currentMap[sidKey];
        currentMap[sidKey] = {
          type: wallpaperEntryOrNull.type === 'scene' ? 'scene' : 'npc_photo',
          id: wallpaperEntryOrNull.id ?? null,
          url: String(wallpaperEntryOrNull.url),
          label: String(wallpaperEntryOrNull.label || ''),
          updatedAt: Math.max(Date.now(), maxUpdatedAt + 1),
        };
      }
      const trimmed = sanitizeSessionWallpapers(currentMap);
      return {
        ...prev,
        phone: {
          ...prev.phone,
          sessionWallpapers: trimmed,
        },
      };
    });
  }, []);

  const value = useMemo(
    () => ({
      acrylicMode: prefs.acrylicMode,
      setAcrylicMode,
      cycleAcrylicMode,
      hudLayoutStyle: prefs.hudLayoutStyle,
      setHudLayoutStyle,
      cycleHudLayoutStyle,
      acrylicOpacity: prefs.acrylicOpacity,
      setAcrylicOpacity,
      backdropScrimIntensity: prefs.backdropScrimIntensity,
      setBackdropScrimIntensity,
      textScale: prefs.textScale,
      setTextScale,
      uiFont: prefs.uiFont,
      setUiFont,
      narrationFont: prefs.narrationFont,
      setNarrationFont,
      customFonts,
      customFontsLoading,
      refreshCustomFonts,
      illustratedBackdrops: prefs.illustratedBackdrops,
      setIllustratedBackdrops,
      backdropMode: prefs.backdropMode,
      setBackdropMode,
      selectBackdrop,
      readingMode: prefs.readingMode,
      setReadingMode,
      clockFormat: prefs.clockFormat,
      setClockFormat,
      timeSkipControl: prefs.timeSkipControl,
      setTimeSkipControl,
      excitementMeterMode: prefs.excitementMeterMode,
      setExcitementMeterMode,
      ambientSceneBackdrop: prefs.ambientSceneBackdrop,
      setAmbientSceneBackdrop,
      weatherAmbientParticles: prefs.weatherAmbientParticles,
      setWeatherAmbientParticles,
      reducedEffects: prefs.reducedEffects,
      setReducedEffects,
      rollRevealAnimation: prefs.rollRevealAnimation,
      setRollRevealAnimation,
      proseEntityLinks: prefs.proseEntityLinks,
      setProseEntityLinks,
      hotkeysEnabled: prefs.hotkeysEnabled,
      setHotkeysEnabled,
      autosavePeriodic: prefs.autosavePeriodic,
      setAutosavePeriodic,
      exportIncludeArt: prefs.exportIncludeArt,
      setExportIncludeArt,
      sfxEnabled: prefs.sfxEnabled,
      setSfxEnabled,
      toggleSfxEnabled,
      sfxVolume: prefs.sfxVolume,
      setSfxVolume,
      ttsVoiceUri: prefs.ttsVoiceUri,
      setTtsVoiceUri,
      ttsRate: prefs.ttsRate,
      setTtsRate,
      ttsPitch: prefs.ttsPitch,
      setTtsPitch,
      ttsAutoRead: prefs.ttsAutoRead,
      setTtsAutoRead,
      notificationsEnabled: prefs.notificationsEnabled,
      setNotificationsEnabled,
      notificationPreviews: prefs.notificationPreviews,
      setNotificationPreviews,
      hud: prefs.hud,
      setHudField,
      toggleHudField,
      toggleLeftPanel,
      phonePrefs: prefs.phone,
      setPhonePref,
      setSessionPhoneWallpaper,
    }),
    [
      prefs,
      customFonts,
      customFontsLoading,
      refreshCustomFonts,
      setAcrylicMode,
      cycleAcrylicMode,
      setHudLayoutStyle,
      cycleHudLayoutStyle,
      setAcrylicOpacity,
      setBackdropScrimIntensity,
      setTextScale,
      setUiFont,
      setNarrationFont,
      setIllustratedBackdrops,
      setBackdropMode,
      selectBackdrop,
      setReadingMode,
      setClockFormat,
      setTimeSkipControl,
      setExcitementMeterMode,
      setAmbientSceneBackdrop,
      setWeatherAmbientParticles,
      setReducedEffects,
      setRollRevealAnimation,
      setProseEntityLinks,
      setHotkeysEnabled,
      setAutosavePeriodic,
      setExportIncludeArt,
      setSfxEnabled,
      toggleSfxEnabled,
      setSfxVolume,
      setTtsVoiceUri,
      setTtsRate,
      setTtsPitch,
      setTtsAutoRead,
      setNotificationsEnabled,
      setNotificationPreviews,
      setHudField,
      toggleHudField,
      toggleLeftPanel,
      setPhonePref,
      setSessionPhoneWallpaper,
    ]
  );

  return (
    <UiPreferencesContext.Provider value={value}>
      {children}
    </UiPreferencesContext.Provider>
  );
};

export const useUiPreferences = () => {
  const ctx = useContext(UiPreferencesContext);
  if (!ctx) {
    throw new Error('useUiPreferences must be used inside <UiPreferencesProvider>');
  }
  return ctx;
};

export const useOptionalUiPreferences = () => useContext(UiPreferencesContext);
