/**
 * Selects 2-3 localized, atmospheric in-character TTFT loading interlude quips
 * with zero LLM calls, zero raw numbers, and zero mechanics/stat leakage.
 */

const pushUnique = (list, value, maxItems = 3) => {
  const clean = String(value || '').trim();
  if (!clean || list.includes(clean) || list.length >= maxItems) return;
  list.push(clean);
};

export function selectLoadingInterludes(context, t) {
  const ctx = context && typeof context === 'object' ? context : {};
  const list = [];

  if (ctx.inCombat) {
    pushUnique(
      list,
      t('feed.interlude_combat_1', 'Steel holds steady between one heartbeat and the next...')
    );
    pushUnique(
      list,
      t('feed.interlude_combat_2', 'Footwork shifts as everyone reads the opening...')
    );
  }

  if (ctx.inStealth && list.length < 3) {
    pushUnique(
      list,
      t('feed.interlude_stealth', 'Shadows stretch quiet while footsteps linger beyond the edge...')
    );
  }

  if (ctx.dialoguePartner && list.length < 3) {
    pushUnique(
      list,
      t('feed.interlude_dialogue', {
        npc: ctx.dialoguePartner,
        defaultValue: `${ctx.dialoguePartner} pauses a beat, weighing every word...`,
      })
    );
  }

  const weatherLow = String(ctx.weather || '').trim().toLowerCase();
  if (weatherLow && list.length < 3) {
    if (/(rain|storm|drizzle|downpour|thunder|shower)/.test(weatherLow)) {
      pushUnique(
        list,
        t('feed.interlude_weather_rain', 'Rain drums steadily along the eaves as the moment turns...')
      );
    } else if (/(snow|blizzard|frost|sleet|hail|ice)/.test(weatherLow)) {
      pushUnique(
        list,
        t('feed.interlude_weather_snow', 'Cold air hangs still, catching drifting flecks of frost...')
      );
    } else if (/(fog|mist|haze|overcast)/.test(weatherLow)) {
      pushUnique(
        list,
        t('feed.interlude_weather_fog', 'Pale mist curls softly around the quiet edges of the scene...')
      );
    }
  }

  if (
    ctx.companionName &&
    String(ctx.companionName).toLowerCase() !== String(ctx.dialoguePartner || '').toLowerCase() &&
    list.length < 3
  ) {
    pushUnique(
      list,
      t('feed.interlude_companion', {
        companion: ctx.companionName,
        defaultValue: `${ctx.companionName} glances toward you, ready to follow your lead...`,
      })
    );
  }

  pushUnique(
    list,
    t('feed.interlude_generic_1', 'The hush between moments stretches as the scene shifts...')
  );
  pushUnique(
    list,
    t('feed.interlude_generic_2', 'Ink dries slow while the next beat takes shape...')
  );
  pushUnique(
    list,
    t('feed.interlude_generic_3', 'Quiet details settle into place around you...')
  );

  return list.slice(0, 3);
}
