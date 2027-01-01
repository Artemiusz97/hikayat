import { useId } from 'react';
import { Check } from 'lucide-react';
import { MotionButton } from '../../Common/MotionPrimitives';

export const SettingsGroup = ({
  title,
  icon: Icon = null,
  action = null,
  children,
  className = '',
}) => (
  <section className={`hk-flat-section space-y-3 ${className}`.trim()}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="text-xs font-semibold uppercase tracking-wider text-fantasy-accent flex items-center gap-1.5 min-w-0 leading-snug">
        {Icon && <Icon size={14} className="shrink-0" aria-hidden="true" />}
        <span>{title}</span>
      </h3>
      {action && <div className="flex flex-wrap items-center gap-1.5 shrink-0">{action}</div>}
    </div>
    {children}
  </section>
);

export const SettingRow = ({
  title,
  description = null,
  htmlFor = null,
  control,
  stacked = false,
  dimmed = false,
  className = '',
  testId = undefined,
}) => {
  const titleEl = htmlFor ? (
    <label
      htmlFor={htmlFor}
      className="text-xs font-semibold text-gray-100 leading-snug block"
    >
      {title}
    </label>
  ) : (
    <div className="text-xs font-semibold text-gray-100 leading-snug">{title}</div>
  );

  return (
    <div
      data-testid={testId}
      className={`${
        stacked
          ? 'space-y-2'
          : 'flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 sm:gap-4'
      } ${dimmed ? 'opacity-65' : ''} ${className}`.trim()}
    >
      <div className="min-w-0 flex-1">
        {titleEl}
        {description && (
          <p className="text-xs text-gray-300 leading-snug mt-0.5">{description}</p>
        )}
      </div>
      <div className={stacked ? 'min-w-0' : 'min-w-0 shrink-0'}>{control}</div>
    </div>
  );
};

export const SettingToggleRow = ({
  title,
  description = null,
  checked,
  onChange,
  disabled = false,
  dimmed = false,
  ariaLabel = undefined,
  testId = undefined,
  className = '',
}) => (
  <div
    data-testid={testId}
    className={`flex items-center justify-between gap-4 ${
      dimmed ? 'opacity-65' : ''
    } ${className}`.trim()}
  >
    <div className="min-w-0 flex-1">
      <div className="text-xs font-semibold text-gray-100 leading-snug">{title}</div>
      {description && (
        <p className="text-xs text-gray-300 leading-snug mt-0.5">{description}</p>
      )}
    </div>
    <button
      type="button"
      role="switch"
      aria-checked={Boolean(checked)}
      aria-label={ariaLabel || title}
      disabled={disabled}
      onClick={onChange}
      className={`hk-toggle ${checked ? 'is-on' : ''} disabled:cursor-not-allowed disabled:opacity-60`}
    />
  </div>
);

export const SettingSegmented = ({
  options,
  value,
  onChange,
  disabled = false,
  ariaLabel,
  className = '',
}) => (
  <div
    role="group"
    aria-label={ariaLabel}
    className={`inline-flex flex-wrap sm:flex-nowrap items-stretch gap-1 p-1 rounded-xl bg-gray-500/10 border border-fantasy-border/45 max-w-full ${className}`.trim()}
  >
    {options.map((opt) => {
      const selected = value === opt.id;
      const Icon = opt.icon || null;
      return (
        <MotionButton
          key={opt.id}
          type="button"
          disabled={disabled || opt.disabled}
          data-testid={opt.testId}
          aria-pressed={selected}
          onClick={() => onChange(opt.id)}
          className={`flex-1 sm:flex-initial min-w-0 px-2.5 py-1.5 rounded-lg text-xs font-semibold leading-snug flex items-center justify-center gap-1.5 border transition-colors disabled:opacity-60 ${
            selected
              ? 'bg-fantasy-accent/15 border-fantasy-accent text-fantasy-accent'
              : 'border-transparent text-gray-300 hover:text-gray-100 hover:bg-gray-500/10'
          }`}
        >
          {Icon && <Icon size={13} className="shrink-0" aria-hidden="true" />}
          <span>{opt.label}</span>
          {opt.sublabel && (
            <span className="text-[11px] font-mono tabular-nums text-gray-300">
              {opt.sublabel}
            </span>
          )}
        </MotionButton>
      );
    })}
  </div>
);

export const SettingChoiceGrid = ({
  options,
  value,
  onChange,
  disabled = false,
  columnsClass = 'grid-cols-1 sm:grid-cols-3',
  className = '',
}) => (
  <div className={`grid ${columnsClass} gap-2 ${className}`.trim()}>
    {options.map((opt) => {
      const selected = value === opt.id;
      return (
        <MotionButton
          key={opt.id}
          type="button"
          disabled={disabled || opt.disabled}
          data-testid={opt.testId}
          aria-pressed={selected}
          onClick={() => onChange(opt.id)}
          className={`flex flex-col p-2.5 rounded-xl border text-left transition-colors disabled:opacity-60 min-w-0 ${
            selected
              ? 'bg-fantasy-accent/15 border-fantasy-accent text-fantasy-accent'
              : 'bg-gray-500/10 border-fantasy-border/40 text-gray-200 hover:border-fantasy-border hover:text-gray-100'
          }`}
        >
          <div className="flex items-center justify-between gap-1.5 text-xs font-semibold w-full">
            <span className="leading-snug">{opt.label}</span>
            {selected && <Check size={13} className="shrink-0" aria-hidden="true" />}
          </div>
          {opt.desc && (
            <span
              className={`text-xs leading-snug mt-1 ${
                selected ? 'text-gray-200' : 'text-gray-300'
              }`}
            >
              {opt.desc}
            </span>
          )}
        </MotionButton>
      );
    })}
  </div>
);

export const SettingSliderRow = ({
  title,
  description = null,
  value,
  displayValue,
  min,
  max,
  step = 1,
  onChange,
  onReset = null,
  resetLabel = 'Reset',
  showReset = false,
  disabled = false,
  dimmed = false,
  labels = null,
  className = '',
  testId = undefined,
}) => {
  const inputId = useId();
  return (
    <div
      data-testid={testId}
      className={`space-y-1.5 ${dimmed ? 'opacity-65' : ''} ${className}`.trim()}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          <label
            htmlFor={inputId}
            className="text-xs font-semibold text-gray-100 leading-snug block"
          >
            {title}
          </label>
          {description && (
            <p className="text-xs text-gray-300 leading-snug mt-0.5">{description}</p>
          )}
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          {showReset && onReset && (
            <button
              type="button"
              onClick={onReset}
              disabled={disabled}
              className="text-xs font-semibold px-2 py-0.5 rounded-md border border-fantasy-border/50 text-gray-200 hover:text-fantasy-accent hover:border-fantasy-accent/50 transition-colors disabled:opacity-60"
            >
              {resetLabel}
            </button>
          )}
          <span className="hk-chip hk-chip-accent font-mono tabular-nums">
            {displayValue}
          </span>
        </div>
      </div>
      <input
        id={inputId}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        aria-label={title}
        aria-valuetext={displayValue}
        onChange={onChange}
        style={{
          '--attr-min': min,
          '--attr-max': max,
          '--control-value': value,
        }}
        className="hk-slider w-full disabled:opacity-50 disabled:cursor-not-allowed"
      />
      {Array.isArray(labels) && labels.length === 3 && (
        <div className="grid grid-cols-3 text-[11px] text-gray-300 font-medium -mt-1.5">
          <span className="text-left">{labels[0]}</span>
          <span className="text-center">{labels[1]}</span>
          <span className="text-right">{labels[2]}</span>
        </div>
      )}
    </div>
  );
};
