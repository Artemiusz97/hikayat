export const STAT_EMOJI = {
  STR: '💪',
  PER: '👁️',
  END: '🛡️',
  CHA: '🗣️',
  INT: '🧠',
  AGI: '🏹',
  LUK: '🍀',
  ITEM: '🎒',
};

export const SOCIAL_CATEGORY_META = {
  friendly: {
    id: 'friendly',
    icon: '💬',
    labelKey: 'social.categories.friendly',
    fallbackLabel: 'Friendly',
    borderClass: 'border-l-[3px] border-l-emerald-400/80',
    cardTintClass: 'bg-emerald-500/10 border-emerald-500/35 hover:border-emerald-400/70 hover:bg-emerald-500/15',
    chipClass: 'bg-emerald-500/15 border-emerald-400/45 text-emerald-200',
    filterActiveClass: 'bg-emerald-500/25 border-emerald-400 text-emerald-100 font-semibold',
    filterIdleClass: 'bg-black/35 border-emerald-500/35 text-emerald-200/90 hover:text-emerald-100 hover:border-emerald-400/60',
  },
  funny: {
    id: 'funny',
    icon: '😄',
    labelKey: 'social.categories.funny',
    fallbackLabel: 'Funny',
    borderClass: 'border-l-[3px] border-l-amber-400/80',
    cardTintClass: 'bg-amber-500/10 border-amber-500/35 hover:border-amber-400/70 hover:bg-amber-500/15',
    chipClass: 'bg-amber-500/15 border-amber-400/45 text-amber-200',
    filterActiveClass: 'bg-amber-500/25 border-amber-400 text-amber-100 font-semibold',
    filterIdleClass: 'bg-black/35 border-amber-500/35 text-amber-200/90 hover:text-amber-100 hover:border-amber-400/60',
  },
  deep: {
    id: 'deep',
    icon: '🔎',
    labelKey: 'social.categories.deep',
    fallbackLabel: 'Deep',
    borderClass: 'border-l-[3px] border-l-sky-400/80',
    cardTintClass: 'bg-sky-500/10 border-sky-500/35 hover:border-sky-400/70 hover:bg-sky-500/15',
    chipClass: 'bg-sky-500/15 border-sky-400/45 text-sky-200',
    filterActiveClass: 'bg-sky-500/25 border-sky-400 text-sky-100 font-semibold',
    filterIdleClass: 'bg-black/35 border-sky-500/35 text-sky-200/90 hover:text-sky-100 hover:border-sky-400/60',
  },
  flirty: {
    id: 'flirty',
    icon: '💖',
    labelKey: 'social.categories.flirty',
    fallbackLabel: 'Flirty',
    borderClass: 'border-l-[3px] border-l-rose-400/80',
    cardTintClass: 'bg-rose-500/10 border-rose-500/35 hover:border-rose-400/70 hover:bg-rose-500/15',
    chipClass: 'bg-rose-500/15 border-rose-400/45 text-rose-200',
    filterActiveClass: 'bg-rose-500/25 border-rose-400 text-rose-100 font-semibold',
    filterIdleClass: 'bg-black/35 border-rose-500/35 text-rose-200/90 hover:text-rose-100 hover:border-rose-400/60',
  },
  lewd: {
    id: 'lewd',
    icon: '💋',
    labelKey: 'social.categories.lewd',
    fallbackLabel: 'Lewd',
    borderClass: 'border-l-[3px] border-l-fuchsia-400/80',
    cardTintClass: 'bg-fuchsia-500/10 border-fuchsia-500/35 hover:border-fuchsia-400/70 hover:bg-fuchsia-500/15',
    chipClass: 'bg-fuchsia-500/15 border-fuchsia-400/45 text-fuchsia-200',
    filterActiveClass: 'bg-fuchsia-500/25 border-fuchsia-400 text-fuchsia-100 font-semibold',
    filterIdleClass: 'bg-black/35 border-fuchsia-500/35 text-fuchsia-200/90 hover:text-fuchsia-100 hover:border-fuchsia-400/60',
  },
  bold: {
    id: 'bold',
    icon: '🔥',
    labelKey: 'social.categories.bold',
    fallbackLabel: 'Bold',
    borderClass: 'border-l-[3px] border-l-orange-400/80',
    cardTintClass: 'bg-orange-500/10 border-orange-500/35 hover:border-orange-400/70 hover:bg-orange-500/15',
    chipClass: 'bg-orange-500/15 border-orange-400/45 text-orange-200',
    filterActiveClass: 'bg-orange-500/25 border-orange-400 text-orange-100 font-semibold',
    filterIdleClass: 'bg-black/35 border-orange-500/35 text-orange-200/90 hover:text-orange-100 hover:border-orange-400/60',
  },
  quest: {
    id: 'quest',
    icon: '⭐',
    labelKey: 'social.categories.quest',
    fallbackLabel: 'Quest',
    borderClass: 'border-l-[3px] border-l-amber-300/90',
    cardTintClass: 'bg-amber-500/15 border-amber-400/65 hover:border-amber-300 hover:bg-amber-500/25',
    chipClass: 'bg-amber-500/20 border-amber-400/60 text-amber-200',
    filterActiveClass: 'bg-amber-500/25 border-amber-300 text-amber-100 font-semibold',
    filterIdleClass: 'bg-black/35 border-amber-400/40 text-amber-200/90 hover:text-amber-100 hover:border-amber-300/70',
  },
  utility: {
    id: 'utility',
    icon: '🤝',
    labelKey: 'social.categories.utility',
    fallbackLabel: 'Utility',
    borderClass: 'border-l-[3px] border-l-violet-400/80',
    cardTintClass: 'bg-violet-500/10 border-violet-500/35 hover:border-violet-400/70 hover:bg-violet-500/15',
    chipClass: 'bg-violet-500/15 border-violet-400/45 text-violet-200',
    filterActiveClass: 'bg-violet-500/25 border-violet-400 text-violet-100 font-semibold',
    filterIdleClass: 'bg-black/35 border-violet-500/35 text-violet-200/90 hover:text-violet-100 hover:border-violet-400/60',
  },
  exit: {
    id: 'exit',
    icon: '🚪',
    labelKey: 'social.categories.exit',
    fallbackLabel: 'Exit',
    borderClass: 'border-l-[3px] border-l-slate-400/70',
    cardTintClass: 'bg-slate-500/10 border-slate-500/35 hover:border-slate-400/60 hover:bg-slate-500/15',
    chipClass: 'bg-slate-500/15 border-slate-400/40 text-slate-200',
    filterActiveClass: 'bg-slate-500/25 border-slate-300 text-slate-100 font-semibold',
    filterIdleClass: 'bg-black/35 border-slate-500/35 text-slate-300 hover:text-slate-100 hover:border-slate-400/60',
  },
};

export const getSocialCategoryMeta = (category) => {
  const key = String(category || '').trim().toLowerCase();
  return SOCIAL_CATEGORY_META[key] || null;
};

export const getDiscoveredResonanceMeta = (resonance) => {
  const key = String(resonance || '').trim().toLowerCase();
  if (key === 'like') {
    return {
      key: 'like',
      icon: '✨',
      className: 'bg-emerald-500/20 border-emerald-400/50 text-emerald-200',
      labelKey: 'social.liked_topics_header',
      fallbackLabel: 'Liked',
    };
  }
  if (key === 'dislike') {
    return {
      key: 'dislike',
      icon: '⚠️',
      className: 'bg-rose-500/20 border-rose-400/50 text-rose-200',
      labelKey: 'social.disliked_topics_header',
      fallbackLabel: 'Disliked',
    };
  }
  return null;
};

const LEADING_CHOICE_STAT_PREFIX_RE = /^(?:[[<]?\s*(?:STR|PER|END|CHA|INT|AGI|LUK|WIS|VIT|ITEM|NONE|FREE)\s*[\]>]?\s*\|\s*(?:[[<]?\s*(?:(?:DC|REQ|REQUIREMENT)\s*[:=]?\s*)?\d{1,2}\s*[\]>]?\s*\|\s*)?)+/i;

const LEAKED_PIPE_META_PREFIX_RE = /^(?:(?:topic_id|category|target_prop_slug|prop_slug|prop_action|intent|sub_intent|ends_dialogue|dismisses_npc|quest_id|mp_cost|gold_spent)\s*[:=]\s*[^\s|]*\s*\|\s*|(?:target|target_npc)\s*[:=]\s*[^|]*\|\s*|(?:get_to_know|friendly_situational|humor_banter|flirt_chemistry|friction_rivalry|callbacks_history|clear_the_air|deep_vulnerability|romantic_warm|direct_reply|intimate_[a-z0-9_]+|ability_[a-z0-9_]+):[a-z0-9_.-]+\s*\|\s*)+/i;

const LOCALIZED_QUEST_BRACKET_RE = /^(?:(?:⭐|🎯|⚡|💌|🔹|🌙|⏳|🤝|\s)+|\s*\[(?:Story Quest(?:\s*\|[^\]\r\n]+)?|Hauptquest(?:\s*\|[^\]\r\n]+)?|Misi Utama(?:\s*\|[^\]\r\n]+)?|Zadanie Główne(?:\s*\|[^\]\r\n]+)?|主线任务(?:\s*\|[^\]\r\n]+)?|Story Climax(?:\s*-\s*[^\]\r\n]+)?|Höhepunkt der Geschichte(?:\s*-\s*[^\]\r\n]+)?|Kemuncak Cerita(?:\s*-\s*[^\]\r\n]+)?|Punkt Kulminacyjny(?:\s*-\s*[^\]\r\n]+)?|剧情高潮(?:\s*-\s*[^\]\r\n]+)?|Bounty(?:\s*\|[^\]\r\n]+)?|Kopfgeld(?:\s*\|[^\]\r\n]+)?|Ganjaran(?:\s*\|[^\]\r\n]+)?|Zlecenie(?:\s*\|[^\]\r\n]+)?|悬赏(?:\s*\|[^\]\r\n]+)?|Quest|Meetup|Treffen|Pertemuan|Spotkanie|碰头|碰面|会面|Main|Side|Optional[^\]\r\n]*)\]\s*)+/i;

export const cleanChoiceDisplayLabel = (choice, questIcon) => {
  const rawDisplayLabel = String(choice?.label || choice?.text || '');
  const hasQuestMeta = Boolean(questIcon || choice?.is_quest_action || choice?.is_story_quest || choice?.is_climax_action);
  let stripped = rawDisplayLabel
    .replace(/^(?:🚶|🧭|📍|✨|🔍|🔎|💬|🗣️|🎭|😄|💖|💋|🔥|🎲|📜|🏕️|☕|🛋️|🖐️|🎒|🚪|⛓️|🛡️|👔|🧩|📱|\s)+/u, '')
    .trimStart();
  let prev;
  do {
    prev = stripped;
    stripped = stripped
      .replace(LEADING_CHOICE_STAT_PREFIX_RE, '')
      .replace(LEAKED_PIPE_META_PREFIX_RE, '')
      .trimStart();
  } while (stripped !== prev);
  stripped = stripped.replace(LOCALIZED_QUEST_BRACKET_RE, '');
  if (hasQuestMeta) {
    stripped = stripped.replace(/^(?:(?:⭐|🎯|⚡|💌|🔹|🌙|⏳|🤝|🚶|🧭|📍|\s)+|\s*\[[^\]\r\n]+\]\s*)+/i, '');
  }
  return stripped.replace(/\s*\((?:STR|PER|END|CHA|INT|AGI|LUK)\)\s*$/i, '').trim() || rawDisplayLabel;
};

export const getChoiceQuestBadge = (questIcon, t) => {
  if (questIcon === '⚡') {
    return {
      icon: '⚡',
      label: t('quests.story_climax'),
      className: 'bg-purple-500/25 border-purple-400/70 text-purple-200 shadow-[0_0_8px_rgba(168,85,247,0.3)]',
    };
  }
  if (questIcon === '⭐') {
    return {
      icon: '⭐',
      label: t('quests.story_quest'),
      className: 'bg-amber-500/25 border-amber-400/80 text-amber-200 shadow-[0_0_8px_rgba(245,158,11,0.3)]',
    };
  }
  if (questIcon === '🎯') {
    return {
      icon: '🎯',
      label: t('quests.bounty'),
      className: 'bg-cyan-500/25 border-cyan-400/70 text-cyan-200 shadow-[0_0_8px_rgba(6,182,212,0.25)]',
    };
  }
  if (questIcon === '💌') {
    return {
      icon: '💌',
      label: t('quests.meetup'),
      className: 'bg-pink-500/25 border-pink-400/70 text-pink-200',
    };
  }
  return null;
};

export const getChoiceQuestIcon = (choice) => {
  if (!choice || typeof choice !== 'object') return null;
  if (choice.quest_icon) return choice.quest_icon;

  const rawLabel = String(choice.label || choice.text || choice.action || '');
  const rawL = rawLabel.toLowerCase();
  const qid = String(choice.quest_id || '').toLowerCase();
  const ctype = String(choice.contract_type || '').toLowerCase();

  // 1. Story Climax
  if (
    choice.is_climax_action ||
    ctype === 'climax' ||
    rawLabel.includes('⚡') ||
    ['[story climax', '[höhepunkt der geschichte', '[kemuncak cerita', '[punkt kulminacyjny', '[剧情高潮'].some((k) => rawL.includes(k))
  ) {
    return '⚡';
  }

  // 2. Story Quest Actions
  if (
    rawLabel.includes('⭐') ||
    ['[story quest', '[hauptquest', '[misi utama', '[zadanie główne', '[主线任务'].some((k) => rawL.includes(k)) ||
    qid.includes('sq-') ||
    ctype.includes('story') ||
    choice.is_story_quest
  ) {
    return '⭐';
  }

  // 3. Bounty / Sub-Quest Actions
  if (
    choice.is_quest_action ||
    ['sub_quest', 'bounty', 'side_bounty', 'waypoint', 'skill_check', 'arrival', 'resource_progress'].includes(ctype) ||
    rawLabel.includes('🎯') ||
    ['[bounty', '[kopfgeld', '[ganjaran', '[zlecenie', '[悬赏'].some((k) => rawL.includes(k)) ||
    ['bnt-', 'qst-', 'clr-', 'farc-', 'lib-', 'nem-', 'rem-', 'rmr-', 'mnr-', 'mand-'].some((px) => qid.includes(px))
  ) {
    if (
      ['contract board', 'notice board', 'bounty board', 'bulletin board', 'quest board'].some((b) =>
        rawL.includes(b)
      )
    ) {
      return null;
    }
    return '🎯';
  }

  // 4. Meetup / Phone appointment
  if (
    rawLabel.includes('💌') ||
    ['[meetup]', '[treffen]', '[pertemuan]', '[spotkanie]', '[碰头]', '[碰面]', '[会面]'].some((k) => rawL.includes(k))
  ) {
    return '💌';
  }

  // 5. Social & Character Interaction Archetypes
  if (
    rawLabel.includes('🎭') ||
    rawL.includes('[banter]') ||
    ['playfully tease', 'crack a joke', 'crack a playful', 'lighthearted joke', 'witty banter', 'playful joke'].some(
      (k) => rawL.includes(k)
    )
  ) {
    return null;
  }
  if (
    rawLabel.includes('💖') ||
    rawL.includes('[affection]') ||
    rawL.includes('[flirt]') ||
    ['flirt with', 'compliment ', 'sincere compliment', 'confess feelings', 'affectionate', 'hold hands with'].some(
      (k) => rawL.includes(k)
    )
  ) {
    return null;
  }
  if (
    rawLabel.includes('🎲') ||
    rawL.includes('[challenge]') ||
    ['challenge ', 'arm-wrestle', 'friendly wager', 'friendly spar'].some((k) => rawL.includes(k))
  ) {
    return null;
  }
  if (
    rawLabel.includes('💬') ||
    rawL.includes('[inquiry]') ||
    ['inquire about', 'ask about', 'ask if', 'ask her', 'ask him', 'ask them'].some((k) => rawL.includes(k)) ||
    (rawL.includes('ask ') && rawL.includes(' about '))
  ) {
    return null;
  }

  return null;
};

export const isConversationalExitLabel = (rawL) => {
  return [
    'excuse yourself',
    'step away from',
    'take your leave',
    'end the conversation',
    'end conversation',
    'say goodbye',
    'bid farewell',
    'part ways',
    'wrap up the conversation',
    'polite farewell',
    'nod politely and leave',
  ].some((k) => rawL.includes(k)) || (rawL.startsWith('thank ') && (rawL.includes('look around') || rawL.includes('step away') || rawL.includes('excuse')));
};

export const getChoiceSkillEmoji = (choice) => {
  if (!choice || typeof choice !== 'object') return '✨';
  if (choice.skill_emoji) return choice.skill_emoji;

  const stat = String(choice.stat || '').toUpperCase();
  const req = choice.requirement !== undefined ? Number(choice.requirement) : 5;
  const rawLabel = String(choice.label || choice.text || choice.action || '');
  const rawL = rawLabel.toLowerCase();

  if (stat === 'ITEM') return '🎒';

  const isFree = ['NONE', 'FREE', ''].includes(stat) || req <= 0;
  if (isFree) {
    if (
      ['contract board', 'notice board', 'bounty board', 'bulletin board', 'quest board', 'bulletin'].some((k) =>
        rawL.includes(k)
      )
    ) {
      return '📜';
    }
    if (
      ['flirt', 'compliment', 'praise', 'admire', 'cherish', 'confess', 'hug', 'kiss', 'affection', 'fond', 'hold hand'].some(
        (k) => rawL.includes(k)
      )
    ) {
      return null;
    }
    if (['joke', 'tease', 'banter', 'laugh', 'playful', 'ribbing', 'witty', 'humor', 'prank'].some((k) => rawL.includes(k))) {
      return null;
    }
    if (choice._quest_dialogue_handoff) {
      return '🚶';
    }
    if (
      Boolean(choice.ends_dialogue) ||
      String(choice.intent || '').toLowerCase() === 'dialogue_exit' ||
      isConversationalExitLabel(rawL)
    ) {
      return '🚪';
    }
    if (
      [
        'talk', 'speak', 'discuss', 'ask', 'tell', 'consult', 'comfort', 'inquire',
        'reassure', 'address', 'greet', 'converse', 'propose', 'negotiate', 'chat',
        'whisper', 'confer', 'explain', 'advise', 'gauge', 'interview', 'say to', 'confront',
      ].some((k) => rawL.includes(k))
    ) {
      return null;
    }
    if (
      [
        'look around', 'inspect', 'examine', 'observe', 'scan', 'survey', 'view the',
        'look at the', 'check out the', 'read the', 'study the', 'take in the', 'search',
      ].some((k) => rawL.includes(k))
    ) {
      return '🔍';
    }
    if (['camp', 'tent'].some((k) => rawL.includes(k))) return '🏕️';
    if (['tea', 'coffee', 'drink', 'sip', 'tavern', 'snack', 'eat', 'brew', 'cup', 'ale', 'wine', 'hearth'].some((k) => rawL.includes(k))) {
      return '☕';
    }
    if (['rest', 'sit', 'relax', 'breathe', 'sleep', 'sofa', 'bench', 'couch', 'chair', 'nap'].some((k) => rawL.includes(k))) {
      return '🛋️';
    }
    if (['shelf', 'bookshelf', 'desk', 'drawer', 'tinker', 'browse', 'props', 'decor', 'cabinet', 'paperwork', 'documents', 'records'].some((k) => rawL.includes(k))) {
      return '🖐️';
    }
    if (['equipment', 'gear', 'supplies', 'backpack', 'pack', 'prepare', 'sharpen'].some((k) => rawL.includes(k))) {
      return '🎒';
    }
    if (
      String(choice.intent || '').toLowerCase() === 'movement' ||
      [
        'travel', 'head to', 'head toward', 'depart', 'walk to', 'walk toward', 'exit', 'leave',
        'slip out', 'make your way', 'return to', 'step out', 'step into', 'go to', 'move to',
        'journey', 'navigate to',
        'step through', 'head through', 'descend into', 'descend the', 'cross into', 'enter the',
        'venture into', 'slip into',
        'udaj się do', 'idź do', 'podróżuj', 'kieruj się', 'wejdź do', 'wejdź w', 'przejdź do',
        'przejdź przez', 'zejdź do', 'wkrocz do', 'odwiedź',
        'pergi ke', 'menuju ke', 'berjalan ke', 'masuk ke', 'melangkah ke', 'turun ke', 'melintas ke',
        'lawati', 'kembali ke',
        '前往', '去往', '走进', '进入', '动身前往', '返回', '穿过', '深入', '下到',
        'gehe zu', 'gehe nach', 'gehe durch', 'schreite durch', 'reise nach', 'reise zu', 'betrete ',
        'begib dich', 'steige hinab', 'zurückkehren nach',
      ].some((k) => rawL.includes(k)) ||
      /\b(travel|depart|exit|leave|journey|flee)\b/.test(rawL)
    ) {
      return '🚶';
    }
    if (['scout', 'delve', 'forage', 'track', 'trail', 'wilderness', 'ruins', 'woods', 'forest', 'patrol'].some((k) => rawL.includes(k))) {
      return '🧭';
    }
    return '✨';
  }

  return STAT_EMOJI[stat] || '❔';
};

export const getChoiceStatBadgeMeta = (choice) => {
  const rawStat = String(choice?.stat || 'NONE').trim().toUpperCase();
  const isFree = rawStat === 'NONE' || rawStat === 'FREE' || !rawStat;
  const isItem = rawStat === 'ITEM';
  return {
    stat: isFree ? 'NONE' : rawStat,
    emoji: isFree ? '' : STAT_EMOJI[rawStat] || '🎲',
    isFree,
    isItem,
  };
};

const INTERACTION_TRAVEL_PHRASES = [
  'travel', 'head to', 'head toward', 'depart', 'walk to', 'walk toward', 'exit', 'leave',
  'slip out', 'make your way', 'return to', 'step out', 'step into', 'go to', 'move to',
  'journey', 'navigate to', 'step through', 'head through', 'descend into', 'descend the',
  'cross into', 'enter the', 'venture into', 'slip into',
  'udaj się do', 'idź do', 'podróżuj', 'kieruj się', 'wejdź do', 'wejdź w', 'przejdź do',
  'przejdź przez', 'zejdź do', 'wkrocz do', 'odwiedź',
  'pergi ke', 'menuju ke', 'berjalan ke', 'masuk ke', 'melangkah ke', 'turun ke', 'melintas ke',
  'lawati', 'kembali ke',
  '前往', '去往', '走进', '进入', '动身前往', '返回', '穿过', '深入', '下到',
  'gehe zu', 'gehe nach', 'gehe durch', 'schreite durch', 'reise nach', 'reise zu', 'betrete ',
  'begib dich', 'steige hinab', 'zurückkehren nach',
];

const INTERACTION_BOARD_PHRASES = [
  'contract board', 'notice board', 'bounty board', 'bulletin board', 'quest board', 'bulletin',
];

const INTERACTION_CLUE_RE = /\b(?:inspect|examine|search|investigate|cross-check|analyze|observe|scan|study|read|attune|sense|verify|trace|track|survey)\b|look around|look at the|check out the|take in the/;
const INTERACTION_STEALTH_RE = /\b(?:stealth|sneak|lockpick|pickpocket|eavesdrop|hide|slip behind|take cover|crouch|creeping|conceal)\b|pick the lock/;
const INTERACTION_ROMANTIC_RE = /\b(?:flirt|kiss|hug|compliment|praise|admire|cherish|confess|affection|fond|hold hand|caress|cuddle)\b/;
const INTERACTION_CAMP_RE = /\b(?:camp|tent)\b/;
const INTERACTION_DRINK_RE = /\b(?:tea|coffee|drink|sip|tavern|snack|eat|brew|cup|ale|wine|hearth)\b/;
const INTERACTION_REST_RE = /\b(?:rest|sit|relax|breathe|sleep|sofa|bench|couch|chair|nap)\b/;
const INTERACTION_PROP_RE = /\b(?:shelf|bookshelf|desk|drawer|door|cabinet|tinker|browse|props|decor|paperwork|documents|records)\b/;
const INTERACTION_DIALOGUE_RE = /\b(?:talk|speak|discuss|ask|press|tell|consult|comfort|inquire|reassure|address|greet|converse|propose|negotiate|chat|whisper|confer|explain|advise|gauge|interview|confront)\b|say to/;
const INTERACTION_EXPLORE_RE = /\b(?:scout|delve|forage|patrol|wilderness|ruins|woods|forest|trail)\b/;
const INTERACTION_GIFT_RE = /\b(?:gift|offer|give|present|hand over)\b/;

export const getChoiceInteractionIcon = (choice, { inDialogue = false, socialMeta = null } = {}) => {
  if (socialMeta && socialMeta.id !== 'quest') {
    return {
      icon: socialMeta.icon,
      chipClass: socialMeta.chipClass,
      socialCategoryId: socialMeta.id,
      titleKey: socialMeta.labelKey,
      fallbackTitle: socialMeta.fallbackLabel,
    };
  }

  const chipClass = socialMeta ? socialMeta.chipClass : 'bg-white/5 border-white/10 text-gray-200';
  const socialCategoryId = socialMeta?.id || null;
  const titleKey = socialMeta?.labelKey || null;
  const fallbackTitle = socialMeta?.fallbackLabel || '';

  const makeResult = (icon) => ({ icon, chipClass, socialCategoryId, titleKey, fallbackTitle });
  if (!choice || typeof choice !== 'object') return makeResult('✨');

  const rawLabel = String(choice.label || choice.text || choice.action || '');
  const rawL = rawLabel.toLowerCase();
  const intent = String(choice.intent || '').trim().toLowerCase();
  const subIntent = String(choice.sub_intent || '').trim().toLowerCase();
  const propAction = String(choice.prop_action || '').trim().toLowerCase();
  const stat = String(choice.stat || 'NONE').trim().toUpperCase();

  if (
    Boolean(choice.ends_dialogue) ||
    Boolean(choice._pinned_dialogue_exit) ||
    intent === 'dialogue_exit' ||
    isConversationalExitLabel(rawL)
  ) {
    return makeResult('🚪');
  }

  if (
    Boolean(choice._quest_dialogue_handoff) ||
    intent === 'movement' ||
    intent === 'fast_travel' ||
    Boolean(choice.target_node_id || choice.target_location || choice.target_realm_id) ||
    INTERACTION_TRAVEL_PHRASES.some((k) => rawL.includes(k)) ||
    /\b(travel|depart|exit|leave|journey|flee)\b/.test(rawL)
  ) {
    return makeResult('🚶');
  }

  if (
    Boolean(choice._overhear_choice) ||
    intent === 'social_observe' ||
    ['eavesdrop', 'overhear', 'listen_in'].includes(subIntent)
  ) {
    return makeResult('👂');
  }

  if (
    Boolean(choice.odds_breakdown?.is_stealth) ||
    Boolean(choice._tactical_cover_choice) ||
    intent === 'stealth_covert' ||
    ['hide', 'lockpick', 'pickpocket'].includes(subIntent) ||
    INTERACTION_STEALTH_RE.test(rawL)
  ) {
    return makeResult('🥷');
  }

  if (
    Boolean(choice._intimate_scene_choice) ||
    ['intimate_act', 'affection_touch', 'romantic_confession'].includes(intent) ||
    INTERACTION_ROMANTIC_RE.test(rawL)
  ) {
    return makeResult('💖');
  }

  if (['phone_contact_exchange', 'phone_comm', 'media_capture'].includes(intent)) {
    return makeResult('📱');
  }

  if (
    ['party_recruit', 'gift_offer', 'merchant_trade'].includes(intent) ||
    (stat === 'ITEM' && INTERACTION_GIFT_RE.test(rawL))
  ) {
    return makeResult('🤝');
  }

  if (intent === 'inspect_board' || INTERACTION_BOARD_PHRASES.some((k) => rawL.includes(k))) {
    return makeResult('📜');
  }

  if (
    intent === 'investigate_clue' ||
    subIntent === 'deduce_clues' ||
    (Array.isArray(choice.clue_pair_ids) && choice.clue_pair_ids.length > 0) ||
    propAction === 'search' ||
    INTERACTION_CLUE_RE.test(rawL)
  ) {
    return makeResult('🔍');
  }

  if (INTERACTION_CAMP_RE.test(rawL)) return makeResult('🏕️');
  if (INTERACTION_DRINK_RE.test(rawL)) return makeResult('☕');
  if (intent === 'rest_sleep' || INTERACTION_REST_RE.test(rawL)) return makeResult('🛋️');

  if (
    stat === 'ITEM' ||
    subIntent === 'use_item' ||
    Boolean(choice.target_prop_slug) ||
    propAction === 'interact' ||
    propAction === 'move' ||
    INTERACTION_PROP_RE.test(rawL)
  ) {
    return makeResult('🖐️');
  }

  if (
    inDialogue ||
    Boolean(choice._npc_speak_choice || choice._companion_speak_choice || choice.target_npc) ||
    [
      'dialogue_init',
      'dialogue_turn',
      'dialogue',
      'social_interaction',
      'social_invite',
      'disclosure_inquiry',
      'epistemic_containment',
      'join_activity',
    ].includes(intent) ||
    INTERACTION_DIALOGUE_RE.test(rawL)
  ) {
    return makeResult('💬');
  }

  if (intent === 'area_scout' || INTERACTION_EXPLORE_RE.test(rawL)) {
    return makeResult('🧭');
  }

  return makeResult('✨');
};

export const getChoiceEmoji = (choice) => {
  if (!choice || typeof choice !== 'object') return '✨';
  if (choice.emoji) return choice.emoji;
  const questIcon = getChoiceQuestIcon(choice);
  const skillEmoji = getChoiceSkillEmoji(choice);
  if (questIcon && skillEmoji && questIcon !== skillEmoji) {
    return `${questIcon} ${skillEmoji}`;
  }
  return questIcon || skillEmoji || '✨';
};

export const detectMerchantAvailableClient = (session, inCombat) => {
  if (!session || inCombat) {
    return { available: false, label: 'Talk to Merchant', closedVisible: false, closedMessage: '' };
  }
  if (typeof session.merchant_available === 'boolean') {
    return {
      available: session.merchant_available,
      label: session.merchant_action_label || 'Visit Market / Shop',
      closedVisible: Boolean(!session.merchant_available && session.shop_closed_visible),
      closedMessage: String(session.shop_closed_message || ''),
    };
  }
  const merchant = session.merchant || {};
  const loc = String(session.current_location || '').toLowerCase();
  const shopKeywords = [
    'shop', 'store', 'market', 'bazaar', 'emporium', 'café', 'cafe', 'pharmacy',
    'armory', 'blacksmith', 'weaponsmith', 'convenience', 'boutique',
    'bakery', 'stall', 'merchant', 'trader', 'noodle bar', 'canteen', 'saloon', 'tavern',
    'inn', 'trading post', 'general store', 'guild shop', 'alchemist', 'herbalist', 'forge',
  ];
  const leafLoc = loc.split(/➔|->/).pop()?.trim() || loc;
  const hasShopLoc = shopKeywords.some((k) => leafLoc.includes(k));
  const isAvailable = Boolean(merchant.available || merchant.active || hasShopLoc);
  const flavorName = merchant.flavor_name;
  let label = 'Talk to Merchant';
  if (hasShopLoc && !flavorName) {
    label = 'Visit Market / Shop';
  } else if (flavorName) {
    label = `Trade with ${flavorName}`;
  }
  return { available: isAvailable, label, closedVisible: false, closedMessage: '' };
};

export const EMPTY_DECK_SPELLS = [];
export const DEFAULT_DECK_ATTACKS = [
  { label: '⚔️ Standard Strike', stat: 'STR', chance: 75, description: 'Reliable melee/weapon attack.' },
  { label: '💥 Heavy Power Blow', stat: 'STR', chance: 55, description: 'High-impact strike with extra damage.' },
  { label: '🗡️ Precision Vital Strike', stat: 'AGI', chance: 65, description: 'Aim for weak points.' },
];
export const DEFAULT_DECK_TACTICS = [
  { label: '🛡️ Defensive Stance', stat: 'END', chance: 85, description: 'Brace against incoming attacks.' },
  { label: '👁️ Analyze Weakness', stat: 'PER', chance: 75, description: 'Study enemy patterns for tactical advantage.' },
  { label: '💨 Evasive Feint', stat: 'AGI', chance: 70, description: 'Outmaneuver and reposition.' },
];

const ANOMALOUS_CHECK_ALIASES = new Set([
  'anomalous_incursions',
  'nsfw_gore_anomalous_incursions',
  'furry_anomalous_incursions',
  'nsfw_furry_gore_anomalous_incursions',
  'urban_anomalies',
  'anomalies',
  'anomaly',
  'anomalous',
  'incursions',
  'incursion',
  'mcb',
  'scp',
  'control',
  'anomalous_high_school',
  'anomalous_high',
  'anomalous_school',
  'anomaly_school',
  'anomalous_academy',
]);

const AUTO_NON_LETHAL_SCENARIOS = new Set([
  'high_school_drama',
  'highschool',
  'high_school',
  'high_school_romance',
  'highschool_drama',
  'slice_of_life',
]);

const isAnomalousLike = (scenarioKey) => {
  const s = String(scenarioKey || '').trim().toLowerCase();
  if (!s || s.startsWith('custom')) return false;
  return s.includes('anomalous') || ANOMALOUS_CHECK_ALIASES.has(s);
};

export const isAutoNonLethalScenario = (session) => {
  if (!session || typeof session !== 'object') return false;
  if (session.auto_non_lethal === true) return true;
  if (session.is_non_combat === true && !isAnomalousLike(session.scenario)) return true;
  const norm = String(session.scenario || '')
    .trim()
    .toLowerCase()
    .replace(/[-\s]+/g, '_');
  if (!norm || isAnomalousLike(norm)) return false;
  return AUTO_NON_LETHAL_SCENARIOS.has(norm) || norm.includes('slice_of_life');
};

const DAMAGE_TYPE_ALIASES = {
  slash: ['slash', 'slashing', 'hack'],
  slashing: ['slash', 'slashing', 'hack'],
  hack: ['slash', 'slashing', 'hack'],
  thrust: ['thrust', 'pierce', 'piercing', 'stabbing'],
  pierce: ['thrust', 'pierce', 'piercing', 'stabbing'],
  piercing: ['thrust', 'pierce', 'piercing', 'stabbing'],
  stabbing: ['thrust', 'pierce', 'piercing', 'stabbing'],
  blunt: ['blunt', 'strike', 'crush', 'crushing', 'slam', 'bludgeoning'],
  bludgeoning: ['blunt', 'strike', 'crush', 'crushing', 'slam', 'bludgeoning'],
  ranged: ['ranged', 'ballistic', 'shot', 'bullet', 'arrow'],
  ballistic: ['ranged', 'ballistic', 'shot', 'bullet', 'arrow'],
  fire: ['fire', 'flame', 'burn', 'heat'],
  flame: ['fire', 'flame', 'burn', 'heat'],
  ice: ['ice', 'cold', 'frost', 'chill'],
  cold: ['ice', 'cold', 'frost', 'chill'],
  frost: ['ice', 'cold', 'frost', 'chill'],
  shock: ['shock', 'lightning', 'electric', 'electricity'],
  lightning: ['shock', 'lightning', 'electric', 'electricity'],
  electric: ['shock', 'lightning', 'electric', 'electricity'],
  bio: ['bio', 'poison', 'toxic', 'venom', 'acid', 'corrosive'],
  poison: ['bio', 'poison', 'toxic', 'venom', 'acid', 'corrosive'],
  acid: ['bio', 'poison', 'toxic', 'venom', 'acid', 'corrosive'],
  aether: ['aether', 'hume', 'rift'],
  holy: ['holy', 'radiant', 'divine', 'sacred'],
  radiant: ['holy', 'radiant', 'divine', 'sacred'],
  dark: ['dark', 'shadow', 'necrotic', 'void', 'evil'],
  shadow: ['dark', 'shadow', 'necrotic', 'void', 'evil'],
  energy: ['energy', 'plasma', 'laser'],
  water: ['water', 'aqua', 'hydro', 'tidal', 'ocean', 'torrent', 'rain'],
  aqua: ['water', 'aqua', 'hydro', 'tidal', 'ocean', 'torrent', 'rain'],
  earth: ['earth', 'stone', 'rock', 'terra', 'geomantic', 'boulder', 'ground'],
  stone: ['earth', 'stone', 'rock', 'terra', 'geomantic', 'boulder', 'ground'],
  terra: ['earth', 'stone', 'rock', 'terra', 'geomantic', 'boulder', 'ground'],
  wind: ['wind', 'air', 'gale', 'tempest', 'aero', 'zephyr', 'cyclone', 'breeze'],
  air: ['wind', 'air', 'gale', 'tempest', 'aero', 'zephyr', 'cyclone', 'breeze'],
  gale: ['wind', 'air', 'gale', 'tempest', 'aero', 'zephyr', 'cyclone', 'breeze'],
  physical: ['physical'],
  magical: ['magical', 'arcane', 'sorcery'],
  arcane: ['magical', 'arcane', 'sorcery'],
};

const normalizeDiscoveredList = (...candidates) => {
  for (const list of candidates) {
    if (Array.isArray(list)) {
      return list
        .map((entry) => String(entry || '').trim().toLowerCase())
        .filter((entry) => entry && entry !== '?');
    }
  }
  return [];
};

export const getDiscoveredEnemyWeaknesses = (enemy) => {
  if (!enemy || typeof enemy !== 'object') return [];
  // Fog-of-war safe: NEVER fall back to raw enemy.weaknesses or enemy.hidden_weakness
  return normalizeDiscoveredList(
    enemy.discovered_weaknesses,
    enemy.revealed_weaknesses,
    enemy.display_weaknesses
  );
};

const getDiscoveredEnemyResistances = (enemy) => {
  if (!enemy || typeof enemy !== 'object') return [];
  // Fog-of-war safe: NEVER fall back to raw enemy.resistances
  return normalizeDiscoveredList(
    enemy.discovered_resistances,
    enemy.revealed_resistances,
    enemy.display_resistances
  );
};

const getDiscoveredEnemyImmunities = (enemy) => {
  if (!enemy || typeof enemy !== 'object') return [];
  // Fog-of-war safe: NEVER fall back to raw enemy.immunities
  return normalizeDiscoveredList(
    enemy.discovered_immunities,
    enemy.revealed_immunities,
    enemy.display_immunities
  );
};

const extractCardElements = (item) => {
  if (!item || typeof item !== 'object') return [];
  const raw = [];
  if (item.damage_type) raw.push(item.damage_type);
  if (item.element) raw.push(item.element);
  if (item.inspect_data?.damage_type) raw.push(item.inspect_data.damage_type);
  if (item.inspect_data?.element) raw.push(item.inspect_data.element);
  if (Array.isArray(item.damage_elements)) {
    raw.push(...item.damage_elements);
  }
  if (Array.isArray(item.damage_types)) {
    raw.push(...item.damage_types);
  } else if (item.damage_types && typeof item.damage_types === 'object') {
    raw.push(...Object.keys(item.damage_types));
  }
  if (item.attack_type) {
    const atk = String(item.attack_type).trim().toLowerCase();
    if (DAMAGE_TYPE_ALIASES[atk]) raw.push(atk);
  }
  const seen = new Set();
  const out = [];
  raw.forEach((val) => {
    const key = String(val || '').trim().toLowerCase();
    if (key && !seen.has(key)) {
      seen.add(key);
      out.push(key);
    }
  });
  return out;
};

const matchesDiscoveredTag = (discoveredTags, element) => {
  if (!discoveredTags.length || !element) return false;
  const tagSet = new Set(discoveredTags);
  const aliases = DAMAGE_TYPE_ALIASES[element] || [element];
  return aliases.some((alias) => tagSet.has(alias));
};

export const getDiscoveredTargetMatchups = (target, item) => {
  if (!target || !item) return [];
  const elements = extractCardElements(item);
  if (elements.length === 0) return [];

  const discWeak = getDiscoveredEnemyWeaknesses(target);
  const discResist = getDiscoveredEnemyResistances(target);
  const discImmune = getDiscoveredEnemyImmunities(target);
  if (!discWeak.length && !discResist.length && !discImmune.length) return [];

  const kindsSeen = new Set();
  const badges = [];

  for (const el of elements) {
    if (matchesDiscoveredTag(discImmune, el)) {
      if (!kindsSeen.has('immune')) {
        kindsSeen.add('immune');
        badges.push({
          kind: 'immune',
          icon: '🚫',
          labelKey: 'combat.matchup_immune',
          fallbackLabel: 'Immune',
          className: 'bg-zinc-900/90 border-zinc-500/70 text-zinc-200',
          element: el,
        });
      }
      continue;
    }
    if (matchesDiscoveredTag(discWeak, el)) {
      if (!kindsSeen.has('weak')) {
        kindsSeen.add('weak');
        badges.push({
          kind: 'weak',
          icon: '🔥',
          labelKey: 'combat.matchup_weak',
          fallbackLabel: 'Weak',
          className: 'bg-amber-950/85 border-amber-400/75 text-amber-200',
          element: el,
        });
      }
      continue;
    }
    if (matchesDiscoveredTag(discResist, el)) {
      if (!kindsSeen.has('resist')) {
        kindsSeen.add('resist');
        badges.push({
          kind: 'resist',
          icon: '🛡️',
          labelKey: 'combat.matchup_resist',
          fallbackLabel: 'Resist',
          className: 'bg-sky-950/85 border-sky-400/65 text-sky-200',
          element: el,
        });
      }
    }
  }

  const order = { immune: 0, weak: 1, resist: 2 };
  return badges.sort((a, b) => (order[a.kind] ?? 9) - (order[b.kind] ?? 9));
};

const formatTimeCostChip = (val) => {
  if (val === undefined || val === null || val === '') return '';
  if (typeof val === 'number' && Number.isFinite(val) && val > 0) {
    if (val >= 60 && val % 60 === 0) return `${val / 60}h`;
    return `${Math.round(val)}m`;
  }
  const s = String(val).trim();
  return s && s !== '0' && s !== '0m' ? s : '';
};

const isInternalNodeId = (str) => /^(?:loc|sub|zone|node|realm)_[a-z0-9_]+$/i.test(String(str || '').trim());

const EDGE_HINT_META = {
  overwhelming_edge: {
    key: 'overwhelming_edge',
    icon: '⚡',
    labelKey: 'edge_hint.overwhelming_edge',
    fallbackLabel: 'Strong edge',
    tooltipKey: 'edge_hint.overwhelming_edge_tooltip',
    fallbackTooltip: 'Easy read — strong edge',
    className: 'bg-emerald-950/70 border-emerald-500/50 text-emerald-200',
  },
  clear_edge: {
    key: 'clear_edge',
    icon: '↗',
    labelKey: 'edge_hint.clear_edge',
    fallbackLabel: 'Favorable opening',
    tooltipKey: 'edge_hint.clear_edge_tooltip',
    fallbackTooltip: 'Favorable opening',
    className: 'bg-teal-950/70 border-teal-500/45 text-teal-200',
  },
  even_match: {
    key: 'even_match',
    icon: '⚖️',
    labelKey: 'edge_hint.even_match',
    fallbackLabel: 'Evenly matched',
    tooltipKey: 'edge_hint.even_match_tooltip',
    fallbackTooltip: 'Evenly matched',
    className: 'bg-amber-950/65 border-amber-500/45 text-amber-200',
  },
  uphill: {
    key: 'uphill',
    icon: '🧗',
    labelKey: 'edge_hint.uphill',
    fallbackLabel: 'Composed foe',
    tooltipKey: 'edge_hint.uphill_tooltip',
    fallbackTooltip: 'Composed foe — build rapport or leverage',
    className: 'bg-orange-950/70 border-orange-500/50 text-orange-200',
  },
  formidable: {
    key: 'formidable',
    icon: '🛡️',
    labelKey: 'edge_hint.formidable',
    fallbackLabel: 'Formidable presence',
    tooltipKey: 'edge_hint.formidable_tooltip',
    fallbackTooltip: 'Formidable presence — very tough read',
    className: 'bg-rose-950/70 border-rose-500/55 text-rose-200',
  },
};

export const getEdgeHintMeta = (edgeHint, t = null) => {
  const norm = String(edgeHint || '').trim().toLowerCase();
  const cfg = EDGE_HINT_META[norm];
  if (!cfg) return null;
  const tr = typeof t === 'function' ? t : (_k, fb) => fb;
  return {
    key: cfg.key,
    icon: cfg.icon,
    label: tr(cfg.labelKey, cfg.fallbackLabel),
    tooltip: tr(cfg.tooltipKey, cfg.fallbackTooltip),
    tooltipKey: cfg.tooltipKey,
    fallbackTooltip: cfg.fallbackTooltip,
    className: cfg.className,
  };
};

export const extractChoiceMetadataChips = (choice) => {
  if (!choice || typeof choice !== 'object') return [];
  const chips = [];

  const timeLabel = formatTimeCostChip(
    choice.time_cost ?? choice.duration_minutes ?? choice.skip_minutes ?? choice.time_minutes
  );
  if (timeLabel) {
    chips.push({
      id: 'time',
      icon: '⏱',
      label: timeLabel,
      titleKey: 'combat.meta_time_label',
      fallbackTitle: 'Time cost',
      className: 'bg-slate-900/75 border-slate-500/45 text-slate-200',
    });
  }

  const rawLoc = String(choice.location_label || choice.destination_name || choice.target_location || '').trim();
  if (rawLoc && !isInternalNodeId(rawLoc)) {
    chips.push({
      id: 'location',
      icon: '📍',
      label: rawLoc,
      titleKey: 'combat.meta_location_label',
      fallbackTitle: 'Location',
      className: 'bg-cyan-950/60 border-cyan-500/40 text-cyan-200',
    });
  }

  const rawItem = String(choice.item_name || choice.required_item || choice.item_cost_label || '').trim();
  if (rawItem) {
    chips.push({
      id: 'item',
      icon: '🎒',
      label: rawItem,
      titleKey: 'combat.meta_item_label',
      fallbackTitle: 'Item',
      className: 'bg-emerald-950/60 border-emerald-500/40 text-emerald-200',
    });
  }

  const bondText = String(
    choice.bond_label ||
      choice.affinity_label ||
      choice.bond_hint ||
      choice.affinity_hint ||
      choice.relationship_label ||
      choice.resonance_label ||
      ''
  ).trim();
  if (bondText) {
    chips.push({
      id: 'bond',
      icon: '🤝',
      label: bondText,
      titleKey: 'combat.meta_bond_label',
      fallbackTitle: 'Bond',
      className: 'bg-rose-950/60 border-rose-400/45 text-rose-200',
    });
  }

  return chips;
};
