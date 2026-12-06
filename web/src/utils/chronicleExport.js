import { formatCleanLocation } from './locationFormat';
import { formatClockTime } from './timeFormat';

const ENGINE_TAG_NAMES = [
  'ITEM_JSON',
  'GEAR_JSON',
  'SPELLBOOK_JSON',
  'STATE_JSON',
  'LOOT_JSON',
  'COMBAT_JSON',
];

const PAIRED_TAG_RE = new RegExp(
  `\\[(${ENGINE_TAG_NAMES.join('|')})(?:\\b|:)[\\s\\S]*?\\[\\/\\1\\]`,
  'gi'
);
const UNCLOSED_PAIRED_JSON_RE = new RegExp(
  `\\[(?:${ENGINE_TAG_NAMES.join('|')})\\]\\s*\\{[\\s\\S]*$`,
  'i'
);
const UNCLOSED_INLINE_JSON_RE = new RegExp(
  `\\[(?:${ENGINE_TAG_NAMES.join('|')}):[\\s\\S]*$`,
  'i'
);
const INLINE_TAG_HEAD_RE = new RegExp(
  `\\[(?:${ENGINE_TAG_NAMES.join('|')})(?::|\\s|\\])`,
  'i'
);

/**
 * Strips inline `[TAG:...]` engine metadata blocks while respecting nested brackets
 * and JSON string literals so trailing narrative prose is preserved intact.
 */
function stripInlineEngineTags(text) {
  let out = '';
  let i = 0;
  const len = text.length;

  while (i < len) {
    const ch = text[i];
    if (ch === '[') {
      const slice = text.slice(i, i + 24);
      if (INLINE_TAG_HEAD_RE.test(slice)) {
        let depth = 0;
        let inString = false;
        let escaped = false;
        let j = i;
        let foundEnd = -1;

        while (j < len) {
          const cur = text[j];
          if (inString) {
            if (escaped) {
              escaped = false;
            } else if (cur === '\\') {
              escaped = true;
            } else if (cur === '"') {
              inString = false;
            }
          } else if (cur === '"') {
            inString = true;
          } else if (cur === '[') {
            depth += 1;
          } else if (cur === ']') {
            depth -= 1;
            if (depth === 0) {
              foundEnd = j;
              break;
            }
          }
          j += 1;
        }

        if (foundEnd !== -1) {
          // Collapse adjacent horizontal spacing around the stripped tag (and before punctuation).
          const hasSpaceBefore = out.length > 0 && /[ \t]$/.test(out);
          const nextChar = foundEnd + 1 < len ? text[foundEnd + 1] : '';
          const hasSpaceAfter = nextChar === ' ' || nextChar === '\t';
          i = foundEnd + 1;
          if (hasSpaceBefore && /^[.,!?;:)]/.test(nextChar)) {
            out = out.replace(/[ \t]+$/, '');
          } else if (hasSpaceAfter) {
            while (i < len && (text[i] === ' ' || text[i] === '\t')) {
              i += 1;
            }
          }
          continue;
        }
      }
    }
    out += ch;
    i += 1;
  }

  return out;
}

/**
 * Sanitize Hikayat prose for clean Markdown export by unwrapping `<ref>` tags,
 * removing internal JSON/engine directives, and converting stray HTML tags.
 *
 * @param {string|null|undefined} rawText
 * @returns {string}
 */
export function sanitizeProseForMarkdown(rawText) {
  if (rawText == null) return '';
  let text = String(rawText).replace(/\r\n?/g, '\n');

  // Unwrap interactive pronoun reference markup while preserving inner prose.
  text = text.replace(/<ref\b[^>]*>([\s\S]*?)<\/ref>/gi, '$1');

  // Strip paired, inline, and truncated/unclosed engine JSON/directive tags.
  text = text.replace(PAIRED_TAG_RE, '');
  text = text.replace(UNCLOSED_PAIRED_JSON_RE, '');
  text = stripInlineEngineTags(text);
  text = text.replace(UNCLOSED_INLINE_JSON_RE, '');

  // Convert line-break tags to newlines and strip any stray HTML tags.
  text = text.replace(/<br\s*\/?>/gi, '\n');
  text = text.replace(/<\/?[a-z][a-z0-9_-]*(?:\s+[^>]*)?>/gi, '');

  // Clean horizontal trailing whitespace & excessive blank lines.
  text = text
    .split('\n')
    .map((line) => line.replace(/[ \t]+$/g, ''))
    .join('\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();

  return text;
}

function resolveTurnCount(session, history) {
  const explicitCount = Number(session?.turn_count);
  if (Number.isFinite(explicitCount) && explicitCount >= 0) {
    return Math.floor(explicitCount);
  }
  return history.filter((entry) => entry && typeof entry === 'object' && entry.type !== 'scene').length;
}

function buildEntrySubline(source, defaultDayLabel = 'Day') {
  if (!source || typeof source !== 'object') return '';
  const parts = [];
  const rawDay = source.current_day ?? source.day;
  if (rawDay != null && Number.isFinite(Number(rawDay)) && Number(rawDay) > 0) {
    parts.push(`${defaultDayLabel} ${Math.floor(Number(rawDay))}`);
  }
  const timeStr =
    source.formatted_time ||
    (source.current_minute != null ? formatClockTime(source.current_minute, '24h') : '') ||
    source.time_of_day ||
    source.time ||
    '';
  if (timeStr) {
    parts.push(String(timeStr).trim());
  }
  const rawLoc = source.current_location || source.location || '';
  if (rawLoc) {
    const cleanLoc =
      formatCleanLocation(rawLoc, { includeZone: true, style: 'badge' }) || String(rawLoc).trim();
    if (cleanLoc) {
      parts.push(cleanLoc);
    }
  }
  return parts.join(' · ');
}

function extractEntryFields(entry) {
  if (typeof entry === 'string') {
    return {
      isString: true,
      sceneTitle: '',
      actionText: '',
      actorName: '',
      outcomeNarrative: sanitizeProseForMarkdown(entry),
      nextNarrative: '',
      subline: '',
    };
  }
  if (!entry || typeof entry !== 'object') {
    return null;
  }

  let outcome = entry.outcome;
  if (typeof outcome === 'string') {
    outcome = { narrative: outcome };
  }
  const outcomeObj = outcome && typeof outcome === 'object' ? outcome : {};
  const sceneTitle = String(entry.scene_title || outcomeObj.scene_title || '').trim();

  if (entry.type === 'scene') {
    const body = sanitizeProseForMarkdown(entry.next_narrative || entry.narrative || '');
    return {
      isString: false,
      isSceneOnly: true,
      sceneTitle,
      actionText: '',
      actorName: '',
      outcomeNarrative: '',
      nextNarrative: body,
      subline: '',
    };
  }

  const rawAction =
    entry.label || entry.summary || entry.custom_action_text || entry.action_text || '';
  const actionText = sanitizeProseForMarkdown(rawAction).replace(/\n+/g, ' ').trim();
  const actorName = sanitizeProseForMarkdown(entry.actor_name || entry.player_name || '').trim();

  const rawOutcomeNar =
    entry.outcome_narrative ||
    outcomeObj.outcome_narrative ||
    (!entry.next_narrative ? outcomeObj.narrative || entry.narrative || '' : '');
  const outcomeNarrative = sanitizeProseForMarkdown(rawOutcomeNar);

  const rawNextNar = entry.next_narrative || outcomeObj.next_narrative || '';
  const nextNarrative = sanitizeProseForMarkdown(rawNextNar);

  return {
    isString: false,
    isSceneOnly: false,
    sceneTitle,
    actionText,
    actorName,
    outcomeNarrative,
    nextNarrative: nextNarrative && nextNarrative !== outcomeNarrative ? nextNarrative : '',
    subline: '',
  };
}

/**
 * Format an adventure session & character into a clean Markdown chronicle document.
 *
 * @param {object|null|undefined} session
 * @param {object} [options]
 * @param {object|null} [options.character]
 * @param {object} [options.labels]
 * @returns {string}
 */
export function formatChronicleMarkdown(session, options = {}) {
  const { character = null, labels = {} } = options || {};
  const lbl = {
    title: labels.title || 'Hikayat Chronicle',
    hero: labels.hero || 'Hero',
    location: labels.location || 'Location',
    dayTime: labels.dayTime || 'Timeline',
    turns: labels.turns || 'Turns',
    exported: labels.exported || 'Exported',
    chapter: labels.chapter || 'Chapter',
    action: labels.action || 'Action',
    day: labels.day || 'Day',
    empty: labels.empty || 'No chronicle entries recorded yet.',
  };

  const title =
    sanitizeProseForMarkdown(
      session?.scenario_display_name || session?.scene_title || session?.scenario || lbl.title
    ) || lbl.title;

  const history = Array.isArray(session?.history) ? session.history : [];
  const lines = [`# ${title}`, ''];

  // Metadata header
  if (character?.name) {
    const levelPart = character.level ? `Lv.${character.level}` : '';
    const classPart = character.char_class ? String(character.char_class).trim() : '';
    const detail = [levelPart, classPart].filter(Boolean).join(' ');
    lines.push(`- **${lbl.hero}:** ${character.name}${detail ? ` (${detail})` : ''}`);
  }

  if (session?.current_location) {
    const cleanLoc =
      formatCleanLocation(session.current_location, { includeZone: true, style: 'badge' }) ||
      String(session.current_location).trim();
    if (cleanLoc) {
      lines.push(`- **${lbl.location}:** ${cleanLoc}`);
    }
  }

  const timelineParts = [];
  if (session?.current_day != null && Number.isFinite(Number(session.current_day))) {
    timelineParts.push(`${lbl.day} ${Math.floor(Number(session.current_day))}`);
  }
  const clockStr =
    session?.formatted_time ||
    (session?.current_minute != null ? formatClockTime(session.current_minute, '24h') : '');
  if (clockStr) {
    timelineParts.push(String(clockStr).trim());
  }
  if (
    session?.time_of_day &&
    !timelineParts.some((p) => p.toLowerCase().includes(String(session.time_of_day).toLowerCase()))
  ) {
    timelineParts.push(String(session.time_of_day).trim());
  }
  if (timelineParts.length > 0) {
    lines.push(`- **${lbl.dayTime}:** ${timelineParts.join(' · ')}`);
  }

  lines.push(`- **${lbl.turns}:** ${resolveTurnCount(session, history)}`);
  lines.push(`- **${lbl.exported}:** ${new Date().toISOString().slice(0, 10)}`);

  const bodyBlocks = [];
  let lastSceneTitle = '';
  let chapterNum = 0;

  for (const entry of history) {
    const parsed = extractEntryFields(entry);
    if (!parsed) continue;

    if (parsed.sceneTitle && parsed.sceneTitle !== lastSceneTitle) {
      if (chapterNum > 0) {
        bodyBlocks.push('---');
      }
      chapterNum += 1;
      lastSceneTitle = parsed.sceneTitle;
      bodyBlocks.push(`## ${lbl.chapter} ${chapterNum}: ${sanitizeProseForMarkdown(parsed.sceneTitle)}`);
      const subline = buildEntrySubline(typeof entry === 'object' ? entry : null, lbl.day);
      if (subline) {
        bodyBlocks.push(`*${subline}*`);
      }
    }

    if (parsed.actionText) {
      const prefix = parsed.actorName ? `${parsed.actorName} — ` : '';
      bodyBlocks.push(`> **${lbl.action}:** ${prefix}${parsed.actionText}`);
    }

    if (parsed.outcomeNarrative) {
      bodyBlocks.push(parsed.outcomeNarrative);
    }

    if (parsed.nextNarrative) {
      bodyBlocks.push(parsed.nextNarrative);
    }
  }

  // Deduplicate active session.narrative against last history entry (mirrors StoryFeed.jsx)
  const rawCurrentNar = String(session?.narrative || '').trim();
  const cleanCurrentNar = sanitizeProseForMarkdown(rawCurrentNar);
  if (cleanCurrentNar) {
    const lastHist = history.length > 0 ? history[history.length - 1] : null;
    const lastHistNextRaw =
      typeof lastHist === 'string'
        ? lastHist
        : String(
            lastHist?.next_narrative ||
              lastHist?.outcome_narrative ||
              (lastHist?.type === 'scene' ? lastHist?.narrative : '') ||
              ''
          ).trim();
    const lastHistOutcomeRaw =
      typeof lastHist === 'object' && lastHist ? String(lastHist.outcome_narrative || '').trim() : '';
    const lastHistNextClean = sanitizeProseForMarkdown(lastHistNextRaw);
    const lastHistOutcomeClean = sanitizeProseForMarkdown(lastHistOutcomeRaw);

    const isAlreadyInHistory =
      (lastHistNextRaw && lastHistNextRaw === rawCurrentNar) ||
      (lastHistOutcomeRaw && lastHistOutcomeRaw === rawCurrentNar) ||
      (lastHistNextClean && lastHistNextClean === cleanCurrentNar) ||
      (lastHistOutcomeClean && lastHistOutcomeClean === cleanCurrentNar);

    if (!isAlreadyInHistory) {
      const activeTitle = String(session?.scene_title || '').trim();
      if (activeTitle && activeTitle !== lastSceneTitle) {
        if (chapterNum > 0) {
          bodyBlocks.push('---');
        }
        chapterNum += 1;
        lastSceneTitle = activeTitle;
        bodyBlocks.push(`## ${lbl.chapter} ${chapterNum}: ${sanitizeProseForMarkdown(activeTitle)}`);
        const activeSubline = buildEntrySubline(session, lbl.day);
        if (activeSubline) {
          bodyBlocks.push(`*${activeSubline}*`);
        }
      }
      bodyBlocks.push(cleanCurrentNar);
    }
  }

  if (bodyBlocks.length === 0) {
    lines.push('', `*${lbl.empty}*`);
  } else {
    lines.push('', '---', '', ...bodyBlocks.join('\n\n').split('\n'));
  }

  return `${lines.join('\n').trim()}\n`;
}

/**
 * Generate a safe filesystem slug filename ending in `.md`.
 * @param {object|null|undefined} session
 * @returns {string}
 */
export function buildChronicleFilename(session) {
  const rawBase =
    session?.scene_title ||
    session?.scenario_display_name ||
    session?.scenario ||
    'hikayat-chronicle';
  const slug = String(rawBase)
    .toLowerCase()
    .replace(/[\\/:*?"<>|]+/g, ' ')
    .replace(/[^a-z0-9\u00c0-\u024f\u4e00-\u9fff]+/gi, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 64) || 'hikayat-chronicle';
  const dayNum = Number(session?.current_day);
  const daySuffix = Number.isFinite(dayNum) && dayNum > 0 ? `-day-${Math.floor(dayNum)}` : '';
  return `${slug}${daySuffix}.md`;
}

/**
 * Format and trigger a browser download of the current chronicle as a Markdown file.
 *
 * @param {object|null|undefined} session
 * @param {object} [options]
 * @returns {{ filename: string, markdown: string }}
 */
export function downloadChronicleMarkdown(session, options = {}) {
  const markdown = formatChronicleMarkdown(session, options);
  const filename = buildChronicleFilename(session);

  if (typeof document !== 'undefined' && typeof URL !== 'undefined' && URL.createObjectURL) {
    const blob = new Blob([markdown], { type: 'text/markdown;charset=utf-8' });
    const objectUrl = URL.createObjectURL(blob);
    try {
      const anchor = document.createElement('a');
      anchor.href = objectUrl;
      anchor.download = filename;
      anchor.style.display = 'none';
      document.body.appendChild(anchor);
      anchor.click();
      document.body.removeChild(anchor);
    } finally {
      setTimeout(() => {
        try {
          URL.revokeObjectURL(objectUrl);
        } catch {
          // Ignore revoke issues
        }
      }, 1000);
    }
  }

  return { filename, markdown };
}
