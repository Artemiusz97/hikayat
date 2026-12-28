import { getAuthHeaders } from '../api/client';
import { formatCleanLocation } from './locationFormat';
import { formatClockTime } from './timeFormat';

const SAFE_LOCAL_IMAGE_RE = /^\/images\/([A-Za-z0-9._-]+)$/;

const ENGINE_TAG_NAMES = [
  'ITEM_JSON',
  'GEAR_JSON',
  'SPELLBOOK_JSON',
  'CONSUMABLE_JSON',
  'STATE_JSON',
  'LOOT_JSON',
  'COMBAT_JSON',
  'DIGITAL_JSON',
  'QUEST_JSON',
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
  // eslint-disable-next-line no-control-regex
  let text = String(rawText).replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g, '').replace(/\r\n?/g, '\n');

  // Unwrap interactive pronoun reference markup while preserving inner prose.
  text = text.replace(/<ref\b[^>]*>([\s\S]*?)<\/ref>/gi, '$1');

  // Strip paired, inline, and truncated/unclosed engine JSON/directive tags.
  text = text.replace(PAIRED_TAG_RE, '');
  text = text.replace(UNCLOSED_PAIRED_JSON_RE, '');
  text = stripInlineEngineTags(text);
  text = text.replace(UNCLOSED_INLINE_JSON_RE, '');

  // Convert line-break tags to newlines and strip any stray HTML tags.
  text = text.replace(/<br\s*\/?>/gi, '\n');
  text = text.replace(/<\/?[a-z][a-z0-9_-]*(?:[\s/][^>]*)?>/gi, '');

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
 * @param {Record<string, any>} [options.labels]
 * @param {{ slides?: Array<Record<string, any>>, ending_title?: string, earned_title?: string } | null} [options.tapestry]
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

  const tapSlides = Array.isArray(options?.tapestry?.slides) ? options.tapestry.slides : [];
  if (tapSlides.length > 0) {
    const tapHeading =
      sanitizeProseForMarkdown(options.tapestry.ending_title || '') ||
      labels.tapestry ||
      'Chronicle Tapestry';
    lines.push('', '---', '', `## ${tapHeading}`);
    if (options.tapestry.earned_title) {
      lines.push(
        `*${labels.epithet || 'Earned Epithet'}: ${sanitizeProseForMarkdown(options.tapestry.earned_title)}*`
      );
    }
    for (const sl of tapSlides) {
      if (!sl || typeof sl !== 'object') continue;
      const sh = sanitizeProseForMarkdown(sl.heading || sl.title || '');
      const sb = sanitizeProseForMarkdown(sl.text || sl.body || '');
      if (sh) lines.push('', `### ${sh}`);
      if (sb) lines.push('', sb);
    }
  }

  return `${lines.join('\n').trim()}\n`;
}

function buildBaseChronicleSlug(session) {
  const rawBase =
    session?.scene_title ||
    session?.scenario_display_name ||
    session?.scenario ||
    session?.slot_name ||
    'hikayat-chronicle';
  const slug =
    String(rawBase)
      .toLowerCase()
      .replace(/[\\/:*?"<>|]+/g, ' ')
      .replace(/[^a-z0-9\u00c0-\u024f\u4e00-\u9fff]+/gi, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 64) || 'hikayat-chronicle';
  const dayNum = Number(session?.current_day);
  const daySuffix = Number.isFinite(dayNum) && dayNum > 0 ? `-day-${Math.floor(dayNum)}` : '';
  return `${slug}${daySuffix}`;
}

/**
 * Generate a safe filesystem slug filename ending in `.md`.
 * @param {object|null|undefined} session
 * @returns {string}
 */
export function buildChronicleFilename(session) {
  return `${buildBaseChronicleSlug(session)}.md`;
}

export function buildChronicleHtmlFilename(session) {
  return `${buildBaseChronicleSlug(session)}.html`;
}

export function buildChronicleEpubFilename(session) {
  return `${buildBaseChronicleSlug(session)}.epub`;
}

export function buildPortableSaveFilename(sessionOrSlot) {
  return `${buildBaseChronicleSlug(sessionOrSlot)}.hikayat.json`;
}

function triggerBlobDownload(blob, filename) {
  if (typeof document === 'undefined' || typeof URL === 'undefined' || !URL.createObjectURL) {
    return;
  }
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
  const blob = new Blob([markdown], { type: 'text/markdown;charset=utf-8' });
  triggerBlobDownload(blob, filename);
  return { filename, markdown };
}

export function isSafeLocalImageUrl(url) {
  if (typeof url !== 'string') return false;
  const trimmed = url.trim();
  if (!trimmed || trimmed.includes('..') || trimmed.includes('\\')) return false;
  return SAFE_LOCAL_IMAGE_RE.test(trimmed);
}

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function collectChronicleChapters(session, lbl) {
  const history = Array.isArray(session?.history) ? session.history : [];
  const chapters = [];
  let lastSceneTitle = '';

  const ensureChapter = (rawTitle, subline, rawImgUrl) => {
    const cleanTitle = sanitizeProseForMarkdown(rawTitle || '');
    const cleanImg = isSafeLocalImageUrl(rawImgUrl) ? String(rawImgUrl).trim() : '';
    if (chapters.length === 0 || (cleanTitle && cleanTitle !== lastSceneTitle)) {
      if (cleanTitle) {
        lastSceneTitle = cleanTitle;
      }
      const ch = {
        number: chapters.length + 1,
        title: cleanTitle,
        subline: subline || '',
        imageUrls: cleanImg ? [cleanImg] : [],
        blocks: [],
      };
      chapters.push(ch);
      return ch;
    }
    const current = chapters[chapters.length - 1];
    if (cleanImg && !current.imageUrls.includes(cleanImg)) {
      current.imageUrls.push(cleanImg);
    }
    return current;
  };

  for (const entry of history) {
    const parsed = extractEntryFields(entry);
    if (!parsed) continue;
    const entryObj = entry && typeof entry === 'object' ? entry : null;
    const subline = buildEntrySubline(entryObj, lbl.day);
    const chap = ensureChapter(parsed.sceneTitle, subline, entryObj?.scene_image_url);

    if (parsed.actionText) {
      const prefix = parsed.actorName ? `${parsed.actorName} — ` : '';
      chap.blocks.push({ kind: 'action', text: `${prefix}${parsed.actionText}` });
    }
    if (parsed.outcomeNarrative) {
      for (const para of parsed.outcomeNarrative.split(/\n{2,}/)) {
        const cleanPara = para.trim();
        if (cleanPara) chap.blocks.push({ kind: 'prose', text: cleanPara });
      }
    }
    if (parsed.nextNarrative) {
      for (const para of parsed.nextNarrative.split(/\n{2,}/)) {
        const cleanPara = para.trim();
        if (cleanPara) chap.blocks.push({ kind: 'prose', text: cleanPara });
      }
    }
  }

  const rawCurrentNar = String(session?.narrative || '').trim();
  const cleanCurrentNar = sanitizeProseForMarkdown(rawCurrentNar);
  const activeImgUrl = isSafeLocalImageUrl(session?.scene_image_url)
    ? String(session.scene_image_url).trim()
    : '';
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
      const chap = ensureChapter(session?.scene_title, buildEntrySubline(session, lbl.day), activeImgUrl);
      for (const para of cleanCurrentNar.split(/\n{2,}/)) {
        const cleanPara = para.trim();
        if (cleanPara) chap.blocks.push({ kind: 'prose', text: cleanPara });
      }
    } else if (activeImgUrl && chapters.length > 0 && !chapters[chapters.length - 1].imageUrls.includes(activeImgUrl)) {
      chapters[chapters.length - 1].imageUrls.push(activeImgUrl);
    }
  } else if (activeImgUrl && chapters.length > 0 && !chapters[chapters.length - 1].imageUrls.includes(activeImgUrl)) {
    chapters[chapters.length - 1].imageUrls.push(activeImgUrl);
  }

  return chapters;
}

/**
 * Downscale a local `/images/...` asset on an offscreen `<canvas>` to keep illustrated HTML compact.
 * Returns `null` gracefully if image loading or canvas encoding is unavailable.
 */
export async function downscaleImageToDataUrl(url, { maxWidth = 1024, quality = 0.82 } = {}) {
  if (!isSafeLocalImageUrl(url) || typeof fetch !== 'function' || typeof document === 'undefined') {
    return null;
  }
  let objectUrl = null;
  try {
    const res = await fetch(url, { headers: getAuthHeaders() });
    if (!res.ok) return null;
    const blob = await res.blob();
    if (!blob || blob.size === 0) return null;

    if (typeof Image === 'undefined' || !URL?.createObjectURL) {
      return null;
    }
    objectUrl = URL.createObjectURL(blob);
    const img = await new Promise((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error('Image load error'));
      el.src = objectUrl;
    });
    const srcW = Number(img.naturalWidth || img.width || 0);
    const srcH = Number(img.naturalHeight || img.height || 0);
    if (srcW <= 0 || srcH <= 0) return null;

    const scale = srcW > maxWidth ? maxWidth / srcW : 1;
    const targetW = Math.max(1, Math.round(srcW * scale));
    const targetH = Math.max(1, Math.round(srcH * scale));
    const canvas = document.createElement('canvas');
    canvas.width = targetW;
    canvas.height = targetH;
    const ctx = canvas.getContext?.('2d');
    if (!ctx) return null;
    ctx.drawImage(img, 0, 0, targetW, targetH);
    const dataUrl = canvas.toDataURL('image/jpeg', quality);
    return typeof dataUrl === 'string' && dataUrl.startsWith('data:image/') ? dataUrl : null;
  } catch {
    return null;
  } finally {
    if (objectUrl && URL?.revokeObjectURL) {
      try {
        URL.revokeObjectURL(objectUrl);
      } catch {
        // Ignore cleanup errors
      }
    }
  }
}

/**
 * Format an adventure session, character, and optional Chronicle Tapestry into a self-contained
 * illustrated HTML storybook with clean `@media print` book pagination ready for Print -> PDF.
 */
export function formatChronicleHtml(session, options = {}) {
  const {
    character = null,
    tapestry = null,
    embedImages = true,
    embeddedImages = {},
    labels = {},
  } = options || {};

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
    printPdf: labels.printPdf || 'Print / Save as PDF',
    tapestry: labels.tapestry || 'Chronicle Tapestry',
    epithet: labels.epithet || 'Earned Epithet',
  };

  const title =
    sanitizeProseForMarkdown(
      session?.scenario_display_name || session?.scene_title || session?.scenario || lbl.title
    ) || lbl.title;
  const history = Array.isArray(session?.history) ? session.history : [];
  const chapters = collectChronicleChapters(session, lbl);

  const metaPills = [];
  if (character?.name) {
    const levelPart = character.level ? `Lv.${character.level}` : '';
    const classPart = character.char_class ? String(character.char_class).trim() : '';
    const detail = [levelPart, classPart].filter(Boolean).join(' ');
    metaPills.push(
      `<li><span>${escapeHtml(lbl.hero)}</span><strong>${escapeHtml(
        `${character.name}${detail ? ` (${detail})` : ''}`
      )}</strong></li>`
    );
  }
  if (session?.current_location) {
    const cleanLoc =
      formatCleanLocation(session.current_location, { includeZone: true, style: 'badge' }) ||
      String(session.current_location).trim();
    if (cleanLoc) {
      metaPills.push(`<li><span>${escapeHtml(lbl.location)}</span><strong>${escapeHtml(cleanLoc)}</strong></li>`);
    }
  }
  const timelineParts = [];
  if (session?.current_day != null && Number.isFinite(Number(session.current_day))) {
    timelineParts.push(`${lbl.day} ${Math.floor(Number(session.current_day))}`);
  }
  const clockStr =
    session?.formatted_time ||
    (session?.current_minute != null ? formatClockTime(session.current_minute, '24h') : '');
  if (clockStr) timelineParts.push(String(clockStr).trim());
  if (timelineParts.length > 0) {
    metaPills.push(
      `<li><span>${escapeHtml(lbl.dayTime)}</span><strong>${escapeHtml(timelineParts.join(' · '))}</strong></li>`
    );
  }
  metaPills.push(
    `<li><span>${escapeHtml(lbl.turns)}</span><strong>${escapeHtml(resolveTurnCount(session, history))}</strong></li>`
  );
  metaPills.push(
    `<li><span>${escapeHtml(lbl.exported)}</span><strong>${escapeHtml(new Date().toISOString().slice(0, 10))}</strong></li>`
  );

  const chapterHtml =
    chapters.length === 0
      ? `<section class="chapter empty"><p class="empty-note">${escapeHtml(lbl.empty)}</p></section>`
      : chapters
          .map((chap) => {
            const heading = chap.title
              ? `${lbl.chapter} ${chap.number}: ${chap.title}`
              : `${lbl.chapter} ${chap.number}`;
            const figHtml =
              embedImages !== false
                ? (chap.imageUrls || [])
                    .map((url) => embeddedImages?.[url])
                    .filter((uri) => typeof uri === 'string' && uri.startsWith('data:image/'))
                    .map(
                      (safeDataUri) =>
                        `<figure class="scene-art"><img src="${escapeHtml(safeDataUri)}" alt="${escapeHtml(
                          heading
                        )}" /></figure>`
                    )
                    .join('\n  ')
                : '';
            const blocksHtml = chap.blocks
              .map((blk) =>
                blk.kind === 'action'
                  ? `<blockquote class="action-callout"><strong>${escapeHtml(
                      lbl.action
                    )}:</strong> ${escapeHtml(blk.text)}</blockquote>`
                  : `<p class="narrative">${escapeHtml(blk.text)}</p>`
              )
              .join('\n');
            return `<section class="chapter">
  <h2>${escapeHtml(heading)}</h2>
  ${chap.subline ? `<p class="chapter-sub">${escapeHtml(chap.subline)}</p>` : ''}
  ${figHtml}
  ${blocksHtml}
</section>`;
          })
          .join('\n');

  const tapSlides = Array.isArray(tapestry?.slides) ? tapestry.slides : [];
  const tapestryHtml =
    tapSlides.length > 0
      ? `<section class="chapter epilogue">
  <h2>${escapeHtml(sanitizeProseForMarkdown(tapestry.ending_title || '') || lbl.tapestry)}</h2>
  ${
    tapestry.earned_title
      ? `<p class="chapter-sub">${escapeHtml(lbl.epithet)}: <strong>${escapeHtml(
          sanitizeProseForMarkdown(tapestry.earned_title)
        )}</strong></p>`
      : ''
  }
  <div class="tapestry-grid">
    ${tapSlides
      .map((sl) => {
        const sh = sanitizeProseForMarkdown(sl?.heading || sl?.title || '');
        const sb = sanitizeProseForMarkdown(sl?.text || sl?.body || '');
        return `<article class="tapestry-card">${
          sh ? `<h3>${escapeHtml(sh)}</h3>` : ''
        }<p class="narrative">${escapeHtml(sb)}</p></article>`;
      })
      .join('\n')}
  </div>
</section>`
      : '';

  return `<!DOCTYPE html>
<html lang="${escapeHtml(String(session?.narration_language || session?.language || 'en').slice(0, 2) || 'en')}">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>${escapeHtml(title)}</title>
  <style>
    :root {
      --bg: #0f1016;
      --surface: #171822;
      --border: rgba(201, 162, 94, 0.28);
      --ink: #ece6da;
      --muted: #a69d8e;
      --accent: #d4aa63;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 2rem 1.25rem 4rem;
      background: radial-gradient(circle at top, #1d1a28 0%, var(--bg) 60%);
      color: var(--ink);
      font-family: Georgia, "Times New Roman", serif;
      line-height: 1.72;
    }
    main.storybook {
      max-width: 780px;
      margin: 0 auto;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 2.25rem 2.5rem;
      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45);
    }
    .toolbar {
      display: flex;
      justify-content: flex-end;
      margin-bottom: 1rem;
    }
    .print-btn {
      background: rgba(201, 162, 94, 0.16);
      color: var(--accent);
      border: 1px solid rgba(201, 162, 94, 0.45);
      border-radius: 8px;
      padding: 0.45rem 0.9rem;
      font: 600 0.8rem/1 system-ui, sans-serif;
      cursor: pointer;
    }
    header.cover {
      border-bottom: 1px solid var(--border);
      padding-bottom: 1.5rem;
      margin-bottom: 2rem;
    }
    header.cover h1 {
      margin: 0 0 0.75rem;
      color: var(--accent);
      font-size: 2rem;
      line-height: 1.2;
    }
    ul.meta-grid {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 0.65rem 1.2rem;
      font-family: system-ui, -apple-system, sans-serif;
      font-size: 0.85rem;
    }
    ul.meta-grid li span {
      display: block;
      color: var(--muted);
      font-size: 0.72rem;
      text-transform: uppercase;
      letter-spacing: 0.06em;
    }
    .chapter + .chapter {
      margin-top: 2.25rem;
      padding-top: 1.75rem;
      border-top: 1px solid rgba(255, 255, 255, 0.08);
    }
    .chapter h2 {
      margin: 0 0 0.35rem;
      color: var(--accent);
      font-size: 1.35rem;
    }
    .chapter-sub {
      margin: 0 0 1rem;
      font-style: italic;
      color: var(--muted);
      font-size: 0.9rem;
    }
    figure.scene-art {
      margin: 1.15rem 0;
      text-align: center;
      break-inside: avoid;
      page-break-inside: avoid;
    }
    figure.scene-art img {
      max-width: 100%;
      max-height: 460px;
      border-radius: 10px;
      border: 1px solid var(--border);
    }
    blockquote.action-callout {
      margin: 1rem 0;
      padding: 0.55rem 0.95rem;
      border-left: 3px solid var(--accent);
      background: rgba(201, 162, 94, 0.09);
      color: #f4e6cc;
      font-style: italic;
      border-radius: 0 8px 8px 0;
    }
    p.narrative {
      margin: 0.85rem 0;
      text-align: justify;
      white-space: pre-line;
    }
    .tapestry-grid {
      display: grid;
      gap: 0.95rem;
      margin-top: 1rem;
    }
    .tapestry-card {
      padding: 0.9rem 1.05rem;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: rgba(0, 0, 0, 0.22);
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .tapestry-card h3 {
      margin: 0 0 0.4rem;
      color: var(--accent);
      font-size: 1rem;
    }
    .empty-note {
      color: var(--muted);
      font-style: italic;
    }
    @media print {
      @page {
        margin: 18mm 16mm;
        size: auto;
      }
      body {
        background: #fdfaf2 !important;
        color: #1f1912 !important;
        padding: 0 !important;
      }
      main.storybook {
        max-width: 100%;
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
        padding: 0 !important;
      }
      .no-print {
        display: none !important;
      }
      header.cover h1,
      .chapter h2,
      .tapestry-card h3 {
        color: #4a2f0e !important;
      }
      .chapter-sub,
      ul.meta-grid li span {
        color: #5c5042 !important;
      }
      .chapter + .chapter {
        border-top: none;
        break-before: page;
        page-break-before: always;
        padding-top: 0;
        margin-top: 0;
      }
      blockquote.action-callout {
        background: #f5efe2 !important;
        color: #2f2213 !important;
        border-left-color: #8c6229 !important;
      }
      .tapestry-card {
        background: #f9f4ea !important;
        border-color: #d6c6a8 !important;
      }
    }
  </style>
</head>
<body>
  <main class="storybook">
    <div class="toolbar no-print">
      <button type="button" class="print-btn" onclick="window.print()">${escapeHtml(lbl.printPdf)}</button>
    </div>
    <header class="cover">
      <h1>${escapeHtml(title)}</h1>
      <ul class="meta-grid">${metaPills.join('')}</ul>
    </header>
    ${chapterHtml}
    ${tapestryHtml}
  </main>
</body>
</html>`;
}

/**
 * Format and download a self-contained Illustrated HTML Storybook, optionally downscaling local
 * `/images/...` illustrations onto a `<canvas>` so exported files stay lightweight and portable.
 */
export async function downloadChronicleHtml(session, options = {}) {
  const embedImages = options?.embedImages !== false;
  const embeddedImages = {};
  if (embedImages && session) {
    const loader = options?.imageLoader || downscaleImageToDataUrl;
    const urls = new Set();
    if (Array.isArray(session.history)) {
      for (const h of session.history) {
        if (h && typeof h === 'object' && isSafeLocalImageUrl(h.scene_image_url)) {
          urls.add(String(h.scene_image_url).trim());
        }
      }
    }
    if (isSafeLocalImageUrl(session.scene_image_url)) {
      urls.add(String(session.scene_image_url).trim());
    }
    for (const url of urls) {
      const dataUrl = await loader(url);
      if (dataUrl) {
        embeddedImages[url] = dataUrl;
      }
    }
  }

  const html = formatChronicleHtml(session, {
    ...options,
    embedImages,
    embeddedImages,
  });
  const filename = buildChronicleHtmlFilename(session);
  const blob = new Blob([html], { type: 'text/html;charset=utf-8' });
  triggerBlobDownload(blob, filename);
  return { filename, html, embeddedImageCount: Object.keys(embeddedImages).length };
}

function parseFilenameFromContentDisposition(headerVal, fallbackFilename) {
  if (!headerVal) return fallbackFilename;
  const m = /filename\*?=(?:UTF-8''|"?)([^";\n]+)"?/i.exec(headerVal);
  if (m && m[1]) {
    try {
      return decodeURIComponent(m[1].trim());
    } catch {
      return m[1].trim();
    }
  }
  return fallbackFilename;
}

export async function downloadAuthenticatedFile(endpoint, fallbackFilename) {
  const res = await fetch(endpoint, { headers: getAuthHeaders() });
  if (!res.ok) {
    if (res.status === 401 && typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent('hikayat:auth-expired'));
    }
    let detail = res.statusText || `HTTP ${res.status}`;
    try {
      const errJson = await res.json();
      if (errJson?.detail) detail = errJson.detail;
    } catch {
      // Ignore non-JSON error body
    }
    const err = /** @type {import('../api/types').ApiError} */ (new Error(detail));
    err.status = res.status;
    throw err;
  }
  const blob = await res.blob();
  const filename = parseFilenameFromContentDisposition(
    res.headers?.get?.('content-disposition'),
    fallbackFilename
  );
  triggerBlobDownload(blob, filename);
  return { filename, size: blob.size };
}

export function downloadChronicleEpub(endpoint, fallbackFilename = 'hikayat-chronicle.epub') {
  return downloadAuthenticatedFile(endpoint, fallbackFilename);
}

export function downloadPortableSaveBundle(endpoint, fallbackFilename = 'hikayat-save.hikayat.json') {
  return downloadAuthenticatedFile(endpoint, fallbackFilename);
}
