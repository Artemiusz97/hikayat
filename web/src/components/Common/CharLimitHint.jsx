/**
 * Displays a compact `{length}/{max}` character counter once input reaches
 * >= 80% of its maximum length (amber warning at >=80%, rose at 100%).
 */
export default function CharLimitHint({ length = 0, max, className = '', id }) {
  const safeMax = Number(max);
  if (!Number.isFinite(safeMax) || safeMax <= 0) {
    return null;
  }
  const safeLen = Math.max(0, Number(length) || 0);
  const threshold = Math.ceil(safeMax * 0.8);
  if (safeLen < threshold) {
    return null;
  }
  const atLimit = safeLen >= safeMax;
  const toneClass = atLimit ? 'text-rose-400 font-semibold' : 'text-amber-300';

  return (
    <span
      id={id}
      aria-live="polite"
      aria-atomic="true"
      className={`text-[10px] font-mono tabular-nums leading-none select-none ${toneClass}${className ? ` ${className}` : ''}`}
    >
      {safeLen}/{safeMax}
    </span>
  );
}
