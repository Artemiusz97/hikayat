import { lazy, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Archive,
  ArrowRight,
  Award,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Circle,
  Coins,
  Compass,
  FileSearch,
  GraduationCap,
  MapPin,
  ShieldAlert,
  Sparkles,
  Trash2,
  User,
} from 'lucide-react';
import {
  cleanProseLocations,
  formatCleanLocation,
  formatFullLocationPath,
} from '../../../utils/locationFormat';
import { LazyMount } from '../../Common/MotionPrimitives';
import {
  HIDDEN_STATUSES,
  HeatMeterPips,
  LegacySubObjectives,
  SituationObjectives,
  extractQuestHeat,
  hasSituationOrStructured,
} from './QuestObjectivesSection';
import CaseboardTab from './CaseboardTab';
import ArchiveTab from './ArchiveTab';
import { formatScenarioCurrency } from '../../../utils/currency';

const ChronicleTapestryModal = lazy(() => import('../../Modals/ChronicleTapestryModal'));

const extractPrimaryQuestLocation = (questObj) => {
  if (!questObj || typeof questObj !== 'object') return '';
  if (questObj.target_location && questObj.target_location !== 'Hidden Lair') {
    return String(questObj.target_location).trim();
  }
  const sitObjs = Array.isArray(questObj?.situation?.objectives)
    ? questObj.situation.objectives
    : [];
  for (const obj of sitObjs) {
    if (!obj || obj.is_discovered === false) continue;
    const objStat = String(obj.status || 'active').trim().toLowerCase();
    if (['completed', 'done', 'failed', 'bypassed', 'locked', 'hidden'].includes(objStat)) {
      continue;
    }
    for (const ld of Array.isArray(obj.leads) ? obj.leads : []) {
      if (!ld || ld.is_discovered === false) continue;
      const ldStat = String(ld.status || 'open').trim().toLowerCase();
      if (['claimed', 'completed', 'burned', 'cold', 'closed', 'hidden', 'locked', 'undiscovered'].includes(ldStat)) {
        continue;
      }
      if (ld.location && ld.location !== 'Hidden Lair') {
        return String(ld.location).trim();
      }
    }
  }
  return '';
};

const QuestLogPanel = ({
  codexHook,
  onRefreshCharacter,
  character = null,
  session = null,
  scenario = null,
  onOpenWorldMap,
  targetSubTab = null,
  targetSubTabPulse = 0,
  onConsumeTargetSubTab = null,
}) => {
  const { t } = useTranslation();
  const effScenario = scenario || session?.scenario || character?.scenario || 'fantasy';
  const {
    quests = [],
    activeStoryQuest,
    clues = [],
    currentChapter = 1,
    campaignSpine = null,
    chapterDigest = [],
    campaignPhase = 'chapter_active',
    chapterBridge = null,
    loading,
    bountyAction,
    deduceClues,
    chooseEpilogue,
  } = codexHook;

  const [subTab, setSubTab] = useState('story'); // 'story' | 'caseboard' | 'history'
  const [historyFilter, setHistoryFilter] = useState('all'); // 'all' | 'story' | 'Completed' | 'Failed' | 'Abandoned'
  const [busyAction, setBusyAction] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const [isStoryExpanded, setIsStoryExpanded] = useState(true);
  const [isAcademicExpanded, setIsAcademicExpanded] = useState(true);
  const [showPrologueTip, setShowPrologueTip] = useState(false);
  const [expandedSideQuests, setExpandedSideQuests] = useState({});
  const [tapestryModalOpen, setTapestryModalOpen] = useState(false);

  // Caseboard states
  const [selectedSuspect, setSelectedSuspect] = useState('__all__');
  const [clueAId, setClueAId] = useState('');
  const [clueBId, setClueBId] = useState('');

  useEffect(() => {
    setSelectedSuspect('__all__');
    setClueAId('');
    setClueBId('');
    setShowPrologueTip(false);
    setFeedback(null);
  }, [session?.id]);

  const tabRefs = useRef({});
  const lastHandledSubTabPulseRef = useRef(0);

  useEffect(() => {
    if (
      !targetSubTab ||
      targetSubTabPulse <= 0 ||
      targetSubTabPulse === lastHandledSubTabPulseRef.current
    ) {
      return;
    }
    const mappedTab =
      targetSubTab === 'bounties'
        ? 'story'
        : targetSubTab === 'campaign'
          ? 'history'
          : targetSubTab;
    if (!['story', 'caseboard', 'history'].includes(mappedTab)) {
      return;
    }
    lastHandledSubTabPulseRef.current = targetSubTabPulse;
    setSubTab(mappedTab);
    if (mappedTab === 'caseboard') {
      setSelectedSuspect('__all__');
    }
    onConsumeTargetSubTab?.();
  }, [targetSubTab, targetSubTabPulse, onConsumeTargetSubTab]);

  // Group quests by type/status
  const academicMainQuest =
    (quests || []).find((q) => {
      const qType = (q?.quest_type || '').toLowerCase();
      return (
        (qType === 'academic main quest' || String(q?.quest_id || '').toLowerCase().startsWith('acad_main_')) &&
        q?.status === 'Active'
      );
    }) || null;

  const sideQuests = (quests || []).filter((q) => {
    const qType = (q.quest_type || '').toLowerCase();
    const isStory =
      Boolean(q.is_story_quest) ||
      qType === 'story' ||
      qType === 'story quest' ||
      (activeStoryQuest && q.quest_id === activeStoryQuest.quest_id);
    const isAcademicMain =
      qType === 'academic main quest' ||
      String(q?.quest_id || '').toLowerCase().startsWith('acad_main_');
    return !isStory && !isAcademicMain && q.status === 'Active';
  });

  const academicsHud =
    session?.academics_hud && session.academics_hud.is_active ? session.academics_hud : null;

  // Show only the current active term for the Academic Main Quest
  const rawAcademicSubs = academicMainQuest?.sub_objectives || academicMainQuest?.stages || [];
  const activeAcademicTerm =
    rawAcademicSubs.find((so) => so && typeof so === 'object' && String(so.status || '').toLowerCase() === 'active') ||
    rawAcademicSubs.find((so) => so && typeof so === 'object' && !so.completed) ||
    rawAcademicSubs[0] ||
    null;

  const academicTermDisplaySubs = (() => {
    if (!activeAcademicTerm) return [];
    const baseLabel = cleanProseLocations(
      activeAcademicTerm.label || activeAcademicTerm.text || activeAcademicTerm.stage_label || ''
    );
    let enrichedText = baseLabel;
    if (academicsHud?.is_exam_day) {
      enrichedText = `${baseLabel} · ${t('quests.academic_exam_today', 'Exam Day today')}`;
    } else if (
      Number.isFinite(Number(academicsHud?.days_until_exam)) &&
      Number(academicsHud.days_until_exam) > 0
    ) {
      enrichedText = `${baseLabel} · ${t('quests.academic_days_to_exam', {
        count: Number(academicsHud.days_until_exam),
        defaultValue: `${Number(academicsHud.days_until_exam)}d to exams`,
      })}`;
    }
    const targetLoc =
      activeAcademicTerm.target_location || academicMainQuest?.target_location || '';
    return [
      {
        ...activeAcademicTerm,
        label: enrichedText,
        text: enrichedText,
        target_location: targetLoc,
        status: 'active',
        completed: false,
      },
    ];
  })();

  const archivedQuests = (quests || []).filter((q) =>
    ['Completed', 'Failed', 'Abandoned'].includes(q.status)
  );

  // Active story quest presentation state
  const isPrologueActive =
    campaignPhase === 'prologue' || Boolean(activeStoryQuest?.is_prologue);
  const isAftermathActive = campaignPhase === 'chapter_aftermath';
  const displayedStoryQuest =
    isPrologueActive && activeStoryQuest
      ? {
          ...activeStoryQuest,
          optional_objectives: [],
          situation: activeStoryQuest.situation
            ? {
                ...activeStoryQuest.situation,
                objectives: (activeStoryQuest.situation.objectives || []).map((obj) => ({
                  ...obj,
                  alternates: [],
                })),
                heat: { enabled: false, filled: 0, max_segments: 6 },
              }
            : activeStoryQuest.situation,
          fow_dossier: activeStoryQuest.fow_dossier
            ? {
                ...activeStoryQuest.fow_dossier,
                alert_level: 0,
                optional_objectives: [],
                leads: Array.isArray(activeStoryQuest.fow_dossier.leads)
                  ? activeStoryQuest.fow_dossier.leads.filter((ld) => !ld?.is_optional)
                  : activeStoryQuest.fow_dossier.leads,
                threat_clock: null,
              }
            : activeStoryQuest.fow_dossier,
        }
      : activeStoryQuest;

  const hasStructuredStory = hasSituationOrStructured(displayedStoryQuest);
  const storyHeat = extractQuestHeat(displayedStoryQuest);
  const hasStoryRewards = Boolean(
    activeStoryQuest?.reward_xp || activeStoryQuest?.reward_gold
  );
  const climaxLoc = activeStoryQuest?.climax_ready
    ? String(activeStoryQuest.climax_location || activeStoryQuest.target_location || '').trim()
    : '';
  const hasSituationLeadForClimax = Boolean(
    climaxLoc &&
      Array.isArray(displayedStoryQuest?.situation?.objectives) &&
      displayedStoryQuest.situation.objectives.some((obj) => {
        if (!obj || obj.is_discovered === false) return false;
        const objStat = String(obj.status || 'active').trim().toLowerCase();
        if (['completed', 'done', 'failed', 'bypassed', 'locked', 'hidden'].includes(objStat)) {
          return false;
        }
        const cleanClimax = formatCleanLocation(climaxLoc).toLowerCase();
        return (Array.isArray(obj.leads) ? obj.leads : []).some((ld) => {
          if (!ld || ld.is_discovered === false) return false;
          const ldStat = String(ld.status || 'open').trim().toLowerCase();
          if (
            ['claimed', 'completed', 'burned', 'cold', 'closed', 'hidden', 'locked', 'undiscovered'].includes(
              ldStat
            )
          ) {
            return false;
          }
          const ldLoc = String(ld.location || '').trim();
          const ldDisplay = String(ld.location_display || '').trim();
          return Boolean(
            (ldLoc && ldLoc.toLowerCase() === climaxLoc.toLowerCase()) ||
              (ldLoc && cleanClimax && formatCleanLocation(ldLoc).toLowerCase() === cleanClimax) ||
              (ldDisplay && cleanClimax && ldDisplay.toLowerCase() === cleanClimax)
          );
        });
      })
  );
  const subObjectives = activeStoryQuest?.sub_objectives || activeStoryQuest?.stages || [];

  // Extract unique linked suspects from clues + compiled QuestDossier suspect pools
  const suspectPoolFromDossiers = [
    ...(activeStoryQuest?.fow_dossier?.suspect_pool || []),
    ...sideQuests.flatMap((q) => q?.fow_dossier?.suspect_pool || []),
  ];
  const suspects = Array.from(
    new Set([
      ...(clues || [])
        .map((c) => (typeof c === 'object' && c.linked_npc ? c.linked_npc.trim() : ''))
        .filter(Boolean),
      ...suspectPoolFromDossiers.map((s) => String(s || '').trim()).filter(Boolean),
    ])
  ).sort();

  const toggleSideQuest = (id, currentExpanded) => {
    setExpandedSideQuests((prev) => ({ ...prev, [id]: !currentExpanded }));
  };

  const handleBountyContract = async (questId, action) => {
    if (!bountyAction || busyAction) return;
    setBusyAction(`${action}:${questId}`);
    setFeedback(null);
    try {
      const res = await bountyAction(questId, action);
      if (onRefreshCharacter && res?.status === 'Failed') {
        onRefreshCharacter();
      }
      setFeedback({
        type: res?.status === 'Failed' ? 'warn' : 'ok',
        text: res?.message || t('quests.bounty_updated', 'Contract updated.'),
      });
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err?.message || t('quests.bounty_update_failed', 'Failed to update contract.'),
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleEpilogueDecision = async (choiceId) => {
    if (!chooseEpilogue || busyAction) return;
    setBusyAction(`epilogue:${choiceId}`);
    setFeedback(null);
    try {
      await chooseEpilogue(choiceId);
      setFeedback({
        type: 'ok',
        text:
          choiceId === 'archive'
            ? t('quests.campaign_archived_ok', 'Campaign archived to Hall of Legends!')
            : t('quests.endless_unlocked_ok', 'Endless Living World unlocked!'),
      });
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err?.message || t('quests.epilogue_failed', 'Could not resolve epilogue.'),
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleSynthesizeDeduction = async () => {
    if (!deduceClues || !clueAId || busyAction) return;
    setBusyAction('deduce');
    setFeedback(null);
    try {
      const res = await deduceClues(clueAId, clueBId || null);
      if (res?.is_valid) {
        if (res.partial_corroboration) {
          setFeedback({
            type: 'info',
            title: `🔎 ${res.title || t('quests.corroboration_confirmed', 'Trail Corroborated')}`,
            text:
              res.detail_text ||
              t(
                'quests.partial_corroboration_hint',
                'Both Key Clues align. Pair one with an Optional or Bonus Lead to unlock the Breakthrough.'
              ),
          });
        } else {
          setFeedback({
            type: 'ok',
            title: `⚡ ${res.title || 'Breakthrough Synthesized!'} (+${res.xp_awarded || 50} XP)`,
            text: res.detail_text,
          });
          setClueAId('');
          setClueBId('');
        }
        if (onRefreshCharacter) onRefreshCharacter();
      } else {
        setFeedback({
          type: 'warn',
          title: t('quests.no_connection_title', 'No Logical Connection Found'),
          text: res?.detail_text || t('quests.no_connection_desc', 'These two leads do not share a corroborating link yet.'),
        });
      }
    } catch (err) {
      setFeedback({ type: 'error', text: err.message || 'Deduction check failed.' });
    } finally {
      setBusyAction(null);
    }
  };

  const questTabs = [
    {
      id: 'story',
      icon: Compass,
      label: t('quests.tab_active', 'Active'),
      fullLabel: t('quests.active', 'Active'),
    },
    {
      id: 'caseboard',
      icon: FileSearch,
      label: t('quests.tab_caseboard', 'Caseboard'),
      fullLabel: t('quests.caseboard', 'Caseboard'),
      badge: clues.length > 0 ? clues.length : null,
      badgeTone: 'bg-cyan-500/25 text-cyan-200',
    },
    {
      id: 'history',
      icon: Archive,
      label: t('quests.tab_archive', 'Archive'),
      fullLabel: t('quests.history_tab', 'Archive'),
    },
  ];

  const selectQuestTab = (tabId, focusTarget = false) => {
    setSubTab(tabId);
    setFeedback(null);
    const targetEl = tabRefs.current[tabId];
    if (targetEl) {
      if (focusTarget) targetEl.focus();
      targetEl.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    }
  };

  const handleTabKeyDown = (e, idx) => {
    let nextIdx = null;
    if (e.key === 'ArrowRight') nextIdx = (idx + 1) % questTabs.length;
    else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + questTabs.length) % questTabs.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = questTabs.length - 1;
    if (nextIdx !== null) {
      e.preventDefault();
      selectQuestTab(questTabs[nextIdx].id, true);
    }
  };

  return (
    <div className="flex flex-col gap-2 min-w-0">
      <LazyMount open={tapestryModalOpen}>
        <ChronicleTapestryModal
          isOpen={tapestryModalOpen}
          onClose={() => setTapestryModalOpen(false)}
          tapestry={campaignSpine?.chronicle_tapestry}
          epilogueReady={Boolean(campaignSpine?.epilogue_ready)}
          busyAction={busyAction}
          onChooseEpilogue={handleEpilogueDecision}
        />
      </LazyMount>

      {/* Single-Row 3-Tab Bar */}
      <div
        role="tablist"
        aria-label={t('quests.journal', 'Quest Journal')}
        className="hk-quest-tabs"
      >
        {questTabs.map((tab, idx) => {
          const Icon = tab.icon;
          const isSelected = subTab === tab.id;
          return (
            <button
              key={tab.id}
              ref={(el) => {
                tabRefs.current[tab.id] = el;
              }}
              type="button"
              role="tab"
              id={`quest-tab-${tab.id}`}
              aria-selected={isSelected}
              tabIndex={isSelected ? 0 : -1}
              onClick={() => selectQuestTab(tab.id, false)}
              onKeyDown={(e) => handleTabKeyDown(e, idx)}
              title={tab.fullLabel}
              className="hk-quest-tab"
            >
              <span className="relative inline-flex items-center justify-center">
                <Icon size={14} className="shrink-0" aria-hidden="true" />
                {tab.badge && (
                  <span
                    className={`absolute -top-1.5 -right-2.5 min-w-[0.95rem] h-[0.95rem] px-1 rounded-full text-[11px] font-mono font-bold leading-[0.95rem] text-center ${tab.badgeTone}`}
                  >
                    {tab.badge}
                  </span>
                )}
              </span>
              <span className="block max-w-full text-center break-words leading-tight">
                {tab.label}
              </span>
            </button>
          );
        })}
      </div>

      {/* Feedback Banner */}
      {feedback && (
        <div
          className={`p-2.5 rounded-xl text-xs border space-y-1 ${
            feedback.type === 'error'
              ? 'bg-red-950/60 border-red-800/60 text-red-200'
              : feedback.type === 'warn'
                ? 'bg-amber-950/60 border-amber-700/60 text-amber-200'
                : feedback.type === 'info'
                  ? 'bg-sky-950/60 border-sky-700/60 text-sky-200'
                  : 'bg-emerald-950/60 border-emerald-700/60 text-emerald-200'
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="font-bold">
              {feedback.title || (feedback.type === 'error' ? t('common.alert', 'Alert') : t('common.update', 'Update'))}
            </span>
            <button
              type="button"
              onClick={() => setFeedback(null)}
              className="text-[11px] text-gray-200 hover:text-white px-1"
              aria-label={t('common.close', 'Close')}
            >
              ✕
            </button>
          </div>
          <p className="text-xs leading-snug hk-quest-prose">{feedback.text}</p>
        </div>
      )}

      {loading && !activeStoryQuest && quests.length === 0 ? (
        <p className="text-xs text-gray-300 italic text-center py-8">
          {t('quests.loading_journal', 'Consulting journal...')}
        </p>
      ) : (
        <div role="tabpanel" aria-labelledby={`quest-tab-${subTab}`} className="space-y-3 min-w-0">
          {/* TAB 1: ACTIVE STORY, ACADEMIC & CONTRACTS */}
          {subTab === 'story' && (
            <>
              {/* Compact Endgame / Epilogue Banners (shown ONLY when triggered) */}
              {campaignSpine?.fallen_world &&
                !campaignSpine?.epilogue_ready &&
                !campaignSpine?.campaign_archived && (
                  <div className="bg-rose-950/50 border border-rose-600/60 rounded-xl p-3 space-y-1 text-xs text-rose-100">
                    <strong className="uppercase tracking-wider text-rose-200 block">
                      {t('quests.fallen_world_ch11_active', 'Fallen World — Chapter 11 Underground Resistance')}
                    </strong>
                    <p className="text-xs leading-snug text-rose-100 hk-quest-prose">
                      {t(
                        'quests.fallen_world_ch11_desc',
                        'Chapter 10 ended in defeat, plunging the realm into shadow. Protect your inner circle and forge the resistance in this playable epilogue!'
                      )}
                    </p>
                  </div>
                )}

              {campaignSpine?.campaign_game_over && (
                <div className="bg-red-950/55 border border-red-600/60 rounded-xl p-3 space-y-1 text-xs text-red-100">
                  <strong className="uppercase tracking-wider text-red-200 block">
                    {t('quests.fallen_world', 'Fallen World — Chapter 10 Climax Defeat')}
                  </strong>
                  <p className="text-xs leading-snug hk-quest-prose">
                    {t(
                      'quests.fallen_world_ch10_desc',
                      'The campaign mastermind triumphed in the Chapter 10 finale. Load a prior checkpoint or begin a new legend.'
                    )}
                  </p>
                </div>
              )}

              {campaignSpine?.epilogue_ready && (
                <div className="bg-amber-950/40 border border-amber-500/60 rounded-xl p-3 space-y-2 text-xs text-amber-100">
                  <strong className="uppercase tracking-wider text-amber-200 block">
                    {t('quests.epilogue_ready', 'Chapter 11 Playable Epilogue Ready')}
                  </strong>
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <button
                      type="button"
                      disabled={Boolean(busyAction)}
                      onClick={() => handleEpilogueDecision('archive')}
                      className="flex-1 min-w-[9rem] py-1.5 px-2.5 rounded-lg bg-fantasy-accent/25 hover:bg-fantasy-accent/40 text-amber-100 border border-fantasy-accent/60 text-xs font-bold transition-colors cursor-pointer"
                    >
                      {t('quests.epilogue_archive', 'Archive Campaign')}
                    </button>
                    <button
                      type="button"
                      disabled={Boolean(busyAction)}
                      onClick={() => handleEpilogueDecision('endless')}
                      className="flex-1 min-w-[9rem] py-1.5 px-2.5 rounded-lg bg-emerald-950/60 hover:bg-emerald-900/70 text-emerald-200 border border-emerald-600/60 text-xs font-bold transition-colors cursor-pointer"
                    >
                      {t('quests.epilogue_endless', 'Continue in Endless World')}
                    </button>
                  </div>
                </div>
              )}

              {isAftermathActive && (
                <div
                  data-testid="chapter-aftermath-card"
                  className="rounded-xl border border-amber-400/45 bg-amber-950/25 px-3 py-2.5 space-y-1.5"
                >
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <Award size={14} className="text-amber-300 shrink-0" aria-hidden="true" />
                    <h4 className="font-rpg font-bold text-xs leading-snug text-amber-200 break-words">
                      {chapterBridge?.is_from_prologue
                        ? t('quests.prologue_concluded_aftermath', 'Prologue Concluded — Aftermath')
                        : t('quests.chapter_concluded_aftermath', {
                            chapter: chapterBridge?.from_chapter || currentChapter || 1,
                            defaultValue: `Chapter ${chapterBridge?.from_chapter || currentChapter || 1} Concluded — Aftermath`,
                          })}
                    </h4>
                  </div>
                  {chapterBridge?.fallout_summary && (
                    <p className="text-xs text-gray-100 leading-relaxed break-words hk-quest-prose">
                      {cleanProseLocations(chapterBridge.fallout_summary)}
                    </p>
                  )}
                  {chapterBridge?.inciting_teaser && (
                    <p className="text-xs text-amber-200 leading-snug break-words hk-quest-prose">
                      <span className="font-semibold uppercase tracking-wider text-[11px] text-amber-300 mr-1">
                        {t('quests.aftermath_next_lead', 'Emerging Lead')}:
                      </span>
                      {cleanProseLocations(chapterBridge.inciting_teaser)}
                    </p>
                  )}
                </div>
              )}

              {activeStoryQuest ? (
                <div className="hk-flat-section border border-fantasy-accent/35 rounded-xl overflow-hidden">
                  <button
                    type="button"
                    onClick={() => setIsStoryExpanded((prev) => !prev)}
                    aria-expanded={isStoryExpanded}
                    className="w-full px-3 py-2.5 text-left flex justify-between items-start gap-2 group cursor-pointer"
                  >
                    <div className="min-w-0 flex-1 space-y-1.5">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="hk-chip text-[11px] bg-fantasy-accent/20 text-fantasy-accent font-bold uppercase border border-fantasy-accent/35 tracking-wider">
                          {t('quests.main_story_badge', 'Main Story')}
                        </span>
                        {isPrologueActive ? (
                          <span
                            data-testid="prologue-badge"
                            className="hk-chip text-[11px] bg-amber-950/70 text-amber-200 font-bold uppercase border border-amber-500/45 tracking-wider leading-snug"
                          >
                            {t('quests.prologue_badge', 'Prologue')}
                          </span>
                        ) : (
                          (activeStoryQuest.chapter || currentChapter) && (
                            <span className="text-[11px] text-gray-300 font-mono">
                              {t('quests.chapter_n', {
                                chapter: activeStoryQuest.chapter || currentChapter,
                                defaultValue: `Chapter ${activeStoryQuest.chapter || currentChapter}`,
                              })}
                            </span>
                          )
                        )}
                        {activeStoryQuest.climax_ready && (
                          <span className="hk-chip text-[11px] bg-rose-950/80 text-rose-200 font-bold uppercase border border-rose-600/60">
                            🔥 {t('quests.climax_ready', 'Climax Ready!')}
                          </span>
                        )}
                        {(activeStoryQuest.is_peak_chapter || activeStoryQuest?.fow_dossier?.is_peak_chapter) && (
                          <span className="hk-chip text-[11px] bg-rose-950/75 text-rose-200 font-bold uppercase border border-rose-600/50">
                            ⚡ {t('quests.peak_chapter', 'Peak Set-Piece')}
                          </span>
                        )}
                      </div>
                      <h4 className="font-rpg font-bold text-sm leading-snug text-gray-100 group-hover:text-fantasy-accent transition-colors">
                        {cleanProseLocations(activeStoryQuest.title || 'The Unfolding Journey')}
                      </h4>
                    </div>

                    <span className="p-1 rounded-md text-gray-400 group-hover:text-fantasy-accent transition-colors shrink-0 mt-0.5">
                      {isStoryExpanded ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                    </span>
                  </button>

                  {isPrologueActive && (
                    <div className="border-t border-amber-400/25 bg-amber-950/20">
                      <button
                        type="button"
                        data-testid="prologue-tip-toggle"
                        aria-expanded={showPrologueTip}
                        onClick={() => setShowPrologueTip((prev) => !prev)}
                        className="w-full px-3 py-1.5 flex items-center justify-between gap-2 text-left text-xs text-amber-200 hover:text-amber-100 cursor-pointer"
                      >
                        <span className="flex items-center gap-1.5 min-w-0 leading-snug break-words">
                          <Sparkles size={12} className="text-amber-300 shrink-0" aria-hidden="true" />
                          <span>{t('quests.prologue_tip_title', 'Prologue — Opening beat before Chapter 1')}</span>
                        </span>
                        {showPrologueTip ? (
                          <ChevronDown size={13} className="shrink-0 text-amber-300" aria-hidden="true" />
                        ) : (
                          <ChevronRight size={13} className="shrink-0 text-amber-300" aria-hidden="true" />
                        )}
                      </button>
                      {showPrologueTip && (
                        <p
                          data-testid="prologue-tip-body"
                          className="px-3 pb-2 text-xs text-amber-100 leading-snug break-words hk-quest-prose"
                        >
                          {t(
                            'quests.prologue_tip_body',
                            'Complete this opening beat to unlock the Bounty Board and side contracts.'
                          )}
                        </p>
                      )}
                    </div>
                  )}

                  {!isStoryExpanded && (
                    <button
                      type="button"
                      onClick={() => setIsStoryExpanded(true)}
                      className="w-full px-3 py-2 flex items-center justify-between text-xs text-gray-300 italic border-t border-white/[0.06] text-left cursor-pointer"
                    >
                      <span className="truncate">
                        {cleanProseLocations(
                          activeStoryQuest.objective || 'Tap to view objectives, locations, and rewards.'
                        )}
                      </span>
                      <span className="text-[11px] text-fantasy-accent not-italic font-semibold shrink-0 ml-2">
                        {t('quests.expand', 'Expand ▾')}
                      </span>
                    </button>
                  )}

                  {isStoryExpanded && (
                    <div>
                      {!hasStructuredStory && activeStoryQuest.objective && (
                        <p className="px-3 py-2.5 border-t border-white/[0.07] text-xs text-gray-200 leading-relaxed hk-quest-prose">
                          {cleanProseLocations(activeStoryQuest.objective)}
                        </p>
                      )}

                      {activeStoryQuest.climax_ready && climaxLoc && !hasSituationLeadForClimax && (
                        <div className="border-t border-white/[0.07] border-l-2 border-l-rose-500 bg-rose-950/30 px-3 py-2 flex items-start justify-between gap-2 text-xs text-rose-100">
                          <div className="flex items-start gap-1.5 min-w-0 flex-1">
                            <MapPin size={13} className="shrink-0 text-rose-300 mt-0.5" />
                            <div className="min-w-0 leading-snug">
                              <span className="text-rose-200">
                                {t('quests.final_showdown_location', 'Final Showdown Location:')}
                              </span>{' '}
                              <strong className="break-words">
                                {formatCleanLocation(climaxLoc)}
                              </strong>
                            </div>
                          </div>
                          {onOpenWorldMap && climaxLoc !== 'Hidden Lair' && (
                            <button
                              type="button"
                              onClick={() => onOpenWorldMap(climaxLoc)}
                              className="px-2 py-0.5 rounded bg-rose-500/20 hover:bg-rose-500/35 text-rose-100 border border-rose-500/50 text-[11px] font-bold shrink-0 transition-colors cursor-pointer"
                            >
                              {t('quests.locate_btn', 'Map')}
                            </button>
                          )}
                        </div>
                      )}

                      {!activeStoryQuest.climax_ready &&
                        subObjectives.length === 0 &&
                        !hasStructuredStory &&
                        activeStoryQuest.target_location &&
                        activeStoryQuest.target_location !== 'Hidden Lair' && (
                          <div className="border-t border-white/[0.07] border-l-2 border-l-amber-400 bg-amber-950/20 px-3 py-2 flex items-start justify-between gap-2 text-xs text-amber-200">
                            <div className="flex items-start gap-1.5 min-w-0 flex-1">
                              <MapPin size={13} className="text-amber-300 shrink-0 mt-0.5" />
                              <div className="min-w-0 leading-snug">
                                <span className="text-amber-200">
                                  {String(t('quests.waypoint_lead', 'Waypoint Lead:')).replace(/^📍\s*/, '')}
                                </span>{' '}
                                <strong className="break-words">
                                  {formatCleanLocation(activeStoryQuest.target_location)}
                                </strong>
                              </div>
                            </div>
                            {onOpenWorldMap && (
                              <button
                                type="button"
                                onClick={() => onOpenWorldMap(activeStoryQuest.target_location)}
                                className="px-2 py-0.5 rounded bg-amber-500/20 hover:bg-amber-500/35 text-amber-200 border border-amber-500/50 text-[11px] font-bold shrink-0 transition-colors cursor-pointer"
                              >
                                {t('quests.locate_btn', 'Map')}
                              </button>
                            )}
                          </div>
                        )}

                      {hasStructuredStory ? (
                        <SituationObjectives
                          questObj={displayedStoryQuest}
                          onOpenWorldMap={onOpenWorldMap}
                          t={t}
                          showHeat={false}
                        />
                      ) : (
                        <>
                          <LegacySubObjectives
                            subObjectives={subObjectives}
                            onOpenWorldMap={onOpenWorldMap}
                            t={t}
                          />
                          <SituationObjectives
                            questObj={displayedStoryQuest}
                            onOpenWorldMap={onOpenWorldMap}
                            t={t}
                            showHeat={false}
                            includeObjectiveFallback={false}
                          />
                        </>
                      )}

                      {(hasStoryRewards || (storyHeat.enabled && storyHeat.filled > 0)) && (
                        <div className="px-3 py-2 border-t border-white/[0.07] flex items-center justify-between gap-2 text-[11px] font-mono text-gray-300 flex-wrap">
                          <div className="flex items-center gap-3 flex-wrap">
                            {hasStoryRewards && (
                              <>
                                <span className="text-[11px] uppercase font-bold text-gray-300 tracking-wider">
                                  {t('quests.rewards', 'Rewards:')}
                                </span>
                                {activeStoryQuest.reward_gold && (
                                  <span className="flex items-center gap-1 text-amber-300 tabular-nums">
                                    <Coins size={12} className="text-amber-300" aria-hidden="true" />+
                                    {formatScenarioCurrency(activeStoryQuest.reward_gold, effScenario)}
                                  </span>
                                )}
                                {activeStoryQuest.reward_xp && (
                                  <span className="flex items-center gap-1 text-purple-200">
                                    <Sparkles size={12} className="text-purple-300" aria-hidden="true" />+
                                    {activeStoryQuest.reward_xp} XP
                                  </span>
                                )}
                              </>
                            )}
                          </div>
                          <HeatMeterPips heat={storyHeat} t={t} />
                        </div>
                      )}
                    </div>
                  )}
                </div>
              ) : !academicMainQuest && !isAftermathActive ? (
                <div className="p-4 hk-flat-section rounded-xl border border-dashed border-fantasy-border text-center text-gray-300 text-xs italic">
                  {t('quests.no_quests', 'No active quests recorded.')}
                </div>
              ) : null}

              {/* Co-Primary Academic Main Quest (current term only) */}
              {academicMainQuest && (
                <div
                  data-testid="academic-main-quest-card"
                  className="hk-flat-section border border-cyan-500/40 rounded-xl overflow-hidden"
                >
                  <button
                    type="button"
                    onClick={() => setIsAcademicExpanded((prev) => !prev)}
                    aria-expanded={isAcademicExpanded}
                    className="w-full px-3 py-2.5 text-left flex justify-between items-start gap-2 group cursor-pointer"
                  >
                    <div className="min-w-0 flex-1 space-y-1.5">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="hk-chip inline-flex items-center gap-1 text-[11px] bg-cyan-500/20 text-cyan-200 font-bold uppercase border border-cyan-400/40 tracking-wider leading-snug">
                          <GraduationCap size={11} className="shrink-0" aria-hidden="true" />
                          <span>{t('quests.academic_main_badge', 'Academic Main Quest')}</span>
                        </span>
                        {(academicsHud?.term_label || academicMainQuest.progress) && (
                          <span className="text-[11px] text-cyan-100 font-mono leading-snug">
                            {academicsHud?.term_label || academicMainQuest.progress}
                          </span>
                        )}
                        {academicsHud?.player_letter && (
                          <span className="hk-chip text-[11px] font-mono text-amber-200 border border-amber-500/40">
                            {academicsHud.player_letter}
                            {academicsHud.player_rank && academicsHud.total_students
                              ? ` · #${academicsHud.player_rank}/${academicsHud.total_students}`
                              : ''}
                          </span>
                        )}
                      </div>
                      <h4 className="font-rpg font-bold text-sm leading-snug text-gray-100 group-hover:text-cyan-200 transition-colors">
                        {cleanProseLocations(
                          academicMainQuest.title || t('quests.academic_year_title', 'Academic Year')
                        )}
                      </h4>
                    </div>

                    <span className="p-1 rounded-md text-gray-400 group-hover:text-cyan-200 transition-colors shrink-0 mt-0.5">
                      {isAcademicExpanded ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                    </span>
                  </button>

                  {isAcademicExpanded && (
                    <div>
                      {academicMainQuest.objective && (
                        <p className="px-3 py-2.5 border-t border-white/[0.07] text-xs text-gray-200 leading-relaxed hk-quest-prose">
                          {cleanProseLocations(academicMainQuest.objective)}
                        </p>
                      )}

                      <LegacySubObjectives
                        subObjectives={academicTermDisplaySubs}
                        onOpenWorldMap={onOpenWorldMap}
                        t={t}
                      />

                      {(academicMainQuest.reward_xp || academicMainQuest.reward_gold) && (
                        <div className="px-3 py-2 border-t border-white/[0.07] flex items-center gap-3 text-[11px] font-mono text-gray-300 flex-wrap">
                          <span className="text-[11px] uppercase font-bold text-gray-300 tracking-wider">
                            {t('quests.rewards', 'Rewards:')}
                          </span>
                          {academicMainQuest.reward_gold && (
                            <span className="flex items-center gap-1 text-amber-300 tabular-nums">
                              <Coins size={12} className="text-amber-300" aria-hidden="true" />+
                              {formatScenarioCurrency(academicMainQuest.reward_gold, effScenario)}
                            </span>
                          )}
                          {academicMainQuest.reward_xp && (
                            <span className="flex items-center gap-1 text-purple-200">
                              <Sparkles size={12} className="text-purple-300" aria-hidden="true" />+
                              {academicMainQuest.reward_xp} XP
                            </span>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}

              {/* Active Side Bounties & Contracts (only place active bounties appear) */}
              {sideQuests.length > 0 && (
                <div className="space-y-2.5 pt-1">
                  <div className="text-[11px] font-bold text-gray-300 uppercase tracking-wider flex items-center gap-1.5 px-0.5">
                    <ShieldAlert size={12} className="text-fantasy-accent" aria-hidden="true" />
                    <span>
                      {t('quests.active_contracts_header', {
                        count: sideQuests.length,
                        defaultValue: `Active Contracts & Bounties (${sideQuests.length})`,
                      })}
                    </span>
                  </div>

                  <div className="space-y-2.5">
                    {sideQuests.map((q, idx) => {
                      const qId = q.quest_id || `side-${idx}`;
                      const defaultExpanded = sideQuests.length <= 2;
                      const isExpanded =
                        Object.prototype.hasOwnProperty.call(expandedSideQuests, qId)
                          ? expandedSideQuests[qId]
                          : defaultExpanded;
                      const qStages = q.stages || q.sub_objectives || [];
                      const qStructured = hasSituationOrStructured(q);
                      const qHeat = extractQuestHeat(q);
                      const previewLoc = extractPrimaryQuestLocation(q);

                      return (
                        <div
                          key={qId}
                          className="hk-flat-section border border-fantasy-border/40 hover:border-fantasy-border/65 rounded-xl overflow-hidden transition-colors"
                        >
                          <div className="px-3 py-2 space-y-1.5">
                            <button
                              type="button"
                              onClick={() => toggleSideQuest(qId, isExpanded)}
                              aria-expanded={isExpanded}
                              className="w-full flex justify-between items-center gap-2 text-left cursor-pointer group"
                            >
                              <h5 className="font-semibold text-xs leading-snug text-gray-100 flex items-center gap-1.5 flex-wrap min-w-0 flex-1 group-hover:text-fantasy-accent transition-colors">
                                <span>{cleanProseLocations(q.title)}</span>
                                {q.climax_ready && (
                                  <span className="hk-chip text-[11px] bg-rose-950/80 text-rose-200 font-bold uppercase border border-rose-600/60">
                                    🔥 {t('quests.climax_ready', 'Climax Ready!')}
                                  </span>
                                )}
                              </h5>
                              <div className="flex items-center gap-1 shrink-0">
                                <span className="hk-chip text-[11px] bg-amber-950/60 text-amber-200 font-bold uppercase border border-amber-800/45">
                                  {q.quest_type || t('quests.bounty_fallback', 'Bounty')}
                                </span>
                                <span className="text-gray-400 group-hover:text-fantasy-accent">
                                  {isExpanded ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                                </span>
                              </div>
                            </button>

                            {!isExpanded && previewLoc && (
                              <div className="flex items-center justify-between gap-2 text-[11px] text-amber-200">
                                <span
                                  className="flex items-center gap-1 min-w-0"
                                  title={formatFullLocationPath(previewLoc)}
                                >
                                  <MapPin size={11} className="text-amber-300 shrink-0" aria-hidden="true" />
                                  <span className="break-words">{formatCleanLocation(previewLoc)}</span>
                                </span>
                                {onOpenWorldMap && (
                                  <button
                                    type="button"
                                    onClick={() => onOpenWorldMap(previewLoc)}
                                    className="px-2 py-0.5 rounded bg-amber-500/20 hover:bg-amber-500/35 text-amber-200 border border-amber-500/50 text-[11px] font-bold shrink-0 transition-colors cursor-pointer"
                                  >
                                    {t('quests.locate_btn', 'Map')}
                                  </button>
                                )}
                              </div>
                            )}
                          </div>

                          {isExpanded && (
                            <div className="border-t border-white/[0.06]">
                              {!qStructured && (q.objective || q.description) && (
                                <p className="px-3 py-2.5 text-xs text-gray-200 leading-relaxed hk-quest-prose">
                                  {cleanProseLocations(q.objective || q.description)}
                                </p>
                              )}

                              {!qStructured &&
                                (q.target_location || q.stage_label || q.target_npc) && (
                                  <div className="border-t border-white/[0.06] border-l-2 border-l-fantasy-accent bg-fantasy-accent/[0.06] px-3 py-2 space-y-1.5">
                                    {q.stage_label && (
                                      <div className="text-xs text-gray-100 font-semibold leading-snug hk-quest-prose">
                                        {cleanProseLocations(q.stage_label)}
                                      </div>
                                    )}
                                    {q.target_location && q.target_location !== 'Hidden Lair' && (
                                      <div className="flex items-start justify-between gap-2">
                                        <div
                                          className="flex items-start gap-1.5 text-xs text-amber-200 min-w-0 flex-1"
                                          title={formatFullLocationPath(q.target_location)}
                                        >
                                          <MapPin size={12} className="text-amber-300 shrink-0 mt-0.5" aria-hidden="true" />
                                          <span className="break-words">
                                            <strong>{formatCleanLocation(q.target_location)}</strong>
                                          </span>
                                        </div>
                                        {onOpenWorldMap && (
                                          <button
                                            type="button"
                                            onClick={() => onOpenWorldMap(q.target_location)}
                                            className="px-2 py-0.5 rounded bg-amber-500/20 hover:bg-amber-500/35 text-amber-200 border border-amber-500/50 text-[11px] font-bold shrink-0 transition-colors cursor-pointer"
                                          >
                                            {t('quests.locate_btn', 'Map')}
                                          </button>
                                        )}
                                      </div>
                                    )}
                                    {q.target_npc && (
                                      <div className="flex items-center gap-1.5 text-[11px] text-cyan-200">
                                        <User size={12} className="text-cyan-300 shrink-0" aria-hidden="true" />
                                        <span>
                                          {String(t('quests.key_contact', 'Key Contact:')).replace(/^👤\s*/, '')}{' '}
                                          <strong>{q.target_npc}</strong>
                                        </span>
                                      </div>
                                    )}
                                  </div>
                                )}

                              {qStructured ? (
                                <SituationObjectives
                                  questObj={q}
                                  onOpenWorldMap={onOpenWorldMap}
                                  t={t}
                                  showHeat={false}
                                />
                              ) : (
                                <>
                                  {qStages.length > 0 && (
                                    <div className="px-3 py-2 border-t border-white/[0.06] space-y-1.5">
                                      {qStages
                                        .filter((st) => {
                                          if (!st) return false;
                                          if (typeof st === 'string') return true;
                                          if (st.is_discovered === false) return false;
                                          return !HIDDEN_STATUSES.has(String(st.status || '').trim().toLowerCase());
                                        })
                                        .map((st, sIdx) => {
                                          const done = Boolean(
                                            st.completed || st.done || st.status === 'completed'
                                          );
                                          const isActive = st.status === 'active';
                                          const stLoc = typeof st === 'object' ? st.target_location : '';
                                          const stNpc = typeof st === 'object' ? st.target_npc : '';
                                          return (
                                            <div key={sIdx} className="flex items-start gap-1.5 text-xs">
                                              {done ? (
                                                <CheckCircle2
                                                  size={12}
                                                  className="text-emerald-300 shrink-0 mt-0.5"
                                                  aria-hidden="true"
                                                />
                                              ) : (
                                                <Circle
                                                  size={12}
                                                  className={`${
                                                    isActive ? 'text-amber-300' : 'text-gray-400'
                                                  } shrink-0 mt-0.5`}
                                                  aria-hidden="true"
                                                />
                                              )}
                                              <div className="min-w-0 flex-1">
                                                <span
                                                  className={
                                                    done
                                                      ? 'text-gray-300 line-through hk-quest-prose'
                                                      : isActive
                                                        ? 'text-amber-200 font-semibold hk-quest-prose'
                                                        : 'text-gray-200 hk-quest-prose'
                                                  }
                                                >
                                                  {cleanProseLocations(
                                                    typeof st === 'string'
                                                      ? st
                                                      : st.text || st.stage_label || st.label || st.title
                                                  )}
                                                </span>
                                                {stLoc && !done && (
                                                  <span
                                                    className={`block text-[11px] break-words ${
                                                      isActive ? 'text-amber-200' : 'text-gray-300'
                                                    }`}
                                                  >
                                                    {formatCleanLocation(stLoc)}
                                                    {stNpc ? ` · ${stNpc}` : ''}
                                                  </span>
                                                )}
                                              </div>
                                            </div>
                                          );
                                        })}
                                    </div>
                                  )}
                                  <SituationObjectives
                                    questObj={q}
                                    onOpenWorldMap={onOpenWorldMap}
                                    t={t}
                                    showHeat={false}
                                    includeObjectiveFallback={false}
                                  />
                                </>
                              )}

                              <div className="px-3 py-2 border-t border-white/[0.06] flex items-center justify-between gap-2 flex-wrap">
                                <div className="flex items-center gap-2.5 text-[11px] font-mono tabular-nums text-gray-300 flex-wrap">
                                  {q.reward_gold ? (
                                    <span className="text-amber-300">
                                      +{formatScenarioCurrency(q.reward_gold, effScenario)}
                                    </span>
                                  ) : null}
                                  {q.reward_xp ? (
                                    <span className="text-purple-200">+{q.reward_xp} XP</span>
                                  ) : null}
                                  <HeatMeterPips heat={qHeat} t={t} />
                                </div>
                                {q.quest_id && (
                                  <button
                                    type="button"
                                    disabled={Boolean(busyAction)}
                                    onClick={() => handleBountyContract(q.quest_id, 'abandon')}
                                    className="flex items-center gap-1 px-2 py-0.5 rounded bg-red-950/40 hover:bg-red-900/50 text-red-200 border border-red-800/50 text-[11px] font-bold transition-colors cursor-pointer"
                                  >
                                    <Trash2 size={10} aria-hidden="true" />
                                    <span>{t('quests.abandon', 'Abandon')}</span>
                                  </button>
                                )}
                              </div>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Compact Archive Jump Row */}
              {archivedQuests.length > 0 && (
                <button
                  type="button"
                  onClick={() => selectQuestTab('history', false)}
                  className="w-full flex items-center justify-between px-3 py-2 rounded-xl hk-flat-section hover:bg-white/[0.06] border border-fantasy-border/45 text-xs text-gray-200 hover:text-fantasy-accent transition-colors cursor-pointer"
                >
                  <span className="flex items-center gap-1.5 font-semibold">
                    <Award size={14} className="text-emerald-300 shrink-0" aria-hidden="true" />
                    <span>
                      {t('quests.history_tab', 'Archive')} ({archivedQuests.length})
                    </span>
                  </span>
                  <ArrowRight size={14} className="shrink-0" aria-hidden="true" />
                </button>
              )}
            </>
          )}

          {/* TAB 2: CASEBOARD */}
          {subTab === 'caseboard' && (
            <CaseboardTab
              clues={clues}
              suspects={suspects}
              selectedSuspect={selectedSuspect}
              onSelectSuspect={setSelectedSuspect}
              clueAId={clueAId}
              setClueAId={setClueAId}
              clueBId={clueBId}
              setClueBId={setClueBId}
              onSynthesizeDeduction={handleSynthesizeDeduction}
              onOpenWorldMap={onOpenWorldMap}
              busyAction={busyAction}
              t={t}
            />
          )}

          {/* TAB 3: ARCHIVE */}
          {subTab === 'history' && (
            <ArchiveTab
              archivedQuests={archivedQuests}
              chapterDigest={chapterDigest}
              campaignSpine={campaignSpine}
              historyFilter={historyFilter}
              onChangeFilter={setHistoryFilter}
              onOpenTapestry={() => setTapestryModalOpen(true)}
              onChooseEpilogue={handleEpilogueDecision}
              busyAction={busyAction}
              t={t}
            />
          )}
        </div>
      )}
    </div>
  );
};

export default QuestLogPanel;
