import { useEffect, useRef } from 'react';
import {
  Camera,
  Check,
  Image as ImageIcon,
  Loader2,
  Play,
  RefreshCw,
  Sparkles,
  Video,
  X,
} from 'lucide-react';
import { isTopEscapeLayer, registerEscapeLayer } from '../Common/MotionPrimitives';
import { isVideoMediaItem } from './phoneWallpapers';

const PhonePhotoLightbox = ({
  photo,
  sessionId,
  isImgGenActive,
  generatingPhotoId,
  deletingPhoto,
  photoActionError,
  isSelectedPhotoActiveWallpaper,
  onClosePhoto,
  onGenerateMediaPhoto,
  onSetPhotoAsWallpaper,
  onDeleteMedia,
  t,
}) => {
  const onCloseRef = useRef(onClosePhoto);
  onCloseRef.current = onClosePhoto;
  const dialogRef = useRef(null);
  const previousFocusRef = useRef(null);

  useEffect(() => {
    if (!photo) return undefined;
    const token = Symbol('phone-photo-lightbox');
    const unregister = registerEscapeLayer(token);
    previousFocusRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const frame = requestAnimationFrame(() => {
      const node = dialogRef.current;
      if (node && !node.contains(document.activeElement)) {
        const closeBtn = node.querySelector('button:not(:disabled)');
        if (closeBtn) closeBtn.focus({ preventScroll: true });
        else node.focus({ preventScroll: true });
      }
    });
    const onKeyDown = (e) => {
      if (e.key === 'Escape' && !e.defaultPrevented && isTopEscapeLayer(token)) {
        e.preventDefault();
        e.stopPropagation();
        onCloseRef.current?.();
        return;
      }
      if (e.key === 'Tab' && isTopEscapeLayer(token)) {
        const node = dialogRef.current;
        if (!node) return;
        const focusables = Array.from(
          node.querySelectorAll(
            'button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])'
          )
        ).filter((el) => !el.hasAttribute('disabled') && !el.closest('[aria-hidden="true"]'));
        if (focusables.length === 0) {
          e.preventDefault();
          node.focus({ preventScroll: true });
          return;
        }
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        const active = document.activeElement;
        if (e.shiftKey) {
          if (active === first || active === node || !node.contains(active)) {
            e.preventDefault();
            last.focus({ preventScroll: true });
          }
        } else if (active === last || !node.contains(active)) {
          e.preventDefault();
          first.focus({ preventScroll: true });
        }
      }
    };
    window.addEventListener('keydown', onKeyDown, true);
    return () => {
      unregister();
      cancelAnimationFrame(frame);
      window.removeEventListener('keydown', onKeyDown, true);
      const prev = previousFocusRef.current;
      if (prev && typeof prev.focus === 'function' && prev.isConnected) {
        prev.focus({ preventScroll: true });
      }
    };
  }, [photo]);

  if (!photo) return null;

  const isVideo = isVideoMediaItem(photo);
  const isGenerating =
    photo.image_status === 'generating' ||
    (photo.id && String(generatingPhotoId) === String(photo.id));
  const hasImage = Boolean(photo.image_url);

  return (
    <div
      ref={dialogRef}
      tabIndex={-1}
      role="dialog"
      aria-modal="true"
      aria-label={photo.name || photo.contact_name || t('phone.vault.preview_aria', 'Media preview')}
      className="absolute inset-0 hk-phone-lightbox z-30 flex flex-col p-4"
    >
      <div className="flex justify-between items-center pb-2.5 mb-2 border-b border-fantasy-border/40 shrink-0 gap-2">
        <span title={photo.contact_name} className="font-bold text-sm text-pink-200 truncate">
          {photo.contact_name}
        </span>
        <button
          type="button"
          onClick={onClosePhoto}
          aria-label={t('common.close', 'Close')}
          className="p-1.5 rounded-full text-gray-200 hover:text-gray-100 hover:bg-white/10 cursor-pointer shrink-0"
        >
          <X size={16} aria-hidden="true" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto custom-scrollbar flex flex-col items-center justify-center p-3 text-center space-y-3 min-h-0">
        {hasImage ? (
          <div className="relative w-full max-w-[300px] rounded-2xl overflow-hidden border border-white/15 hk-phone-media-frame shadow-lg shrink-0">
            <img
              src={photo.image_url}
              alt={photo.caption || photo.name}
              className="w-full max-h-[380px] object-cover object-top"
            />
            {isVideo && (
              <span className="absolute inset-0 m-auto w-11 h-11 rounded-full hk-phone-play-badge flex items-center justify-center hk-phone-icon-glyph">
                <Play size={18} className="ml-0.5" aria-hidden="true" />
              </span>
            )}
          </div>
        ) : isGenerating ? (
          <div className="w-full max-w-[260px] h-52 rounded-2xl border border-pink-400/40 bg-pink-950/25 flex flex-col items-center justify-center gap-2 shrink-0">
            <Loader2 size={26} className="animate-spin text-pink-300" aria-hidden="true" />
            <span className="text-xs font-semibold text-pink-100">
              {t('phone.vault.generating', 'Developing...')}
            </span>
          </div>
        ) : (
          <div className="w-16 h-16 rounded-full bg-pink-950/55 border border-pink-400/45 flex items-center justify-center text-pink-200 shrink-0">
            {isVideo ? <Video size={28} aria-hidden="true" /> : <Camera size={28} aria-hidden="true" />}
          </div>
        )}

        <h5 className="font-bold text-sm text-gray-100">{photo.name}</h5>
        <p className="text-xs text-gray-200 leading-relaxed max-w-xs italic">{photo.caption}</p>

        {photoActionError && (
          <p role="alert" className="text-xs text-rose-200 bg-rose-950/60 border border-rose-500/45 rounded-xl px-3 py-1.5 max-w-xs">
            {photoActionError}
          </p>
        )}

        {photo.tags?.length > 0 && (
          <div className="flex flex-wrap gap-1.5 justify-center">
            {photo.tags.map((tag, i) => (
              <span key={i} className="text-[11px] px-2 py-0.5 bg-white/10 text-gray-200 rounded-full font-mono">
                #{tag}
              </span>
            ))}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-center gap-2 pt-2">
          {photo.id && isImgGenActive && (
            <button
              type="button"
              disabled={isGenerating}
              onClick={() => onGenerateMediaPhoto(photo.id, { forceRegenerate: hasImage })}
              className="px-3 py-1.5 rounded-xl bg-pink-500/25 hover:bg-pink-500/40 text-pink-100 border border-pink-400/50 text-xs font-bold transition-colors cursor-pointer disabled:text-gray-300 flex items-center gap-1.5"
            >
              {isGenerating ? (
                <Loader2 size={13} className="animate-spin" aria-hidden="true" />
              ) : hasImage ? (
                <RefreshCw size={13} aria-hidden="true" />
              ) : (
                <Sparkles size={13} aria-hidden="true" />
              )}
              <span>
                {hasImage
                  ? t('phone.vault.regenerate', 'Regenerate')
                  : t('phone.vault.generate_photo', 'Generate Photo')}
              </span>
            </button>
          )}

          {hasImage && !isVideo && sessionId && (
            <button
              type="button"
              onClick={() => onSetPhotoAsWallpaper(photo)}
              className={`px-3 py-1.5 rounded-xl border text-xs font-bold transition-colors cursor-pointer flex items-center gap-1.5 ${
                isSelectedPhotoActiveWallpaper
                  ? 'bg-emerald-500/30 text-emerald-100 border-emerald-400/55'
                  : 'bg-sky-500/25 hover:bg-sky-500/40 text-sky-100 border-sky-400/50'
              }`}
            >
              {isSelectedPhotoActiveWallpaper ? (
                <Check size={13} aria-hidden="true" />
              ) : (
                <ImageIcon size={13} aria-hidden="true" />
              )}
              <span>
                {isSelectedPhotoActiveWallpaper
                  ? t('phone.vault.active_wallpaper', 'Active Wallpaper')
                  : t('phone.vault.set_wallpaper', 'Set as Wallpaper')}
              </span>
            </button>
          )}

          {photo.id && (
            <button
              type="button"
              disabled={deletingPhoto}
              onClick={() => onDeleteMedia(photo)}
              className="px-3 py-1.5 rounded-xl bg-rose-950/60 hover:bg-rose-900/70 text-rose-200 border border-rose-500/45 text-xs font-bold transition-colors cursor-pointer"
            >
              {deletingPhoto
                ? t('phone.vault.deleting', 'Deleting...')
                : t('phone.vault.delete_media', 'Delete Media')}
            </button>
          )}
        </div>
      </div>
    </div>
  );
};

export default PhonePhotoLightbox;
