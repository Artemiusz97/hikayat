import { useEffect, useRef, useState } from 'react';
import { apiCall } from '../api/client';
import { copyToClipboard } from '../utils/clipboard';
import { buildInviteLink } from '../utils/pendingJoin';
import {
  buildChronicleEpubFilename,
  buildPortableSaveFilename,
  downloadChronicleEpub,
  downloadChronicleHtml,
  downloadChronicleMarkdown,
  downloadPortableSaveBundle,
} from '../utils/chronicleExport';

export function useGameExports({
  session,
  character,
  chronicleTapestry,
  user,
  exportIncludeArt,
  setSavesModalOpen,
}) {
  const [headerCopied, setHeaderCopied] = useState(false);
  const headerCopyTimerRef = useRef(null);

  useEffect(() => () => {
    if (headerCopyTimerRef.current) clearTimeout(headerCopyTimerRef.current);
  }, []);

  const handleShareAdventure = async () => {
    try {
      let shareUrl = window.location.origin;
      try {
        const res = await apiCall('/api/server/public-url');
        if (res?.public_url) {
          shareUrl = res.public_url;
        }
      } catch {
        // fallback
      }
      const inviteLink = buildInviteLink(session?.invite_code || session?.id, shareUrl);
      if (await copyToClipboard(inviteLink)) {
        setHeaderCopied(true);
        if (headerCopyTimerRef.current) clearTimeout(headerCopyTimerRef.current);
        headerCopyTimerRef.current = setTimeout(() => setHeaderCopied(false), 2500);
      }
    } catch (e) {
      console.error('Failed to copy adventure link:', e);
    }
  };

  const hasExportableProse = Boolean(
    session &&
      ((Array.isArray(session.history) && session.history.length > 0) ||
        String(session.narrative || '').trim())
  );

  const handleExportMarkdown = () => {
    if (!hasExportableProse) {
      setSavesModalOpen(true);
      return;
    }
    downloadChronicleMarkdown(session, { character, tapestry: chronicleTapestry });
  };

  const handleExportHtml = () => {
    if (!hasExportableProse) {
      setSavesModalOpen(true);
      return;
    }
    downloadChronicleHtml(session, {
      character,
      tapestry: chronicleTapestry,
      embedImages: Boolean(exportIncludeArt),
    }).catch(() => {});
  };

  const handleExportEpub = () => {
    if (!session?.id) {
      setSavesModalOpen(true);
      return;
    }
    const incFlag = exportIncludeArt ? 1 : 0;
    downloadChronicleEpub(
      `/api/adventure/${session.id}/export/epub?include_images=${incFlag}`,
      buildChronicleEpubFilename(session)
    ).catch(() => {});
  };

  const handleExportSaveBundle = () => {
    if (!user?.user_id || !session?.id) {
      setSavesModalOpen(true);
      return;
    }
    downloadPortableSaveBundle(
      `/api/saves/export/${user.user_id}`,
      buildPortableSaveFilename(session)
    ).catch(() => {});
  };

  return {
    headerCopied,
    handleShareAdventure,
    handleExportMarkdown,
    handleExportHtml,
    handleExportEpub,
    handleExportSaveBundle,
  };
}
