import { Camera, Image as ImageIcon, Loader2, Play, Video } from 'lucide-react';
import { formatTimestamp } from './phoneHelpers';
import { isIntimateMediaItem, isVideoMediaItem } from './phoneWallpapers';

const PhonePhotosApp = ({
  branding,
  mediaGallery = [],
  filteredGallery = [],
  galleryContacts = [],
  photoCategory,
  onChangePhotoCategory,
  photoContactFilter,
  onChangePhotoContactFilter,
  onSelectPhoto,
  allowIntimateFilter = true,
  clockFormat = '12h',
  t,
}) => {
  const categories = [
    { id: 'all', label: t('phone.vault.all', 'All') },
    { id: 'photo', label: t('phone.vault.photos', 'Photos') },
    ...(allowIntimateFilter ? [{ id: 'intimate', label: t('phone.vault.intimate', 'Intimate') }] : []),
    { id: 'video', label: t('phone.vault.videos', 'Videos') },
  ];

  return (
    <div className="flex flex-col h-full min-h-0 space-y-2.5">
      <div className="flex items-center justify-between pb-1 shrink-0">
        <h4 className="font-bold text-base text-gray-100 flex items-center gap-1.5">
          <Camera size={16} className="text-pink-300" aria-hidden="true" />
          <span>{branding.gallery_app_name || t('phone.apps.photos', 'Photo Vault')}</span>
        </h4>
        <span className="text-[11px] font-mono tabular-nums text-gray-300 font-medium">
          {filteredGallery.length} / {mediaGallery.length}
        </span>
      </div>

      {/* Category Filter Pills & Contact Selector */}
      <div className="space-y-2 shrink-0">
        <div className="flex flex-wrap gap-1.5">
          {categories.map((cat) => (
            <button
              key={cat.id}
              type="button"
              onClick={() => onChangePhotoCategory(cat.id)}
              aria-pressed={photoCategory === cat.id}
              className={`px-2.5 py-1 rounded-full text-xs font-semibold transition-colors border cursor-pointer ${
                photoCategory === cat.id
                  ? 'bg-pink-500/25 text-pink-100 border-pink-400/50'
                  : 'bg-white/[0.06] text-gray-300 border-white/10 hover:text-gray-100'
              }`}
            >
              {cat.label}
            </button>
          ))}
        </div>

        {galleryContacts.length > 0 && (
          <select
            value={photoContactFilter}
            aria-label={t('phone.vault.filter_contact_aria', 'Filter by contact')}
            onChange={(e) => onChangePhotoContactFilter(e.target.value)}
            className="hk-input w-full py-1.5 px-2.5 text-xs"
          >
            <option value="__all__">
              {t('phone.vault.all_contacts', 'All Contacts ({{count}})', {
                count: mediaGallery.length,
              })}
            </option>
            {galleryContacts.map((cName) => (
              <option key={cName} value={cName}>
                {cName}
              </option>
            ))}
          </select>
        )}
      </div>

      {filteredGallery.length === 0 ? (
        <div className="text-center py-14 px-4 text-gray-300 space-y-2">
          <ImageIcon size={32} className="mx-auto text-pink-300" aria-hidden="true" />
          <p className="text-xs font-medium text-gray-200">
            {t('phone.vault.empty', 'No matching media in vault.')}
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-2.5 overflow-y-auto custom-scrollbar pr-0.5 flex-1 min-h-0 content-start">
          {filteredGallery.map((media) => {
            const isVideo = isVideoMediaItem(media);
            const isIntimate = isIntimateMediaItem(media);
            const hasImage = Boolean(media.image_url);
            const isGenerating = media.image_status === 'generating';

            return (
              <button
                key={media.id || media.name}
                type="button"
                onClick={() => onSelectPhoto(media)}
                className="text-left rounded-2xl bg-white/[0.06] border border-white/10 hover:border-pink-400/55 overflow-hidden transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-pink-400"
              >
                <div className="h-32 hk-phone-media-frame flex flex-col items-center justify-center relative overflow-hidden text-center">
                  {hasImage ? (
                    <>
                      <img
                        src={media.image_url}
                        alt={media.caption || media.name}
                        loading="lazy"
                        className="absolute inset-0 w-full h-full object-cover object-top"
                      />
                      <div className="absolute inset-x-0 bottom-0 h-10 hk-phone-thumb-scrim pointer-events-none" />
                      <span
                        title={media.contact_name}
                        className="relative z-10 mt-auto pb-1.5 px-2 text-xs font-semibold hk-phone-home-text truncate max-w-full"
                      >
                        {media.contact_name}
                      </span>
                      {isVideo && (
                        <span className="absolute inset-0 m-auto w-8 h-8 rounded-full hk-phone-play-badge flex items-center justify-center hk-phone-icon-glyph pointer-events-none">
                          <Play size={14} className="ml-0.5" aria-hidden="true" />
                        </span>
                      )}
                    </>
                  ) : isGenerating ? (
                    <div className="flex flex-col items-center justify-center gap-1.5 p-2">
                      <Loader2 size={18} className="animate-spin text-pink-300" aria-hidden="true" />
                      <span className="text-[11px] font-semibold text-pink-200">
                        {t('phone.vault.generating', 'Developing...')}
                      </span>
                    </div>
                  ) : (
                    <div className="flex flex-col items-center justify-center p-2">
                      <div
                        className={`w-8 h-8 rounded-full flex items-center justify-center mb-1 ${
                          isIntimate
                            ? 'bg-pink-950/60 text-pink-300'
                            : isVideo
                              ? 'bg-cyan-950/60 text-cyan-300'
                              : 'bg-purple-950/60 text-purple-300'
                        }`}
                      >
                        {isVideo ? <Video size={16} aria-hidden="true" /> : <Camera size={16} aria-hidden="true" />}
                      </div>
                      <span
                        title={media.contact_name}
                        className="text-xs font-semibold text-gray-200 truncate max-w-full"
                      >
                        {media.contact_name}
                      </span>
                    </div>
                  )}

                  {isIntimate && (
                    <span className="absolute top-1.5 right-1.5 z-10 text-[11px] px-1.5 py-0.5 bg-rose-950/85 text-rose-200 rounded border border-rose-500/45 font-bold leading-none">
                      18+
                    </span>
                  )}
                  {!hasImage && !isGenerating && media.image_status === 'error' && (
                    <span
                      className="absolute top-1.5 left-1.5 z-10 text-[11px] px-1.5 py-0.5 bg-rose-950/90 text-rose-200 rounded border border-rose-500/45 font-bold leading-none"
                      title={t('phone.vault.generate_failed', 'Could not generate photo.')}
                    >
                      !
                    </span>
                  )}
                </div>

                <div className="p-2 min-w-0">
                  <span
                    title={media.caption || media.name}
                    className="text-xs text-gray-200 truncate block"
                  >
                    {media.caption || media.name}
                  </span>
                  <span className="text-[11px] font-mono tabular-nums text-gray-300 block mt-0.5">
                    {formatTimestamp(media.timestamp, clockFormat)}
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default PhonePhotosApp;
