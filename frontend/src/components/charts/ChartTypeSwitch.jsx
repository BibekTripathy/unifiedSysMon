const LABELS = { area: 'Area', line: 'Line', bars: 'Bars', donuts: 'Donuts', heatmap: 'Heatmap' };

/** Segmented control that picks how the whole System Metrics card draws its data. */
export default function ChartTypeSwitch({ types, value, onChange }) {
  return (
    <div className="flex rounded-lg border border-slate-200 dark:border-slate-600 overflow-hidden" role="group" aria-label="Chart type">
      {types.map((type) => (
        <button
          key={type}
          type="button"
          aria-pressed={value === type}
          onClick={() => onChange(type)}
          className={`px-2 py-1 text-xs ${
            value === type
              ? 'bg-indigo-500 text-white'
              : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
          }`}
        >
          {LABELS[type] || type}
        </button>
      ))}
    </div>
  );
}
