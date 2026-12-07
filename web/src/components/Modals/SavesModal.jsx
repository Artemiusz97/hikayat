import { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import {
  X,
  Save,
  RotateCcw,
  Trash2,
  MapPin,
  Clock,
  Bookmark,
  Download,
  Search,
  Sparkles,
  Upload,
  FileJson,
  BookOpen,
  FileText,
  Printer,
  Heart,
  Coins,
  ScrollText,
  AlertTriangle,
  UserPlus,
} from 'lucide-react';
import { apiCall, createIdempotencyKey } from '../../api/client';
import { useOptionalUiPreferences } from '../../theme/UiPreferencesProvider';
import { AcrylicModal, MotionButton } from '../Common/MotionPrimitives';
import ConfirmDialog from '../Common/ConfirmDialog';
import { formatSaveDate } from '../../utils/timeFormat';
import { formatSeasonDate, getSeasonMeta } from '../../utils/calendarFormat';
import {
  buildChronicleEpubFilename,
  buildPortableSaveFilename,
  downloadChronicleEpub,
  downloadChronicleHtml,
  downloadChronicleMarkdown,
  downloadPortableSaveBundle,
} from '../../utils/chronicleExport';

const MAX_MANUAL_SAVES_DEFAULT = 50;
const MAX_AUTOSAVES_DEFAULT = 10;
const MAX_SLOT_NAME_LEN = 64;

const readFileAsText = (file) => {
  if (typeof file?.text === 'function') {
    return file.text();
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(new Error('Failed to read selected file.'));
    reader.readAsText(file);
  });
};

const SavesModal = ({
  isOpen,
  onClose,
  user,
  onSessionLoaded,
  onCharacterImported = null,
  onOpenOfflineReader = null,
  session = null,
  character = null,
  tapestry = null,
}) => {
  const { t } = useTranslation();
  const uiPrefs = useOptionalUiPreferences();
  const [fallbackIncludeArt, setFallbackIncludeArt] = useState(true);
  const includeArt = uiPrefs ? Boolean(uiPrefs.exportIncludeArt) : fallbackIncludeArt;
  const setIncludeArt = (nextVal) => {
    const clean = Boolean(nextVal);
    if (uiPrefs?.setExportIncludeArt) {
      uiPrefs.setExportIncludeArt(clean);
    } else {
      setFallbackIncludeArt(clean);
    }
  };

  const [saves, setSaves] = useState([]);
  const [limits, setLimits] = useState({
    manualLimit: MAX_MANUAL_SAVES_DEFAULT,
    autosaveLimit: MAX_AUTOSAVES_DEFAULT,
  });
  const [loading, setLoading] = useState(false);
  const [slotName, setSlotName] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [activeTab, setActiveTab] = useState('all'); // 'all' | 'manual' | 'autosave'
  const [busySlot, setBusySlot] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const [confirmState, setConfirmState] = useState(null); // { mode: 'overwrite' | 'delete', slotName }

  const fileInputRef = useRef(null);
  const [importDraft, setImportDraft] = useState(null);
  // { bundle, bundleScenario, activeScenario, scenarioMismatch, createNewCharacter, targetSlotName, charName }

  const activeScenario = useMemo(
    () => String(character?.scenario || session?.scenario || '').trim(),
    [character?.scenario, session?.scenario]
  );

  const fetchSaves = useCallback(async () => {
    if (!user?.user_id) return;
    setLoading(true);
    try {
      const data = await apiCall(`/api/saves/${user.user_id}`);
      setSaves(data.saves || []);
      setLimits({
        manualLimit: Number(data.manual_limit) || MAX_MANUAL_SAVES_DEFAULT,
        autosaveLimit: Number(data.autosave_limit) || MAX_AUTOSAVES_DEFAULT,
      });
    } catch (err) {
      setFeedback({ type: 'error', text: err.message || 'Failed to load save slots' });
    } finally {
      setLoading(false);
    }
  }, [user?.user_id]);

  useEffect(() => {
    if (isOpen) {
      setFeedback(null);
      setConfirmState(null);
      setImportDraft(null);
      setSearchQuery('');
      setActiveTab('all');
      fetchSaves();
    }
  }, [isOpen, fetchSaves]);

  const { manualSaves, autosaveSlots } = useMemo(() => {
    const manual = [];
    const auto = [];
    for (const s of saves) {
      const isAuto = Boolean(
        s?.is_autosave || String(s?.slot_name || '').trim().toLowerCase().startsWith('autosave:')
      );
      if (isAuto) {
        auto.push(s);
      } else {
        manual.push(s);
      }
    }
    return { manualSaves: manual, autosaveSlots: auto };
  }, [saves]);

  const filteredSaves = useMemo(() => {
    const pool =
      activeTab === 'manual' ? manualSaves : activeTab === 'autosave' ? autosaveSlots : saves;
    const q = searchQuery.trim().toLowerCase();
    if (!q) return pool;
    return pool.filter((s) => {
      const fields = [
        s.slot_name,
        s.scene_title,
        s.current_location,
        s.active_quest_title,
        s.narrative_snippet,
        s.autosave_trigger,
        s.scenario_display_name,
        s.scenario,
        s.realm_name,
      ];
      return fields.some((f) => String(f || '').toLowerCase().includes(q));
    });
  }, [saves, manualSaves, autosaveSlots, activeTab, searchQuery]);

  const getTriggerLabel = (trigger) => {
    const trig = String(trigger || 'milestone').toLowerCase();
    if (trig === 'chapter') return t('saves.trigger_chapter', 'Chapter');
    if (trig === 'boss') return t('saves.trigger_boss', 'Boss');
    if (trig === 'realm') return t('saves.trigger_realm', 'Realm');
    if (trig === 'periodic') return t('saves.trigger_periodic', 'Auto-10');
    return t('saves.trigger_milestone', 'Milestone');
  };

  const executeSave = async (nameToSave) => {
    if (!nameToSave) return;
    if (nameToSave.trim().toLowerCase().startsWith('autosave:')) {
      setFeedback({
        type: 'error',
        text: t(
          'saves.reserved_prefix_error',
          'Slot names cannot begin with the reserved "autosave:" prefix.'
        ),
      });
      return;
    }
    setBusySlot(`save:${nameToSave}`);
    setFeedback(null);
    try {
      const res = await apiCall('/api/saves/save', {
        method: 'POST',
        idempotencyKey: createIdempotencyKey(),
        body: JSON.stringify({
          user_id: user.user_id,
          slot_name: nameToSave,
          overwrite: true,
        }),
      });
      setSlotName('');
      setFeedback({
        type: 'success',
        text: t('saves.saved_msg', {
          slot: res.slot_name,
          defaultValue: `Checkpoint "${res.slot_name}" saved!`,
        }),
      });
      await fetchSaves();
    } catch (err) {
      setFeedback({ type: 'error', text: err.message || 'Could not save checkpoint' });
    } finally {
      setBusySlot(null);
    }
  };

  const handleSave = async (e, targetSlot = null) => {
    if (e) e.preventDefault();
    const nameToSave = (targetSlot || slotName || '').trim();
    if (!nameToSave) return;

    if (targetSlot) {
      setConfirmState({ mode: 'overwrite', slotName: targetSlot });
      return;
    }

    await executeSave(nameToSave);
  };

  const handleLoad = async (name) => {
    setBusySlot(`load:${name}`);
    setFeedback(null);
    try {
      const res = await apiCall('/api/saves/load', {
        method: 'POST',
        body: JSON.stringify({
          user_id: user.user_id,
          slot_name: name,
        }),
      });
      if (onSessionLoaded && res.session) {
        onSessionLoaded(res.session);
      }
      onClose();
    } catch (err) {
      setFeedback({ type: 'error', text: err.message || 'Failed to restore checkpoint' });
    } finally {
      setBusySlot(null);
    }
  };

  const executeDelete = async (name) => {
    if (!name) return;
    setBusySlot(`del:${name}`);
    setFeedback(null);
    try {
      await apiCall(`/api/saves/${user.user_id}/${encodeURIComponent(name)}`, {
        method: 'DELETE',
      });
      setFeedback({
        type: 'success',
        text: t('saves.deleted_msg', { slot: name, defaultValue: `Deleted slot "${name}".` }),
      });
      await fetchSaves();
    } catch (err) {
      setFeedback({ type: 'error', text: err.message || 'Failed to delete slot' });
    } finally {
      setBusySlot(null);
    }
  };

  const handleDelete = (name) => {
    setConfirmState({ mode: 'delete', slotName: name });
  };

  const handleConfirmAction = async () => {
    if (!confirmState) return;
    const { mode, slotName: target } = confirmState;
    if (mode === 'overwrite') {
      await executeSave(target);
    } else if (mode === 'delete') {
      await executeDelete(target);
    }
    setConfirmState(null);
  };

  const hasActiveProse = Boolean(
    session &&
      ((Array.isArray(session.history) && session.history.length > 0) ||
        String(session.narrative || '').trim())
  );

  const handleExportActiveMarkdown = () => {
    if (!hasActiveProse) {
      setFeedback({
        type: 'error',
        text: t('saves.export_empty', 'No story prose to export yet.'),
      });
      return;
    }
    const { filename } = downloadChronicleMarkdown(session, { character, tapestry });
    setFeedback({
      type: 'success',
      text: t('saves.export_success', {
        filename,
        defaultValue: `Exported story chronicle (${filename}).`,
      }),
    });
  };

  const handleExportActiveHtml = async () => {
    if (!hasActiveProse) {
      setFeedback({
        type: 'error',
        text: t('saves.export_empty', 'No story prose to export yet.'),
      });
      return;
    }
    setBusySlot('export:active:html');
    try {
      const { filename } = await downloadChronicleHtml(session, {
        character,
        tapestry,
        embedImages: includeArt,
      });
      setFeedback({
        type: 'success',
        text: t('saves.export_success', {
          filename,
          defaultValue: `Exported story chronicle (${filename}).`,
        }),
      });
    } catch (err) {
      setFeedback({ type: 'error', text: err.message || 'HTML export failed' });
    } finally {
      setBusySlot(null);
    }
  };

  const handleExportActiveEpub = async () => {
    if (!session?.id) return;
    setBusySlot('export:active:epub');
    try {
      const incFlag = includeArt ? 1 : 0;
      const { filename } = await downloadChronicleEpub(
        `/api/adventure/${session.id}/export/epub?include_images=${incFlag}`,
        buildChronicleEpubFilename(session)
      );
      setFeedback({
        type: 'success',
        text: t('saves.export_success', {
          filename,
          defaultValue: `Exported story chronicle (${filename}).`,
        }),
      });
    } catch (err) {
      setFeedback({ type: 'error', text: err.message || 'EPUB export failed' });
    } finally {
      setBusySlot(null);
    }
  };

  const handleExportActiveBundle = async () => {
    if (!user?.user_id || !session?.id) return;
    setBusySlot('export:active:json');
    try {
      const { filename } = await downloadPortableSaveBundle(
        `/api/saves/export/${user.user_id}`,
        buildPortableSaveFilename(session)
      );
      setFeedback({
        type: 'success',
        text: t('saves.export_bundle_success', {
          filename,
          defaultValue: `Exported portable save (${filename}).`,
        }),
      });
    } catch (err) {
      setFeedback({ type: 'error', text: err.message || 'Portable save export failed' });
    } finally {
      setBusySlot(null);
    }
  };

  const handleExportSlotBundle = async (slot) => {
    if (!user?.user_id || !slot?.slot_name) return;
    setBusySlot(`export-json:${slot.slot_name}`);
    setFeedback(null);
    try {
      const url = `/api/saves/export/${user.user_id}?slot_name=${encodeURIComponent(slot.slot_name)}`;
      const { filename } = await downloadPortableSaveBundle(url, buildPortableSaveFilename(slot));
      setFeedback({
        type: 'success',
        text: t('saves.export_bundle_success', {
          filename,
          defaultValue: `Exported portable save (${filename}).`,
        }),
      });
    } catch (err) {
      setFeedback({ type: 'error', text: err.message || 'Portable save export failed' });
    } finally {
      setBusySlot(null);
    }
  };

  const handleExportSlotChronicle = async (slot, format) => {
    if (!user?.user_id || !slot?.slot_name) return;
    const encSlot = encodeURIComponent(slot.slot_name);
    setBusySlot(`export-${format}:${slot.slot_name}`);
    setFeedback(null);
    try {
      if (format === 'epub') {
        const incFlag = includeArt ? 1 : 0;
        const { filename } = await downloadChronicleEpub(
          `/api/saves/${user.user_id}/${encSlot}/export/epub?include_images=${incFlag}`,
          buildChronicleEpubFilename(slot)
        );
        setFeedback({
          type: 'success',
          text: t('saves.export_success', {
            filename,
            defaultValue: `Exported story chronicle (${filename}).`,
          }),
        });
      } else {
        const res = await apiCall(`/api/saves/${user.user_id}/${encSlot}/chronicle`);
        const chronSession = res.session || res.chronicle;
        const chronChar = res.character || character;
        const chronTap = res.tapestry || chronSession?.tapestry || null;
        if (format === 'md') {
          const { filename } = downloadChronicleMarkdown(chronSession, {
            character: chronChar,
            tapestry: chronTap,
          });
          setFeedback({
            type: 'success',
            text: t('saves.export_success', {
              filename,
              defaultValue: `Exported story chronicle (${filename}).`,
            }),
          });
        } else {
          const { filename } = await downloadChronicleHtml(chronSession, {
            character: chronChar,
            tapestry: chronTap,
            embedImages: includeArt,
          });
          setFeedback({
            type: 'success',
            text: t('saves.export_success', {
              filename,
              defaultValue: `Exported story chronicle (${filename}).`,
            }),
          });
        }
      }
    } catch (err) {
      setFeedback({ type: 'error', text: err.message || 'Story export failed' });
    } finally {
      setBusySlot(null);
    }
  };

  const handleImportFileSelected = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setFeedback(null);
    try {
      const rawText = await readFileAsText(file);
      const parsed = JSON.parse(rawText);
      if (
        !parsed ||
        typeof parsed !== 'object' ||
        parsed.format !== 'hikayat_save' ||
        parsed.version !== 1 ||
        !parsed.snapshot?.session
      ) {
        throw new Error(
          t(
            'saves.import_invalid_file',
            'Selected file is not a valid Hikayat v1 portable save (.hikayat.json).'
          )
        );
      }
      const bundleScenario = String(
        parsed.snapshot.session.scenario || parsed.scenario || 'fantasy'
      ).trim();
      const scenarioMismatch =
        !activeScenario || activeScenario.toLowerCase() !== bundleScenario.toLowerCase();
      const rawSuggestedSlot = String(
        parsed.slot_name || parsed.snapshot.session.scene_title || 'Imported Save'
      ).trim();
      const cleanSuggested = rawSuggestedSlot.toLowerCase().startsWith('autosave:')
        ? rawSuggestedSlot.replace(/^autosave:/i, 'Imported ')
        : rawSuggestedSlot;

      setImportDraft({
        bundle: parsed,
        bundleScenario,
        activeScenario,
        scenarioMismatch,
        createNewCharacter: scenarioMismatch,
        targetSlotName: cleanSuggested.slice(0, MAX_SLOT_NAME_LEN),
        charName: String(parsed.character_profile?.name || 'Adventurer'),
        sceneTitle: String(parsed.snapshot.session.scene_title || ''),
      });
    } catch (err) {
      setImportDraft(null);
      setFeedback({ type: 'error', text: err.message || 'Could not parse .hikayat.json file.' });
    }
  };

  const handleConfirmImport = async () => {
    if (!importDraft || !user?.user_id) return;
    const mustCreateChar = Boolean(importDraft.scenarioMismatch || importDraft.createNewCharacter);
    setBusySlot('import:bundle');
    setFeedback(null);
    try {
      const res = await apiCall('/api/saves/import', {
        method: 'POST',
        body: JSON.stringify({
          user_id: user.user_id,
          bundle: importDraft.bundle,
          slot_name: (importDraft.targetSlotName || '').trim() || undefined,
          create_new_character: mustCreateChar,
        }),
      });
      setImportDraft(null);
      if (res.created_new_character && onCharacterImported) {
        await onCharacterImported(res);
      }
      await fetchSaves();
      setFeedback({
        type: 'success',
        text: res.created_new_character
          ? t('saves.import_success_new_char', {
              slot: res.slot_name,
              character: res.character_name,
              defaultValue: `Imported "${res.slot_name}" under new hero ${res.character_name}!`,
            })
          : t('saves.import_success', {
              slot: res.slot_name,
              defaultValue: `Imported checkpoint "${res.slot_name}"!`,
            }),
      });
    } catch (err) {
      setFeedback({ type: 'error', text: err.message || 'Failed to import save bundle.' });
    } finally {
      setBusySlot(null);
    }
  };

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={t('saves.title', 'Chronicle Checkpoints')}
      maxWidthClass="max-w-2xl"
    >
      {/* Header */}
      <div className="px-4 py-3.5 border-b border-fantasy-border/35 flex items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <Bookmark size={18} className="text-fantasy-accent shrink-0" />
          <div className="min-w-0">
            <h3 className="font-rpg font-bold text-base text-fantasy-accent truncate">
              {t('saves.title', 'Chronicle Checkpoints')}
            </h3>
            <p className="text-[11px] text-gray-400">
              {t('saves.subtitle_split', {
                manualCount: manualSaves.length,
                manualLimit: limits.manualLimit,
                autoCount: autosaveSlots.length,
                autoLimit: limits.autosaveLimit,
                defaultValue: `Manual ${manualSaves.length}/${limits.manualLimit} · Auto-Checkpoints ${autosaveSlots.length}/${limits.autosaveLimit}`,
              })}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <input
            ref={fileInputRef}
            type="file"
            accept=".json,.hikayat.json,application/json"
            onChange={handleImportFileSelected}
            className="hidden"
            aria-label={t('saves.import_file_input', 'Select .hikayat.json save file')}
          />
          {onOpenOfflineReader && (
            <MotionButton
              type="button"
              onClick={() => {
                onClose();
                onOpenOfflineReader();
              }}
              className="px-2.5 py-1.5 rounded-lg bg-gray-500/15 hover:bg-gray-500/25 text-gray-200 border border-fantasy-border/45 text-[11px] font-semibold flex items-center gap-1.5"
              title={t('offline.reader_title', 'Offline Chronicle Reader')}
            >
              <BookOpen size={12} className="text-fantasy-accent" />
              <span className="hidden sm:inline">{t('offline.open_reader', 'Offline Reader')}</span>
            </MotionButton>
          )}
          <MotionButton
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={busySlot !== null}
            className="px-2.5 py-1.5 rounded-lg bg-fantasy-accent/15 hover:bg-fantasy-accent/25 text-fantasy-accent border border-fantasy-accent/40 text-[11px] font-semibold flex items-center gap-1.5"
          >
            <Upload size={12} />
            <span>{t('saves.import_btn', 'Import .hikayat.json')}</span>
          </MotionButton>
          <MotionButton
            onClick={onClose}
            aria-label={t('common.close', 'Close')}
            className="hk-icon-btn h-8 min-w-8 shrink-0"
          >
            <X size={18} />
          </MotionButton>
        </div>
      </div>

      {/* Create New Save Form */}
      <form onSubmit={handleSave} className="px-4 py-3 border-b border-fantasy-border/35 flex gap-2 shrink-0">
        <input
          type="text"
          maxLength={MAX_SLOT_NAME_LEN}
          value={slotName}
          onChange={(e) => setSlotName(e.target.value)}
          placeholder={t('saves.name_placeholder', 'New checkpoint name (up to 64 chars)...')}
          className="flex-1 min-w-0 bg-fantasy-dark/70 border border-fantasy-border/60 rounded-lg px-3 py-1.5 text-xs text-gray-200 focus:outline-none focus:border-fantasy-accent"
        />
        <MotionButton
          type="submit"
          disabled={!slotName.trim() || busySlot !== null}
          className="px-3 py-1.5 rounded-lg bg-fantasy-accent text-fantasy-dark font-bold text-xs flex items-center gap-1.5 disabled:opacity-40 transition-colors shrink-0"
        >
          <Save size={13} />
          <span>{t('saves.save', 'Save')}</span>
        </MotionButton>
      </form>

      {/* Search, Filter Tabs & Include Art Toggle */}
      <div className="px-4 py-2.5 border-b border-fantasy-border/30 flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div role="tablist" aria-label={t('saves.tabs_label', 'Checkpoint categories')} className="flex items-center gap-1">
          {[
            { id: 'all', label: `${t('saves.tab_all', 'All')} (${saves.length})` },
            { id: 'manual', label: `${t('saves.tab_manual', 'Manual')} (${manualSaves.length})` },
            {
              id: 'autosave',
              label: `${t('saves.tab_autosave', 'Auto-Checkpoints')} (${autosaveSlots.length})`,
            },
          ].map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setActiveTab(tab.id)}
                className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold transition-colors border ${
                  active
                    ? 'bg-fantasy-accent/20 text-fantasy-accent border-fantasy-accent/60'
                    : 'bg-gray-500/10 text-gray-400 border-fantasy-border/30 hover:text-gray-200'
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2 flex-1 min-w-[200px] justify-end">
          <div className="relative flex-1 max-w-[220px]">
            <Search size={12} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={t('saves.search_placeholder', 'Search checkpoints, quests, locations...')}
              aria-label={t('saves.search_placeholder', 'Search checkpoints, quests, locations...')}
              className="w-full bg-fantasy-dark/70 border border-fantasy-border/50 rounded-lg pl-7 pr-2.5 py-1 text-[11px] text-gray-200 focus:outline-none focus:border-fantasy-accent"
            />
          </div>
          <label className="inline-flex items-center gap-1.5 text-[11px] text-gray-300 cursor-pointer select-none shrink-0">
            <input
              type="checkbox"
              checked={includeArt}
              onChange={(e) => setIncludeArt(e.target.checked)}
              className="accent-fantasy-accent rounded cursor-pointer"
            />
            <span>{t('saves.include_scene_art', 'Include Scene Art')}</span>
          </label>
        </div>
      </div>

      {/* Import Bundle Preview Panel */}
      {importDraft && (
        <div className="mx-4 mt-3 p-3 rounded-xl border border-fantasy-accent/45 bg-fantasy-accent/10 space-y-2.5 shrink-0">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h4 className="text-xs font-bold text-fantasy-accent flex items-center gap-1.5">
                <FileJson size={14} />
                <span>{t('saves.import_preview_title', 'Import Portable Save (.hikayat.json)')}</span>
              </h4>
              <p className="text-[11px] text-gray-300 mt-0.5">
                {importDraft.charName} · {importDraft.bundleScenario}
                {importDraft.sceneTitle ? ` · ${importDraft.sceneTitle}` : ''}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setImportDraft(null)}
              aria-label={t('common.cancel', 'Cancel')}
              className="text-gray-400 hover:text-white"
            >
              <X size={14} />
            </button>
          </div>

          {importDraft.scenarioMismatch && (
            <div
              role="alert"
              className="p-2 rounded-lg bg-amber-500/15 border border-amber-500/40 text-[11px] text-amber-200 flex items-start gap-2"
            >
              <AlertTriangle size={14} className="shrink-0 mt-0.5 text-amber-300" />
              <span>
                {importDraft.activeScenario
                  ? t('saves.import_scenario_mismatch', {
                      bundleScenario: importDraft.bundleScenario,
                      activeScenario: importDraft.activeScenario,
                      defaultValue: `Scenario mismatch ("${importDraft.bundleScenario}" vs active "${importDraft.activeScenario}"). Importing as a new character + save slot is required.`,
                    })
                  : t('saves.import_no_active_char_notice', {
                      bundleScenario: importDraft.bundleScenario,
                      defaultValue: `No active character selected for "${importDraft.bundleScenario}". Importing as a new character + save slot is required.`,
                    })}
              </span>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 items-center">
            <input
              type="text"
              maxLength={MAX_SLOT_NAME_LEN}
              value={importDraft.targetSlotName}
              onChange={(e) =>
                setImportDraft((prev) => (prev ? { ...prev, targetSlotName: e.target.value } : prev))
              }
              placeholder={t('saves.import_slot_label', 'Imported slot name')}
              aria-label={t('saves.import_slot_label', 'Imported slot name')}
              className="bg-fantasy-dark/80 border border-fantasy-border/60 rounded-lg px-2.5 py-1.5 text-xs text-gray-200 focus:outline-none focus:border-fantasy-accent"
            />
            <label
              className={`inline-flex items-center gap-2 text-xs font-medium ${
                importDraft.scenarioMismatch ? 'text-amber-200 cursor-not-allowed' : 'text-gray-200 cursor-pointer'
              }`}
            >
              <input
                type="checkbox"
                checked={Boolean(importDraft.scenarioMismatch || importDraft.createNewCharacter)}
                disabled={importDraft.scenarioMismatch}
                onChange={(e) =>
                  setImportDraft((prev) =>
                    prev ? { ...prev, createNewCharacter: e.target.checked } : prev
                  )
                }
                className="accent-fantasy-accent rounded"
              />
              <UserPlus size={13} className="text-fantasy-accent shrink-0" />
              <span>{t('saves.import_as_new_char', 'Import as New Character + Save Slot')}</span>
            </label>
          </div>

          <div className="flex items-center justify-end gap-2">
            <MotionButton
              type="button"
              onClick={() => setImportDraft(null)}
              disabled={busySlot !== null}
              className="px-2.5 py-1 rounded-lg bg-gray-500/15 text-gray-300 text-xs font-semibold"
            >
              {t('common.cancel', 'Cancel')}
            </MotionButton>
            <MotionButton
              type="button"
              onClick={handleConfirmImport}
              disabled={busySlot !== null}
              className="px-3 py-1 rounded-lg bg-fantasy-accent text-fantasy-dark text-xs font-bold flex items-center gap-1.5"
            >
              <Upload size={12} />
              <span>{t('saves.import_confirm', 'Confirm Import')}</span>
            </MotionButton>
          </div>
        </div>
      )}

      {/* Feedback Banner */}
      {feedback && (
        <div
          role={feedback.type === 'error' ? 'alert' : 'status'}
          className={`mx-4 mt-3 p-2.5 rounded-xl border text-xs flex items-center justify-between shrink-0 ${
            feedback.type === 'error'
              ? 'bg-red-500/15 border-red-500/40 text-red-200'
              : 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
          }`}
        >
          <span>{feedback.text}</span>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            className="text-gray-400 hover:text-white"
            aria-label={t('common.close', 'Close')}
          >
            <X size={13} />
          </button>
        </div>
      )}

      {/* Save Slots List */}
      <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain custom-scrollbar px-4 py-2">
        {loading ? (
          <p className="text-center py-8 text-xs text-gray-400 italic">
            {t('saves.loading', 'Loading checkpoints...')}
          </p>
        ) : filteredSaves.length === 0 ? (
          <div className="text-center py-10 text-gray-400">
            <Save size={24} className="mx-auto mb-1.5 opacity-40" />
            <p className="text-xs">
              {saves.length === 0
                ? t('saves.no_saves', 'No saved checkpoints yet.')
                : t('saves.no_filter_matches', 'No checkpoints match your current search or tab.')}
            </p>
            <p className="text-[11px] text-gray-500 mt-1">
              {t('saves.hint', 'Create a checkpoint above to snapshot your current timeline.')}
            </p>
          </div>
        ) : (
          <div className="divide-y divide-fantasy-border/30">
            {filteredSaves.map((slot) => {
              const isAuto = Boolean(
                slot.is_autosave ||
                  String(slot.slot_name || '').trim().toLowerCase().startsWith('autosave:')
              );
              return (
                <div key={slot.id || slot.slot_name} className="py-3 space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        {isAuto && (
                          <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-purple-500/20 border border-purple-500/40 text-[10px] font-bold uppercase text-purple-200 shrink-0">
                            <Sparkles size={10} />
                            <span>{getTriggerLabel(slot.autosave_trigger)}</span>
                          </span>
                        )}
                        <span className="font-bold text-xs text-fantasy-accent truncate">
                          {slot.slot_name}
                        </span>
                      </div>
                      <span className="text-xs font-semibold text-gray-200 block truncate mt-0.5">
                        {slot.scene_title || 'Adventure'}
                      </span>
                    </div>
                    <span className="text-[10px] font-mono text-gray-400 flex items-center gap-1 shrink-0">
                      <Clock size={10} /> {formatSaveDate(slot.saved_at)}
                    </span>
                  </div>

                  {/* Enriched Metadata Chips */}
                  <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                    {slot.turn_count != null && (
                      <span className="px-1.5 py-0.5 rounded bg-gray-500/15 border border-fantasy-border/40 text-gray-200 font-mono">
                        {t('scene.turn_counter', {
                          count: slot.turn_count,
                          defaultValue: `Turn ${slot.turn_count}`,
                        })}
                      </span>
                    )}
                    {(slot.current_day != null || slot.formatted_time) && (
                      slot.saved_season && slot.saved_season_day != null ? (() => {
                        const sMeta = getSeasonMeta(slot.saved_season);
                        const SIcon = sMeta.Icon;
                        const slotDate = formatSeasonDate(
                          {
                            year: slot.saved_year || 1,
                            season: slot.saved_season,
                            day_of_season: slot.saved_season_day,
                          },
                          t,
                          { short: false, includeYear: true }
                        );
                        return (
                          <span
                            data-testid="save-slot-season-chip"
                            className={`px-1.5 py-0.5 rounded border inline-flex items-center gap-1 font-mono ${sMeta.surfaceClass} ${sMeta.borderClass} ${sMeta.accentTextClass}`}
                          >
                            <SIcon size={10} className={sMeta.colorClass} aria-hidden="true" />
                            <span>
                              {slotDate}
                              {slot.formatted_time ? ` · ${slot.formatted_time}` : ''}
                            </span>
                          </span>
                        );
                      })() : (
                        <span className="px-1.5 py-0.5 rounded bg-gray-500/15 border border-fantasy-border/40 text-gray-300 font-mono">
                          {t('scene.day_counter', {
                            count: slot.current_day || 1,
                            defaultValue: `Day ${slot.current_day || 1}`,
                          })}
                          {slot.formatted_time ? ` · ${slot.formatted_time}` : ''}
                        </span>
                      )
                    )}
                    {slot.hp != null && (
                      <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-red-950/50 border border-red-700/40 text-red-200 font-mono">
                        <Heart size={9} />
                        <span>
                          {slot.max_hp != null ? `${slot.hp}/${slot.max_hp}` : slot.hp}
                        </span>
                      </span>
                    )}
                    {slot.gold != null && (
                      <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-950/50 border border-amber-700/40 text-amber-200 font-mono">
                        <Coins size={9} />
                        <span>{slot.gold}g</span>
                      </span>
                    )}
                    {slot.show_realm_badge && slot.realm_name && (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-cyan-950/60 border border-cyan-600/40 font-semibold text-cyan-200">
                        <span aria-hidden="true">🌀</span>
                        <span>{slot.realm_name}</span>
                      </span>
                    )}
                    {slot.active_quest_title && (
                      <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-950/50 border border-emerald-600/40 text-emerald-200 max-w-[220px] truncate">
                        <ScrollText size={9} className="shrink-0" />
                        <span className="truncate">{slot.active_quest_title}</span>
                      </span>
                    )}
                  </div>

                  {slot.current_location && (
                    <div className="text-[11px] text-gray-400 flex items-center gap-1 truncate">
                      <MapPin size={11} className="text-amber-400 shrink-0" />
                      <span className="truncate">{slot.current_location}</span>
                    </div>
                  )}

                  {slot.narrative_snippet && (
                    <p className="text-[11px] text-gray-400 line-clamp-2 italic">
                      "{slot.narrative_snippet}"
                    </p>
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-1.5 pt-1">
                    {/* Slot Storybook & Portable Exports */}
                    <div className="flex flex-wrap items-center gap-1">
                      <MotionButton
                        type="button"
                        onClick={() => handleExportSlotBundle(slot)}
                        disabled={busySlot !== null}
                        title={t('saves.export_hikayat_json_tooltip', 'Export portable .hikayat.json save')}
                        className="px-2 py-1 rounded-lg bg-gray-500/10 hover:bg-gray-500/20 text-gray-300 border border-fantasy-border/35 text-[10px] font-semibold flex items-center gap-1"
                      >
                        <FileJson size={10} />
                        <span>.hikayat.json</span>
                      </MotionButton>
                      <MotionButton
                        type="button"
                        onClick={() => handleExportSlotChronicle(slot, 'md')}
                        disabled={busySlot !== null}
                        title={t('saves.export_md', 'Export Story (.md)')}
                        className="px-1.5 py-1 rounded-lg bg-gray-500/10 hover:bg-gray-500/20 text-gray-300 border border-fantasy-border/35 text-[10px] font-semibold"
                      >
                        .md
                      </MotionButton>
                      <MotionButton
                        type="button"
                        onClick={() => handleExportSlotChronicle(slot, 'html')}
                        disabled={busySlot !== null}
                        title={t('saves.export_html', 'Illustrated HTML (Print-PDF)')}
                        className="px-1.5 py-1 rounded-lg bg-gray-500/10 hover:bg-gray-500/20 text-gray-300 border border-fantasy-border/35 text-[10px] font-semibold"
                      >
                        .html
                      </MotionButton>
                      <MotionButton
                        type="button"
                        onClick={() => handleExportSlotChronicle(slot, 'epub')}
                        disabled={busySlot !== null}
                        title={t('saves.export_epub', 'Export EPUB (.epub)')}
                        className="px-1.5 py-1 rounded-lg bg-gray-500/10 hover:bg-gray-500/20 text-gray-300 border border-fantasy-border/35 text-[10px] font-semibold"
                      >
                        .epub
                      </MotionButton>
                    </div>

                    {/* Restore / Overwrite / Delete */}
                    <div className="flex items-center gap-1.5">
                      {!isAuto && session && (
                        <MotionButton
                          onClick={(e) => handleSave(e, slot.slot_name)}
                          disabled={busySlot !== null}
                          className="px-2 py-1 rounded-lg bg-gray-500/15 hover:bg-gray-500/25 text-gray-200 border border-fantasy-border/40 text-[10px] font-semibold uppercase flex items-center gap-1"
                          title={t('saves.overwrite_tooltip', 'Overwrite this slot')}
                        >
                          <Save size={11} /> {t('saves.overwrite', 'Overwrite')}
                        </MotionButton>
                      )}
                      <MotionButton
                        onClick={() => handleLoad(slot.slot_name)}
                        disabled={busySlot !== null}
                        className="px-2.5 py-1 rounded-lg bg-fantasy-accent/20 hover:bg-fantasy-accent/30 text-fantasy-accent border border-fantasy-accent/50 text-[10px] font-bold uppercase flex items-center gap-1"
                      >
                        <RotateCcw size={11} /> {t('saves.restore', 'Restore')}
                      </MotionButton>
                      <MotionButton
                        onClick={() => handleDelete(slot.slot_name)}
                        disabled={busySlot !== null}
                        className="p-1 text-gray-400 hover:text-red-400 transition-colors"
                        title={t('saves.delete_tooltip', 'Delete Checkpoint')}
                        aria-label={`${t('saves.delete', 'Delete')} ${slot.slot_name}`}
                      >
                        <Trash2 size={13} />
                      </MotionButton>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {session && (
        <div className="px-4 py-3 border-t border-fantasy-border/35 flex flex-wrap items-center justify-between gap-2 shrink-0">
          <span className="text-[11px] text-gray-400 truncate">
            {t('saves.export_bar_label', 'Export current chronicle or portable save:')}
          </span>
          <div className="flex flex-wrap items-center gap-1.5">
            <MotionButton
              type="button"
              onClick={handleExportActiveMarkdown}
              disabled={busySlot !== null}
              className="hk-btn hk-btn-ghost h-8 px-2.5 text-xs text-fantasy-accent border border-fantasy-accent/40"
              title={t('saves.export_tooltip', 'Download chronicle narrative as clean Markdown')}
            >
              <FileText size={13} />
              <span>.md</span>
            </MotionButton>
            <MotionButton
              type="button"
              onClick={handleExportActiveHtml}
              disabled={busySlot !== null}
              className="hk-btn hk-btn-ghost h-8 px-2.5 text-xs text-fantasy-accent border border-fantasy-accent/40"
              title={t('saves.export_html', 'Illustrated HTML (Print-PDF)')}
            >
              <Printer size={13} />
              <span>{t('saves.export_html_short', 'HTML / PDF')}</span>
            </MotionButton>
            <MotionButton
              type="button"
              onClick={handleExportActiveEpub}
              disabled={busySlot !== null}
              className="hk-btn hk-btn-ghost h-8 px-2.5 text-xs text-fantasy-accent border border-fantasy-accent/40"
              title={t('saves.export_epub', 'Export EPUB (.epub)')}
            >
              <BookOpen size={13} />
              <span>.epub</span>
            </MotionButton>
            <MotionButton
              type="button"
              onClick={handleExportActiveBundle}
              disabled={busySlot !== null}
              className="hk-btn hk-btn-ghost h-8 px-2.5 text-xs text-gray-200 border border-fantasy-border/50"
              title={t('saves.export_hikayat_json_tooltip', 'Export portable .hikayat.json save')}
            >
              <Download size={13} />
              <span>.hikayat.json</span>
            </MotionButton>
          </div>
        </div>
      )}

      <ConfirmDialog
        isOpen={Boolean(confirmState)}
        onClose={() => setConfirmState(null)}
        onConfirm={handleConfirmAction}
        busy={busySlot !== null}
        tone={confirmState?.mode === 'overwrite' ? 'accent' : 'danger'}
        title={
          confirmState?.mode === 'overwrite'
            ? t('saves.confirm_overwrite_title', 'Overwrite Checkpoint?')
            : t('saves.confirm_delete_title', 'Delete Checkpoint?')
        }
        message={
          confirmState?.mode === 'overwrite'
            ? t('saves.confirm_overwrite_msg', {
                slot: confirmState?.slotName || '',
                defaultValue: `Overwrite saved checkpoint "${confirmState?.slotName || ''}" with your current progress?`,
              })
            : t('saves.confirm_delete_msg', {
                slot: confirmState?.slotName || '',
                defaultValue: `Permanently delete saved checkpoint "${confirmState?.slotName || ''}"?`,
              })
        }
        confirmLabel={
          confirmState?.mode === 'overwrite'
            ? t('saves.overwrite', 'Overwrite')
            : t('saves.delete', 'Delete')
        }
      />
    </AcrylicModal>
  );
};

export default SavesModal;
