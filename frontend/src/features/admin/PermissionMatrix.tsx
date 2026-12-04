import { FEATURES, LEVELS, type FeatureKey, type FeatureLevel } from "../../lib/types";

export type Levels = Partial<Record<FeatureKey, FeatureLevel>>;

/** The level a feature has in ``levels``; a missing feature is View (the floor). */
export const levelOf = (levels: Levels, key: FeatureKey): FeatureLevel => levels[key] ?? "view";

/**
 * USR-05: one row per feature, View / Act / Approve as radio buttons. With ``base`` (the chosen set's levels) a row
 * that differs from the set says so, so per-user changes are visible.
 */
export function PermissionMatrix({ caption, levels, base, onChange, disabled = false }: {
  caption: string;
  levels: Levels;
  base?: Levels;
  onChange: (key: FeatureKey, level: FeatureLevel) => void;
  disabled?: boolean;
}) {
  return (
    <table className="w-full text-sm">
      <caption className="mb-1 text-left font-medium text-slate-800">{caption}</caption>
      <thead>
        <tr className="text-left text-xs text-slate-600">
          <th scope="col" className="py-1 pr-3">Feature</th>
          {LEVELS.map((l) => <th key={l.key} scope="col" className="px-2 py-1 text-center">{l.label}</th>)}
          <th scope="col" className="py-1 pl-3">What Act / Approve allow</th>
        </tr>
      </thead>
      <tbody>
        {FEATURES.map((f) => {
          const value = levelOf(levels, f.key);
          const changed = base !== undefined && value !== levelOf(base, f.key);
          return (
            <tr key={f.key} className="border-t border-slate-100">
              <th scope="row" className="py-1.5 pr-3 text-left font-normal">
                {f.label}
                {changed ? <span className="ml-2 text-xs text-amber-800">changed from set ({LEVELS.find((l) => l.key === levelOf(base, f.key))?.label})</span> : null}
              </th>
              {LEVELS.map((l) => (
                <td key={l.key} className="px-2 py-1.5 text-center">
                  <input
                    type="radio"
                    name={`${caption}-${f.key}`}
                    aria-label={`${f.label}: ${l.label}`}
                    checked={value === l.key}
                    disabled={disabled}
                    onChange={() => onChange(f.key, l.key)}
                    className="h-4 w-4"
                  />
                </td>
              ))}
              <td className="py-1.5 pl-3 text-xs text-slate-600">
                {[f.act !== "—" ? `Act: ${f.act}.` : "", f.approve !== "—" ? `Approve: ${f.approve}.` : ""].filter(Boolean).join(" ")}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
