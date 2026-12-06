export const normalizeSearchText = (value) =>
  String(value || '')
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();

export const fuzzyScore = (rawQuery, rawText) => {
  const query = normalizeSearchText(rawQuery);
  if (!query) return 1;
  const text = normalizeSearchText(rawText);
  if (!text) return null;

  if (text === query) return 200;
  if (text.startsWith(query)) return 160 - Math.min(40, text.length - query.length);

  const subIdx = text.indexOf(query);
  if (subIdx !== -1) {
    const prevChar = subIdx > 0 ? text[subIdx - 1] : ' ';
    const atWordBoundary = /[\s\-_/:.[(]/.test(prevChar);
    return (atWordBoundary ? 135 : 110) - Math.min(35, subIdx);
  }

  let qi = 0;
  let score = 0;
  let consecutive = 0;
  let lastMatchIdx = -2;

  for (let ti = 0; ti < text.length && qi < query.length; ti += 1) {
    if (text[ti] === query[qi]) {
      const prevChar = ti > 0 ? text[ti - 1] : ' ';
      const atBoundary = ti === 0 || /[\s\-_/:.[(]/.test(prevChar);
      if (ti === lastMatchIdx + 1) {
        consecutive += 1;
        score += 12 + Math.min(18, consecutive * 3);
      } else {
        consecutive = 0;
        score += atBoundary ? 16 : 6;
      }
      if (ti < 12) score += 2;
      lastMatchIdx = ti;
      qi += 1;
    }
  }

  if (qi < query.length) return null;
  return Math.max(1, score - Math.min(25, Math.floor((text.length - query.length) * 0.25)));
};

export const fuzzyMatchItem = (rawQuery, item) => {
  const query = normalizeSearchText(rawQuery);
  if (!query) return 1;

  const title = typeof item === 'string' ? item : item?.title || item?.label || '';
  const subtitle = typeof item === 'object' && item ? item.subtitle || '' : '';
  const keywordList =
    typeof item === 'object' && item && item.keywords != null
      ? Array.isArray(item.keywords)
        ? item.keywords.map((kw) => String(kw || '').trim()).filter(Boolean)
        : String(item.keywords)
            .split(/\s+/)
            .map((kw) => kw.trim())
            .filter(Boolean)
      : [];

  const scoreSingleQuery = (q) => {
    const titleScore = fuzzyScore(q, title);
    const subScore = fuzzyScore(q, subtitle);
    let bestKw = null;
    for (let i = 0; i < keywordList.length; i += 1) {
      const kwScore = fuzzyScore(q, keywordList[i]);
      if (kwScore !== null) {
        bestKw = bestKw === null ? kwScore : Math.max(bestKw, kwScore);
      }
    }

    let best = null;
    if (titleScore !== null) best = titleScore + 30;
    if (subScore !== null) best = best === null ? subScore : Math.max(best, subScore);
    if (bestKw !== null) {
      const adjustedKw = Math.max(1, bestKw - 10);
      best = best === null ? adjustedKw : Math.max(best, adjustedKw);
    }
    return best;
  };

  const direct = scoreSingleQuery(query);
  if (direct !== null) return direct;

  if (query.includes(' ')) {
    const tokens = query.split(/\s+/).filter(Boolean);
    if (tokens.length > 1) {
      let total = 0;
      for (let i = 0; i < tokens.length; i += 1) {
        const tokenScore = scoreSingleQuery(tokens[i]);
        if (tokenScore === null) return null;
        total += tokenScore;
      }
      return Math.round(total / tokens.length);
    }
  }

  return null;
};
