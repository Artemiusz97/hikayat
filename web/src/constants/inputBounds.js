/**
 * Canonical frontend mirror of mechanics/system/text_bounds.py.
 * Keep values strictly synchronized (verified by tests/test_discord_era_cleanup_wave_b.py).
 */
export const INPUT_BOUNDS = Object.freeze({
  HERO_NAME_MAX: 60,
  CUSTOM_GENDER_MAX: 50,
  CUSTOM_RACE_MAX: 60,
  WEAPON_DESC_MAX: 500,
  CLASS_DESC_MAX: 2000,
  RACE_DESC_MAX: 2000,
  PLAYER_ACTION_MAX: 1000,
  PLAYER_DM_MAX: 1000,
  PARTY_CHAT_MAX: 500,
});

export const ROSTER_LIMITS = Object.freeze({
  MAX_CHARACTERS_PER_USER: 6,
  MAX_ACTIVE_SESSION_SLOTS: 6,
  MAX_PARTY_SIZE: 4,
  MAX_TEMP_COMPANIONS: 3,
});
