export const ACTION_LENS_TABS = ['all', 'quest', 'social', 'room', 'travel'];

export const DIALOGUE_CATEGORY_TABS = [
  'all',
  'quest',
  'friendly',
  'funny',
  'deep',
  'flirty',
  'lewd',
  'bold',
  'utility',
  'exit',
];

const VALID_LENSES = new Set(['quest', 'social', 'room', 'travel', 'general']);
const VALID_SOCIAL_CATEGORIES = new Set([
  'friendly',
  'funny',
  'deep',
  'flirty',
  'lewd',
  'bold',
  'quest',
  'utility',
  'exit',
]);
const LEGACY_SOCIAL_CATEGORY_MAP = {
  friendly_situational: 'friendly',
  humor_banter: 'funny',
  get_to_know: 'deep',
  callbacks_history: 'deep',
  flirt_chemistry: 'flirty',
  friction_rivalry: 'bold',
};

export function resolveChoiceSocialCategory(choice) {
  if (!choice || typeof choice !== 'object') return null;
  const raw = String(choice.social_category || '').trim().toLowerCase();
  if (VALID_SOCIAL_CATEGORIES.has(raw)) return raw;
  if (LEGACY_SOCIAL_CATEGORY_MAP[raw]) return LEGACY_SOCIAL_CATEGORY_MAP[raw];

  const intentLow = String(choice.intent || '').trim().toLowerCase();
  if (choice.ends_dialogue || choice._pinned_dialogue_exit || intentLow === 'dialogue_exit') {
    return 'exit';
  }
  if (resolveChoiceActionLens(choice) === 'quest') {
    return 'quest';
  }
  if (
    choice._convince_stay ||
    choice._privacy_nudge ||
    choice.is_privacy_nudge ||
    ['phone_contact_exchange', 'party_recruit', 'gift_offer'].includes(intentLow)
  ) {
    return 'utility';
  }
  return null;
}

export function resolveChoiceActionLens(choice) {
  if (!choice || typeof choice !== 'object') return 'general';
  const explicit = String(choice.action_lens || '').trim().toLowerCase();
  if (VALID_LENSES.has(explicit)) return explicit;

  const lbl = String(choice.label || choice.text || choice.action || '').trim();
  const lblLow = lbl.toLowerCase();
  const intentLow = String(choice.intent || '').trim().toLowerCase();
  const subIntentLow = String(choice.sub_intent || '').trim().toLowerCase();
  const questIcon = String(choice.quest_icon || '').trim();
  const skillEmoji = String(choice.skill_emoji || '').trim();
  const qid = String(choice.quest_id || '').trim();

  const isBoardBrowse = [
    'contract board',
    'notice board',
    'bounty board',
    'bulletin board',
    'quest board',
  ].some((k) => lblLow.includes(k));

  if (
    choice.is_quest_action ||
    choice.is_story_quest ||
    choice.is_climax_action ||
    choice._python_verified_quest ||
    choice._quest_dialogue_handoff ||
    choice._active_quest_inquiry ||
    (Array.isArray(choice.clue_pair_ids) && choice.clue_pair_ids.length > 0) ||
    choice.incursion_action ||
    choice.site_action ||
    ['⚡', '⭐', '🎯', '💌'].includes(questIcon) ||
    subIntentLow === 'deduce_clues' ||
    ['investigate_clue', 'anomalous_incursion_action', 'anomalous_site_action'].includes(intentLow) ||
    (Boolean(qid) && !isBoardBrowse)
  ) {
    return 'quest';
  }

  if (
    choice.target_prop_slug ||
    choice.prop_action ||
    choice._tactical_cover_choice ||
    choice.pickup_item_name ||
    choice._access_barrier ||
    ['pickup_item', 'step_out_cover', 'hide', 'search_prop', 'move_to_prop', 'redress'].includes(subIntentLow) ||
    ['area_scout', 'stealth_covert', 'rest_sleep'].includes(intentLow) ||
    [
      'pick up ',
      'search ',
      'inspect ',
      'examine ',
      'take cover',
      'step out',
      'look around',
      'observe ',
      'redress',
      'put down what you are carrying',
      'sleep ',
      'camp ',
      'rest ',
      'lockpick',
      'pick the lock',
    ].some((k) => lblLow.includes(k))
  ) {
    return 'room';
  }

  if (
    ['movement', 'fast_travel'].includes(intentLow) ||
    Boolean(choice.target_node_id) ||
    Boolean(choice.target_location) ||
    Boolean(choice.target_realm_id) ||
    skillEmoji === '🚶' ||
    [
      'travel ',
      'head to ',
      'head toward ',
      'head for ',
      'walk to ',
      'walk toward ',
      'go to ',
      'return to ',
      'step through',
      'enter the',
      'leave the',
      'depart ',
      'journey ',
      'udaj się',
      'idź do',
      'pergi ke',
      'menuju ke',
      '前往',
      '去往',
      'gehe zu',
      'gehe nach',
      'reise ',
    ].some((k) => lblLow.includes(k))
  ) {
    return 'travel';
  }

  if (
    choice._companion_speak_choice ||
    choice._npc_speak_choice ||
    choice._overhear_choice ||
    Boolean(choice.target_npc) ||
    choice.ends_dialogue ||
    choice.dismisses_npc ||
    choice._pinned_dialogue_exit ||
    choice._privacy_nudge ||
    choice.is_privacy_nudge ||
    choice._convince_stay ||
    choice._intimate_scene_choice ||
    ['eavesdrop', 'overhear', 'listen_in'].includes(subIntentLow) ||
    [
      'dialogue_init',
      'dialogue_turn',
      'dialogue_exit',
      'dialogue',
      'social_interaction',
      'social_observe',
      'flirt',
      'gift_offer',
      'phone_contact_exchange',
      'party_recruit',
      'join_activity',
      'epistemic_containment',
    ].includes(intentLow) ||
    [
      'speak with',
      'talk to',
      'talk with',
      'ask ',
      'greet ',
      'chat ',
      'flirt',
      'compliment',
      'tease',
      'banter',
      'comfort ',
      'reassure ',
      'confront ',
      'negotiate',
      'excuse yourself',
      'say goodbye',
      'inquire about',
    ].some((k) => lblLow.includes(k))
  ) {
    return 'social';
  }

  return 'general';
}
