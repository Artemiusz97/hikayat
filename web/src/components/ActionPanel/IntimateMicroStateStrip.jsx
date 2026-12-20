import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronDown, MapPin, Sparkles } from 'lucide-react';
import {
  getIntimacyStageLabel,
  getLocalizedActTypeLabel,
  resolveIntimacyStageKey,
} from '../../utils/excitementMeter';

const humanizeToken = (raw) =>
  String(raw || '')
    .trim()
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (ch) => ch.toUpperCase());

export default function IntimateMicroStateStrip({ session }) {
  const { t } = useTranslation();
  const [collapsed, setCollapsed] = useState(false);

  const ms = session?.intimate_micro_state;
  if (!ms?.visible) {
    return null;
  }

  const stageKey = resolveIntimacyStageKey(ms.stage_key || ms.stage);
  const stageLabel = stageKey ? getIntimacyStageLabel(stageKey, t) : '';
  const actLabel = ms.act_type ? getLocalizedActTypeLabel(ms.act_type, t) : '';
  const posKey = String(ms.scene_position || '').trim().toLowerCase();
  const posLabel = posKey
    ? t(`scene.positions.${posKey}`, humanizeToken(posKey))
    : '';
  const surfaceLabel = String(ms.contact_surface || '').trim();
  const actors = Array.isArray(ms.actors) ? ms.actors : [];

  const sectionLabel = t('scene.intimate_state_label', 'Scene State');

  return (
    <section
      data-testid="intimate-micro-state-strip"
      aria-label={sectionLabel}
      className="mb-2 rounded-xl border border-rose-400/25 bg-rose-950/15 px-3 py-2 text-xs text-rose-100"
    >
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex flex-wrap items-center gap-1.5 min-w-0 leading-snug">
          <span className="inline-flex items-center gap-1 font-semibold text-rose-200">
            <Sparkles size={12} className="text-rose-300 shrink-0" aria-hidden="true" />
            <span>{sectionLabel}</span>
          </span>
          {stageLabel && (
            <span className="rounded-md border border-pink-400/35 bg-pink-500/20 px-1.5 py-0.5 text-[10.5px] font-medium text-pink-100 leading-snug">
              {stageLabel}
            </span>
          )}
          {actLabel && (
            <span className="rounded-md border border-rose-400/30 bg-rose-500/15 px-1.5 py-0.5 text-[10.5px] font-medium text-rose-100 leading-snug">
              {actLabel}
            </span>
          )}
          {posLabel && (
            <span className="rounded-md border border-amber-400/30 bg-amber-500/15 px-1.5 py-0.5 text-[10.5px] text-amber-100 leading-snug">
              {t('scene.intimate_position_label', 'Position')}: {posLabel}
            </span>
          )}
          {surfaceLabel && (
            <span className="inline-flex items-center gap-1 rounded-md border border-fantasy-border/35 bg-black/25 px-1.5 py-0.5 text-[10.5px] text-gray-200 leading-snug">
              <MapPin size={10} className="text-rose-300 shrink-0" aria-hidden="true" />
              <span>
                {t('scene.intimate_surface_label', 'Surface')}: {surfaceLabel}
              </span>
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={() => setCollapsed((v) => !v)}
          aria-expanded={!collapsed}
          aria-label={collapsed ? t('nav.expand', 'Expand') : t('nav.collapse', 'Collapse')}
          className="inline-flex h-6 w-6 items-center justify-center rounded-md text-rose-200/80 transition-colors hover:bg-rose-500/20 hover:text-rose-100 shrink-0"
        >
          <ChevronDown
            size={14}
            aria-hidden="true"
            className={`transition-transform duration-200 ${collapsed ? '' : 'rotate-180'}`}
          />
        </button>
      </div>

      {!collapsed && actors.length > 0 && (
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5 border-t border-rose-400/20 pt-1.5 leading-snug">
          {actors.map((actor, idx) => {
            const displayName = actor?.is_player
              ? t('scene.intimate_actor_you', 'You')
              : String(actor?.name || 'Partner');
            const wornList = Array.isArray(actor?.worn_garments)
              ? actor.worn_garments.filter(Boolean)
              : [];
            const clothingText =
              String(actor?.clothing_summary || '').trim() ||
              (wornList.length > 0 ? wornList.join(', ') : '');
            return (
              <div
                key={`${displayName}-${idx}`}
                className="flex flex-wrap items-center gap-1 rounded-lg border border-rose-400/25 bg-black/25 px-2 py-1 text-[10.5px]"
              >
                <span className="font-semibold text-rose-200">{displayName}</span>
                {clothingText && (
                  <span className="text-gray-200">· {clothingText}</span>
                )}
                {actor?.bottom_worn && (
                  <span className="rounded bg-amber-500/20 px-1 py-0.5 text-[9.5px] font-medium text-amber-200 border border-amber-400/30">
                    {t('scene.lower_covered', 'Lower covered')}
                  </span>
                )}
                {actor?.commando && (
                  <span className="rounded bg-pink-500/20 px-1 py-0.5 text-[9.5px] font-medium text-pink-200 border border-pink-400/30">
                    {t('scene.commando_badge', 'No underwear')}
                  </span>
                )}
                {actor?.braless && (
                  <span className="rounded bg-pink-500/20 px-1 py-0.5 text-[9.5px] font-medium text-pink-200 border border-pink-400/30">
                    {t('scene.braless_badge', 'No bra')}
                  </span>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
