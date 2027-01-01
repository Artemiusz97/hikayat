/**
 * Shared localization formatters for dynamic actor postures, actions, and garment states.
 */

export const formatLocalizedPosture = (rawPosture, t) => {
  const txt = String(rawPosture || '').trim();
  if (!txt) return '';
  const low = txt.toLowerCase();
  const translate = typeof t === 'function' ? t : (_k, fb) => fb;

  const known = {
    'standing': translate('scene.posture_standing', 'Standing'),
    'standing close': translate('scene.posture_standing_close', 'Standing close'),
    'standing nearby': translate('scene.posture_standing_nearby', 'Standing nearby'),
    'standing alert': translate('scene.posture_standing_alert', 'Standing alert'),
    'sitting': translate('scene.posture_sitting', 'Sitting'),
    'seated': translate('scene.posture_seated', 'Seated'),
    'seated upright': translate('scene.posture_seated_upright', 'Seated upright'),
    'seated nearby': translate('scene.posture_seated_nearby', 'Seated nearby'),
    'kneeling': translate('scene.posture_kneeling', 'Kneeling'),
    'kneeling between thighs': translate('scene.posture_kneeling_between_thighs', 'Kneeling between thighs'),
    'kneeling before partner': translate('scene.posture_kneeling_before_partner', 'Kneeling before partner'),
    'kneeling behind partner': translate('scene.posture_kneeling_behind_partner', 'Kneeling behind partner'),
    'crouching': translate('scene.posture_crouching', 'Crouching'),
    'lying on back': translate('scene.posture_lying_on_back', 'Lying on back'),
    'lying head-to-foot': translate('scene.posture_lying_head_to_foot', 'Lying head-to-foot'),
    'reclining': translate('scene.posture_reclining', 'Reclining'),
    'reclining close': translate('scene.posture_reclining_close', 'Reclining close'),
    'reclining beside': translate('scene.posture_reclining_beside', 'Reclining beside'),
    'straddling lap': translate('scene.posture_straddling_lap', 'Straddling lap'),
    'on hands and knees': translate('scene.posture_on_hands_and_knees', 'On hands and knees'),
    'leaning over partner': translate('scene.posture_leaning_over_partner', 'Leaning over partner'),
    'leaning against wall': translate('scene.posture_leaning_against_wall', 'Leaning against wall'),
    'resting in embrace': translate('scene.posture_resting_in_embrace', 'Resting in embrace'),
    'resting close in embrace': translate('scene.posture_resting_close_embrace', 'Resting close in embrace'),
  };

  if (known[low]) return known[low];
  // Split optional " on <surface>" suffix so core posture translates cleanly
  const onIdx = low.indexOf(' on ');
  if (onIdx > 0) {
    const baseKey = low.slice(0, onIdx).trim();
    const surf = txt.slice(onIdx + 4).trim();
    if (known[baseKey]) {
      return `${known[baseKey]} · ${surf}`;
    }
  }
  return txt;
};

export const formatLocalizedAction = (rawAction, t) => {
  const txt = String(rawAction || '').trim();
  if (!txt) return '';
  const low = txt.toLowerCase();
  const translate = typeof t === 'function' ? t : (_k, fb) => fb;

  const known = {
    'exploring': translate('scene.action_exploring', 'Exploring'),
    'examining': translate('scene.action_examining', 'Examining'),
    'investigating': translate('scene.action_investigating', 'Investigating'),
    'scouting': translate('scene.action_scouting', 'Scouting'),
    'sneaking': translate('scene.action_sneaking', 'Sneaking'),
    'hiding': translate('scene.action_hiding', 'Hiding'),
    'taking cover': translate('scene.action_taking_cover', 'Taking cover'),
    'resting': translate('scene.action_resting', 'Resting'),
    'trading': translate('scene.action_trading', 'Trading'),
    'in combat': translate('scene.action_in_combat', 'In combat'),
    'in class': translate('scene.action_in_class', 'In class'),
    'taking exam': translate('scene.action_taking_exam', 'Taking exam'),
    'giving oral': translate('scene.action_giving_oral', 'Giving oral'),
    'receiving oral': translate('scene.action_receiving_oral', 'Receiving oral'),
    'mutual oral': translate('scene.action_mutual_oral', 'Mutual oral'),
    'using hands': translate('scene.action_using_hands', 'Using hands'),
    'receiving manual': translate('scene.action_receiving_manual', 'Receiving manual'),
    'intercourse': translate('scene.action_moving_together', 'Moving together'),
    'moving together': translate('scene.action_moving_together', 'Moving together'),
    'holding hips': translate('scene.action_holding_hips', 'Holding hips'),
    'thrusting from behind': translate('scene.action_thrusting_behind', 'Thrusting from behind'),
    'pressed close': translate('scene.action_pressed_close', 'Pressed close'),
    'riding on top': translate('scene.action_riding_on_top', 'Riding on top'),
    'riding on lap': translate('scene.action_riding_on_lap', 'Riding on lap'),
    'taking from behind': translate('scene.action_taking_from_behind', 'Taking from behind'),
    'taking from side': translate('scene.action_taking_from_side', 'Taking from side'),
    'anal intercourse': translate('scene.action_anal_intercourse', 'Anal intercourse'),
    'giving anal': translate('scene.action_giving_anal', 'Giving anal'),
    'receiving anal': translate('scene.action_receiving_anal', 'Receiving anal'),
    'self-pleasure': translate('scene.action_self_pleasure', 'Self-pleasure'),
    'self-pleasure together': translate('scene.action_self_pleasure_together', 'Self-pleasure together'),
    'watching closely': translate('scene.action_watching_closely', 'Watching closely'),
    'caressing closely': translate('scene.action_caressing_closely', 'Caressing closely'),
    'kissing and touching': translate('scene.action_kissing_touching', 'Kissing & touching'),
    'kissing and caressing': translate('scene.action_kissing_caressing', 'Kissing & caressing'),
    'foreplay': translate('scene.action_kissing_caressing', 'Kissing & caressing'),
    'talking closely': translate('scene.action_talking_closely', 'Talking closely'),
    'flirting closely': translate('scene.action_flirting_closely', 'Flirting closely'),
    'sharing heated glances': translate('scene.action_heated_glances', 'Sharing heated glances'),
    'intimate touching': translate('scene.action_intimate_touching', 'Intimate touching'),
    'cuddling in aftercare': translate('scene.action_cuddling_aftercare', 'Cuddling in aftercare'),
    'resting in aftercare': translate('scene.action_resting_aftercare', 'Resting in aftercare'),
    'talking with you': translate('scene.talking_with_you', 'Talking with you'),
  };

  if (known[low]) return known[low];
  if (low.startsWith('talking with ')) {
    return `${translate('scene.action_talking_with', 'Talking with')} ${txt.slice(13).trim()}`;
  }
  if (low.startsWith('fighting ')) {
    return `${translate('scene.action_fighting', 'Fighting')} ${txt.slice(9).trim()}`;
  }
  return txt;
};

export const formatGarmentStateLabel = (rawState, t) => {
  const st = String(rawState || 'worn').trim().toLowerCase();
  const translate = typeof t === 'function' ? t : (_k, fb) => fb;
  if (st === 'none') return translate('scene.garment_none', 'None');
  if (st === 'disheveled') return translate('scene.garment_disheveled', 'Disheveled');
  if (st === 'displaced') return translate('scene.garment_displaced', 'Pulled aside');
  if (st === 'removed') return translate('scene.garment_removed', 'Off');
  return translate('scene.garment_worn', 'Worn');
};

export const formatGarmentDisplayName = (rawName, t) => {
  const txt = String(rawName || '').trim();
  if (!txt) return '';
  const low = txt.toLowerCase();
  const translate = typeof t === 'function' ? t : (_k, fb) => fb;
  if (low === 'bra') return translate('scene.garment_slot_bra', 'Bra');
  if (low === 'underwear') return translate('scene.garment_slot_underwear', 'Underwear');
  if (low === 'top') return translate('scene.garment_slot_top', 'Top');
  if (low === 'bottom') return translate('scene.garment_slot_bottom', 'Bottom');
  if (low === 'outerwear') return translate('scene.garment_slot_outerwear', 'Outerwear');
  return txt;
};

export const formatStatusEffectChip = (rawStatus, t) => {
  const txt = String(rawStatus || '').trim();
  if (!txt) return '';
  const low = txt.toLowerCase();
  const translate = typeof t === 'function' ? t : (_k, fb) => fb;
  if (low === 'wet') return translate('scene.wet_badge', 'Wet');
  if (low === 'bloodied') return translate('scene.bloodied_badge', 'Bloodied');
  if (low === 'in cover') return translate('scene.in_cover_badge', 'In Cover');
  if (low === 'lustful') return translate('social.drives.lustful', 'Lustful');
  if (low === 'wants romance') return translate('social.drives.wants_romance', 'Wants Romance');
  if (low === 'afterglow') return translate('social.drives.afterglow', 'Afterglow');
  if (low === 'flustered') return translate('scene.status_flustered', 'Flustered');
  if (low === 'aroused') return translate('scene.status_aroused', 'Aroused');
  if (low === 'put off') return translate('scene.status_put_off', 'Put Off');
  if (low === 'hypersensitive') return translate('scene.status_hypersensitive', 'Hypersensitive');
  if (low === 'refractory' || low === 'refractory recovery') return translate('scene.status_refractory', 'Refractory');
  if (low === 'exhausted') return translate('scene.status_exhausted', 'Exhausted');
  return txt;
};

export const formatClothingSummary = (rawSummary, t) => {
  const txt = String(rawSummary || '').trim();
  if (!txt) return '';
  const translate = typeof t === 'function' ? t : (_k, fb) => fb;
  const knownBadges = [
    ['Fully Clothed', 'scene.clothing_summary_fully_clothed'],
    ['Disheveled', 'scene.clothing_summary_disheveled'],
    ['Underwear Only', 'scene.clothing_summary_underwear_only'],
    ['Topless', 'scene.clothing_summary_topless'],
    ['Shirtless', 'scene.clothing_summary_shirtless'],
    ['Bottomless', 'scene.clothing_summary_bottomless'],
    ['Fully Naked', 'scene.clothing_summary_fully_naked'],
  ];
  const low = txt.toLowerCase();
  for (const [enLabel, i18nKey] of knownBadges) {
    if (low.startsWith(enLabel.toLowerCase())) {
      const suffix = txt.slice(enLabel.length);
      return `${translate(i18nKey, enLabel)}${suffix}`;
    }
  }
  return txt;
};
