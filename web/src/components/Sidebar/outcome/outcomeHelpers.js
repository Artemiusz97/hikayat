import { extractTurnOutcomes } from '../../../utils/turnOutcomes';

export const formatSocialFeedbackPill = (pill, t) => {
  if (!pill) return '';
  if (typeof pill === 'string') return pill;
  const key = pill.key || '';
  const detail = pill.detail ? String(pill.detail).trim() : '';
  if (key && typeof t === 'function') {
    const base = t(`social.pills.${key}`, pill.label || key);
    if (detail && !String(base).includes(detail)) {
      return `${base}: ${detail}`;
    }
    return String(base);
  }
  return String(pill.label || detail || key || '');
};

export const computeTurnOutcomesList = (session) => {
  const rawHistory = Array.isArray(session?.history) ? session.history : [];
  let actionCount = 0;
  const turnOutcomes = [];
  const seenClues = new Set();
  const seenCompletedSubs = new Set();

  rawHistory.forEach((entry) => {
    if (entry && typeof entry === 'object' && entry.type !== 'scene') {
      actionCount += 1;
      const parsed = extractTurnOutcomes(
        entry,
        actionCount,
        seenClues,
        seenCompletedSubs
      );
      if (parsed) {
        turnOutcomes.push(parsed);
      }
    }
  });
  turnOutcomes.reverse();
  return turnOutcomes;
};
