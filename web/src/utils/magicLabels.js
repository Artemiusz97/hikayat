import { isAnomalousNpc, normalizeActorName } from './sceneTargets';
import { isAnomalousScenarioKey } from './session';

export const ARCANE_ARTS = ['conduit', 'bastion', 'bane', 'noetics', 'calling', 'flux'];

export const CANONICAL_MAGIC_ELEMENTS = [
  'fire',
  'water',
  'wind',
  'earth',
  'ice',
  'electric',
  'bio',
  'arcane',
  'holy',
  'dark',
  'psychic',
];

export const ANOMALOUS_REATTUNE_ATTRIBUTES = ['aether', 'holy', 'dark', 'psychic'];

export const LEGACY_SCHOOL_TO_ART = {
  evocation: 'conduit',
  conjuration: 'calling',
  abjuration: 'bastion',
  necromancy: 'bane',
  illusion: 'noetics',
  divination: 'noetics',
  enchantment: 'noetics',
  transmutation: 'flux',
};

const ART_DISPLAY_KEYS = {
  arcane: {
    conduit: 'arts.conduit',
    bastion: 'arts.bastion',
    bane: 'arts.bane',
    noetics: 'arts.noetics',
    calling: 'arts.calling',
    flux: 'arts.flux',
  },
  steampunk: {
    conduit: 'arts.aetherics',
    bastion: 'arts.stabilizer',
    bane: 'arts.corrosive',
    noetics: 'arts.mesmerics',
    calling: 'arts.automata',
    flux: 'arts.chrono_steam',
  },
  tech_protocol: {
    conduit: 'arts.overload',
    bastion: 'arts.firewall',
    bane: 'arts.malware',
    noetics: 'arts.neural',
    calling: 'arts.proxies',
    flux: 'arts.overclock',
  },
};

const ARCANE_MODE_TOKENS = new Set([
  'fantasy',
  'dark_fantasy',
  'isekai',
  'isekai_fantasy',
  'nsfw_isekai_fantasy',
  'urban_fantasy',
  'steampunk',
  'magical_academy',
  'academy',
]);

const TECH_PROTOCOL_TOKENS = new Set([
  'cyberpunk',
  'sci_fi',
  'space',
  'scifi',
  'space_frontier',
  'science_fiction',
]);

export function canonicalizeArt(artId) {
  const raw = String(artId || '').trim().toLowerCase();
  if (ARCANE_ARTS.includes(raw)) return raw;
  if (LEGACY_SCHOOL_TO_ART[raw]) return LEGACY_SCHOOL_TO_ART[raw];
  return raw || 'conduit';
}

function collectScenarioTokens(input) {
  if (!input) return [];
  const tokens = [];
  const pushStr = (val) => {
    const clean = String(val || '').trim().toLowerCase();
    if (!clean) return;
    tokens.push(clean);
    clean
      .replace(/^custom_combinator_/, '')
      .split(/[\s,+-]+/)
      .forEach((part) => {
        const norm = part.replace(/-/g, '_').trim();
        if (norm) tokens.push(norm);
      });
  };
  if (typeof input === 'string') {
    pushStr(input);
  } else if (typeof input === 'object') {
    ['key', 'scenario', 'base_scenario', 'genre'].forEach((f) => pushStr(input[f]));
    ['tags', 'combinator_genres'].forEach((f) => {
      const raw = input[f];
      if (Array.isArray(raw)) raw.forEach(pushStr);
      else if (typeof raw === 'string') pushStr(raw);
    });
  }
  return tokens;
}

export function isSteampunkScenario(sessionOrScenario) {
  return collectScenarioTokens(sessionOrScenario).some(
    (tok) => tok.includes('steampunk') || tok.includes('clockwork')
  );
}

export function resolveSpellSystemMode(sessionOrScenario) {
  if (!sessionOrScenario) return 'arcane';
  if (typeof sessionOrScenario === 'object') {
    const explicit = String(
      sessionOrScenario.spell_system_mode || sessionOrScenario.magic_mode || ''
    )
      .trim()
      .toLowerCase();
    if (['anomalous', 'arcane', 'tech_protocol', 'none'].includes(explicit)) {
      return explicit;
    }
    if (sessionOrScenario.max_ult_pips) return 'anomalous';
  }
  const tokens = collectScenarioTokens(sessionOrScenario);
  if (tokens.length === 0) return 'arcane';
  if (
    tokens.some((tok) => isAnomalousScenarioKey(tok) || tok.includes('anomalous'))
  ) {
    return 'anomalous';
  }
  if (tokens.some((tok) => ARCANE_MODE_TOKENS.has(tok) || tok.includes('fantasy') || tok.includes('steampunk') || tok.includes('isekai'))) {
    return 'arcane';
  }
  if (tokens.some((tok) => TECH_PROTOCOL_TOKENS.has(tok) || tok.includes('cyberpunk') || tok.includes('sci_fi') || tok.includes('scifi'))) {
    return 'tech_protocol';
  }
  return 'none';
}

export function getArtDisplayKey(artId, sessionOrScenario = null) {
  const canon = canonicalizeArt(artId);
  const mode = resolveSpellSystemMode(sessionOrScenario);
  let bucket = 'arcane';
  if (mode === 'tech_protocol') bucket = 'tech_protocol';
  else if (mode === 'arcane' && isSteampunkScenario(sessionOrScenario)) bucket = 'steampunk';
  return ART_DISPLAY_KEYS[bucket]?.[canon] || `arts.${canon}`;
}

export function resolveArtLabel(t, artId, sessionOrScenario = null) {
  const key = getArtDisplayKey(artId, sessionOrScenario);
  const fallback = key.replace(/^arts\./, '').replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
  const translated = t(key, { defaultValue: fallback });
  return translated && translated !== key ? translated : fallback;
}

export function resolveRuneLabel(t, runeId) {
  const norm = String(runeId || '').trim().toLowerCase();
  const fallback = norm.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
  return t(`runes.${norm}`, { defaultValue: fallback });
}

export function resolveRuneDescription(t, runeId) {
  const norm = String(runeId || '').trim().toLowerCase();
  return t(`runes.descriptions.${norm}`, { defaultValue: '' });
}

export function isCastModeLockedStandard(spell) {
  if (!spell || typeof spell !== 'object') return false;
  const sid = String(spell.spell_id || spell.id || '').trim().toLowerCase();
  if (
    spell.is_basic_strike ||
    spell.is_awakened_basic ||
    sid.startsWith('awk_basic_') ||
    (spell.is_ultimate && Number(spell.pip_cost || 0) > 0) ||
    spell.is_pact_skill ||
    sid.startsWith('pact_')
  ) {
    return false;
  }
  if (String(spell.cast_mode_locked || '').trim().toLowerCase() === 'standard') return true;
  if (sid === 'clarity_t3_st' || sid === 'mana_tide_t2_st') return true;
  return false;
}

export function isCastModeEligible(spell) {
  if (!spell || typeof spell !== 'object') return false;
  const sid = String(spell.spell_id || spell.id || '').trim().toLowerCase();
  if (spell.is_basic_strike || spell.is_awakened_basic || sid.startsWith('awk_basic_')) {
    return false;
  }
  if (spell.is_ultimate && Number(spell.pip_cost || 0) > 0) return false;
  if (spell.is_pact_skill || sid.startsWith('pact_')) return false;
  if (Number(spell.mp_cost || 0) <= 0) return false;
  return true;
}

export function computeCastModePriority(baseInitPriority, castMode) {
  const base = Number.isFinite(Number(baseInitPriority)) ? Number(baseInitPriority) : 0;
  if (castMode === 'snap') return base < 0 ? 0 : 20;
  if (castMode === 'overcast') return -25;
  return base;
}

export function computeCastModeMp(baseMpCost, castMode) {
  const base = Math.max(0, Number(baseMpCost || 0));
  if (base <= 0) return 0;
  if (castMode === 'snap') return Math.max(1, Math.round(base * 0.75));
  if (castMode === 'overcast') return Math.max(1, Math.round(base * 1.5));
  return base;
}

export function supportsAllyTargetPicker(spell) {
  if (!spell || typeof spell !== 'object') return false;
  const sid = String(spell.spell_id || spell.id || '').trim().toLowerCase();
  if (
    spell.is_ultimate ||
    spell.is_pact_skill ||
    spell.is_basic_strike ||
    spell.is_awakened_basic ||
    spell.aoe_party ||
    spell.heals_party_pct ||
    spell.party_heal_amount ||
    spell.party_temp_hp_shield ||
    spell.target_type === 'summon' ||
    sid === 'elemental_imbue_t3_st' ||
    sid === 'clarity_t3_st' ||
    sid === 'mana_tide_t2_st'
  ) {
    return false;
  }
  const disc = String(spell.discipline || '').trim().toLowerCase();
  const ttype = String(spell.target_type || '').trim().toLowerCase();
  const art = canonicalizeArt(spell.art || spell.school);
  return disc === 'support' || ttype === 'support' || art === 'bastion';
}

export function getAllyTargetOptions(session, character, currentUserId, t) {
  const selfName = String(character?.name || '').trim();
  const selfLabel = selfName
    ? `${selfName} (${t('character.ooc_target_self', 'Self')})`
    : t('character.ooc_target_self', 'Self');
  const options = [{ key: 'self', value: selfName || 'self', label: selfLabel }];
  const seen = new Set(selfName ? [selfName.toLowerCase()] : []);

  const npcs = Array.isArray(session?.party_npcs) ? session.party_npcs : [];
  for (const entry of npcs) {
    if (!entry) continue;
    if (typeof entry === 'object') {
      if (isAnomalousNpc(entry)) continue;
      if (
        entry.is_summon ||
        entry.is_autonomous_construct ||
        entry.spirit_court ||
        String(entry.npc_type || '').toLowerCase() === 'summon'
      ) {
        continue;
      }
      if (entry.hp !== undefined && Number(entry.hp) <= 0) continue;
    }
    const name = normalizeActorName(entry);
    if (!name || seen.has(name.toLowerCase())) continue;
    seen.add(name.toLowerCase());
    options.push({ key: `companion:${name.toLowerCase()}`, value: name, label: name });
  }

  return options;
}

export function buildMediumLoopBadges(mediumLoopState, constructStatus, t) {
  const badges = [];
  const state = mediumLoopState && typeof mediumLoopState === 'object' ? mediumLoopState : null;
  if (state) {
    const imbueTurns = Number(state.imbue_turns || 0);
    if (imbueTurns > 0) {
      badges.push({
        key: 'ordnance_imbued',
        label: t('awakened.medium_loops.ordnance_imbued', {
          turns: imbueTurns,
          defaultValue: `Imbued [${imbueTurns}t]`,
        }),
        tooltip: t(
          'awakened.medium_loops.ordnance_imbued_tooltip',
          'Ordnance Imbued: Weapon attacks carry active Resonance elemental damage and extra Poise shred.'
        ),
        className: 'bg-amber-950/75 border-amber-500/60 text-amber-200',
      });
    }
    const somaticTurns = Number(state.somatic_overdrive_turns || 0);
    if (somaticTurns > 0) {
      badges.push({
        key: 'somatic_overdrive',
        label: t('awakened.medium_loops.somatic_overdrive', {
          turns: somaticTurns,
          defaultValue: `Overdrive [${somaticTurns}t]`,
        }),
        tooltip: t(
          'awakened.medium_loops.somatic_overdrive_tooltip',
          'Somatic Overdrive: Heightened evasion and close-range melee synergy.'
        ),
        className: 'bg-emerald-950/75 border-emerald-500/60 text-emerald-200',
      });
    }
    const resFocus = Number(state.resonance_focus || 0);
    if (resFocus > 0 || state.ability_medium === 'direct_manifestation') {
      badges.push({
        key: 'resonance_focus',
        label: t('awakened.medium_loops.resonance_focus', {
          stacks: resFocus,
          defaultValue: `Focus [${resFocus}/3]`,
        }),
        tooltip: t(
          'awakened.medium_loops.resonance_focus_tooltip',
          'Resonance Focus: +5% ACC & +5% Crit per stack on consecutive Awakened abilities; resets on non-ability turn.'
        ),
        className: 'bg-violet-950/75 border-violet-500/60 text-violet-200',
      });
    }
    const cInfo = state.construct || constructStatus;
    if (cInfo && typeof cInfo === 'object') {
      badges.push({
        key: 'construct',
        label: t('awakened.construct_active', {
          name: cInfo.name || 'Construct',
          hp: cInfo.hp ?? 0,
          max_hp: cInfo.max_hp ?? 1,
          defaultValue: `Construct: ${cInfo.name || 'Construct'} (${cInfo.hp ?? 0}/${cInfo.max_hp ?? 1} HP)`,
        }),
        tooltip: t(
          'awakened.medium_loops.construct_tooltip',
          'Active Autonomous Construct fighting alongside you.'
        ),
        className: 'bg-cyan-950/75 border-cyan-500/60 text-cyan-200',
      });
    } else if (state.ability_medium === 'autonomous_construct') {
      badges.push({
        key: 'construct_standby',
        label: t('awakened.medium_loops.construct_standby', 'Construct Ready'),
        tooltip: t(
          'awakened.medium_loops.construct_standby_tooltip',
          'Autonomous Construct is ready to deploy.'
        ),
        className: 'bg-cyan-950/55 border-cyan-700/50 text-cyan-300',
      });
    }
    if (state.resonance_scan_active) {
      badges.push({
        key: 'resonance_scan_active',
        label: t('awakened.medium_loops.resonance_scan_active', 'Resonance Scan Active'),
        tooltip: t(
          'awakened.medium_loops.resonance_scan_tooltip',
          'Resonance Scan Active: Weaknesses and anomalies are flagged for follow-up strikes.'
        ),
        className: 'bg-sky-950/75 border-sky-400/60 text-sky-200',
      });
    }
  } else if (constructStatus && typeof constructStatus === 'object') {
    badges.push({
      key: 'construct',
      label: t('awakened.construct_active', {
        name: constructStatus.name || 'Construct',
        hp: constructStatus.hp ?? 0,
        max_hp: constructStatus.max_hp ?? 1,
        defaultValue: `Construct: ${constructStatus.name || 'Construct'} (${constructStatus.hp ?? 0}/${constructStatus.max_hp ?? 1} HP)`,
      }),
      tooltip: t(
        'awakened.medium_loops.construct_tooltip',
        'Active Autonomous Construct fighting alongside you.'
      ),
      className: 'bg-cyan-950/75 border-cyan-500/60 text-cyan-200',
    });
  }
  return badges;
}
