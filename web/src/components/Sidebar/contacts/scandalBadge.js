export function getScandalPillMeta(scandalStatus, t) {
  if (!scandalStatus || typeof scandalStatus !== 'object') return null;
  const state = String(scandalStatus.state || '').trim().toLowerCase();
  if (!state) return null;
  if (state === 'secret') {
    return {
      key: 'secret',
      label: t('contacts.scandal_secret', 'Secret'),
      tooltip: t('contacts.scandal_tooltip_secret', 'This sensitive relationship is kept hidden from public view.'),
      className: 'bg-violet-950/70 text-violet-200 border border-violet-700/50',
    };
  }
  if (state === 'witnessed') {
    return {
      key: 'witnessed',
      label: t('contacts.scandal_witnessed', 'Witnessed'),
      tooltip: t('contacts.scandal_tooltip_witnessed', 'Someone witnessed this secret — hush them before word spreads.'),
      className: 'bg-amber-950/75 text-amber-200 border border-amber-700/60',
    };
  }
  if (state === 'exposed') {
    if (scandalStatus.is_hot) {
      return {
        key: 'exposed',
        label: t('contacts.scandal_exposed', 'Scandal'),
        tooltip: t('contacts.scandal_tooltip_exposed', 'This relationship is an active public scandal drawing harsh criticism.'),
        className: 'bg-rose-950/80 text-rose-200 border border-rose-700/60',
      };
    }
    return {
      key: 'lingering',
      label: t('contacts.scandal_lingering', 'Whispers'),
      tooltip: t('contacts.scandal_tooltip_lingering', 'The public uproar has cooled, though hushed whispers still linger.'),
      className: 'bg-rose-950/45 text-rose-300/90 border border-rose-800/40',
    };
  }
  return null;
}
