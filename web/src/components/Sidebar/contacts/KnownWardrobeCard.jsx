import { formatTitle } from '../../../utils/npcDemographics';

/**
 * Fog-of-War masked Known Wardrobe section rendered inside the NPC Persona tab
 * (and non-tabbed Codex cards). Renders core presets and discovered activity kits
 * with one uniform row layout and marks the active outfit with a single Worn chip
 * instead of duplicating it in a separate banner.
 */
export default function KnownWardrobeCard({ npc, showDebug = false, t }) {
  const kw =
    showDebug && npc?.debug_profile?.known_wardrobe
      ? npc.debug_profile.known_wardrobe
      : npc?.known_wardrobe;

  if (!kw || typeof kw !== 'object') {
    return null;
  }

  const presets = kw.presets || {};
  const activityKits = kw.activity_kits || {};
  const currentlyWearing = kw.is_colocated ? kw.currently_wearing : null;
  const wornSummary = String(currentlyWearing?.summary || '').trim();
  const wornKey = wornSummary.toLowerCase();

  const coreRows = [
    { key: 'duty', label: t('social.wardrobe_duty', 'Main / Duty'), entry: presets.duty },
    { key: 'casual', label: t('social.wardrobe_casual', 'Casual'), entry: presets.casual },
    { key: 'sleepwear', label: t('social.wardrobe_sleepwear', 'Sleepwear'), entry: presets.sleepwear },
  ].map(({ key, label, entry }) => {
    const summary = String(entry?.summary || '').trim();
    const isKnown = Boolean((entry?.known || showDebug) && summary && summary !== '???');
    return {
      key,
      label,
      summary,
      isKnown,
      hasGift: Boolean(entry?.has_gift),
      isWorn: false,
    };
  });

  const kitRows = Object.entries(activityKits)
    .filter(([, v]) => v && (v.known || showDebug) && String(v.summary || '').trim())
    .map(([kitKey, kitVal]) => {
      const slug = kitKey.replace(/^activity:/, '');
      const summary = String(kitVal.summary || '').trim();
      return {
        key: kitKey,
        label: t(`social.wardrobe_kits.${slug}`, formatTitle(slug)),
        summary,
        isKnown: true,
        hasGift: Boolean(kitVal?.has_gift),
        isWorn: false,
      };
    });

  const rows = [...coreRows, ...kitRows];
  if (wornKey) {
    const match = rows.find(
      (row) => row.isKnown && row.summary.toLowerCase() === wornKey
    );
    if (match) {
      match.isWorn = true;
    } else {
      rows.unshift({
        key: '__worn__',
        label: t('social.wardrobe_worn', 'Worn'),
        summary: wornSummary,
        isKnown: true,
        hasGift: false,
        isWorn: true,
      });
    }
  }

  const anyKnown = rows.some((row) => row.isKnown);

  return (
    <section className="hk-flat-section text-xs space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-semibold text-gray-100 uppercase tracking-wider whitespace-nowrap">
          👔 {t('social.wardrobe_header', 'Known Wardrobe')}
        </span>
      </div>

      <ul className="space-y-0.5">
        {rows.map(({ key, label, summary, isKnown, hasGift, isWorn }) => (
          <li key={key} className="hk-flat-row items-start text-xs">
            <span className="w-24 shrink-0 text-gray-300 font-medium leading-snug">
              {label}
            </span>
            <span className="min-w-0 flex-1 text-gray-200 leading-snug">
              {isKnown ? (
                summary
              ) : (
                <span className="text-gray-400 italic border-b border-dashed border-gray-400/50">
                  ???
                </span>
              )}
              {isWorn && (
                <span className="hk-chip hk-chip-accent ml-2 text-[11px]">
                  {t('social.wardrobe_worn', 'Worn')}
                </span>
              )}
              {hasGift && (
                <span className="ml-1.5 inline-flex items-center px-1.5 py-0.5 rounded text-[11px] bg-amber-950/70 text-amber-200 border border-amber-700/50">
                  🎁 {t('social.wardrobe_gifted', 'Gifted')}
                </span>
              )}
            </span>
          </li>
        ))}
      </ul>

      {!anyKnown && !showDebug && (
        <div className="text-xs text-gray-300 italic leading-snug">
          {t('social.wardrobe_unlock_hint', 'Meet them at work, off-duty, or at home to witness their outfits.')}
        </div>
      )}
    </section>
  );
}
