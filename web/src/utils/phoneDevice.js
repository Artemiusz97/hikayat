export const formatCleanDeviceName = (rawName) => {
  const cleaned = String(rawName || 'Smartphone')
    .replace(/^[\p{Extended_Pictographic}\uFE0F\u200D\s]+/u, '')
    .trim();
  return cleaned || 'Smartphone';
};

export const resolveDeviceKey = (branding, session) => {
  const explicitKey = String(branding?.device_key || session?.phone_device_key || '').trim();
  if (explicitKey) return explicitKey;
  const rawName = formatCleanDeviceName(
    branding?.device_name || session?.phone_device_name || ''
  ).toLowerCase();
  if (rawName.includes('cyberdeck')) return 'cyberdeck';
  if (rawName.includes('comms pad')) return 'comms_pad';
  if (rawName.includes('telegraph pad')) return 'telegraph_pad';
  if (rawName.includes('arcane slate')) return 'arcane_slate';
  const scen = String(session?.scenario || '').toLowerCase();
  if (scen.includes('cyber')) return 'cyberdeck';
  if (scen.includes('sci_fi') || scen.includes('space')) return 'comms_pad';
  if (scen.includes('steam')) return 'telegraph_pad';
  if (scen.includes('fantasy')) return 'arcane_slate';
  return 'smartphone';
};

export const resolveLocalizedDeviceName = (t, branding, session) => {
  const key = resolveDeviceKey(branding, session);
  switch (key) {
    case 'cyberdeck':
      return t('phone.devices.cyberdeck', 'Cyberdeck');
    case 'comms_pad':
      return t('phone.devices.comms_pad', 'Comms Pad');
    case 'telegraph_pad':
      return t('phone.devices.telegraph_pad', 'Telegraph Pad');
    case 'arcane_slate':
      return t('phone.devices.arcane_slate', 'Arcane Slate');
    case 'smartphone':
    default:
      return t('phone.devices.smartphone', 'Smartphone');
  }
};
