import { useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";

const input = "mt-1 block min-h-11 w-full rounded-lg border border-line bg-surface px-3 text-base";

export function TextField({ label, hint, ...rest }: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: ReactNode }) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="font-semibold">
        {label}
        {rest.required && <span className="text-ink-faint"> (required)</span>}
      </label>
      <input id={id} className={input} aria-describedby={hint ? `${id}-hint` : undefined} {...rest} />
      {hint && (
        <p id={`${id}-hint`} className="mt-1 text-sm text-ink-soft">
          {hint}
        </p>
      )}
    </div>
  );
}

export function SelectField({ label, options, placeholder, ...rest }: SelectHTMLAttributes<HTMLSelectElement> & { label: string; options: { id: string; name: string }[]; placeholder?: string }) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="font-semibold">
        {label}
        {rest.required && <span className="text-ink-faint"> (required)</span>}
      </label>
      <select id={id} className={input} {...rest}>
        <option value="">{placeholder ?? "Choose…"}</option>
        {options.map((o) => (
          <option key={o.id} value={o.id}>
            {o.name}
          </option>
        ))}
      </select>
    </div>
  );
}
