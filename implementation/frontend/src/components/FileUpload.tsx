import { useId } from "react";

export const MAX_FILES = 5;
export const MAX_FILE_BYTES = 10 * 1024 * 1024;
const ACCEPT = ".pdf,.png,.jpg,.jpeg,.txt,application/pdf,image/png,image/jpeg,text/plain";

/** Evidence picker. Hints are ergonomics only — the backend validates content and type. */
export function FileUpload({
  files,
  onChange,
  required = false,
  label = "Evidence files",
}: {
  files: File[];
  onChange: (files: File[]) => void;
  required?: boolean;
  label?: string;
}) {
  const id = useId();
  const hintId = `${id}-hint`;
  const warnId = `${id}-warn`;
  const oversize = files.filter((f) => f.size > MAX_FILE_BYTES).map((f) => f.name);
  const warning =
    files.length > MAX_FILES
      ? `At most ${MAX_FILES} files can be attached.`
      : oversize.length
        ? `Too large (over 10 MB): ${oversize.join(", ")}`
        : null;
  return (
    <div className="mb-4">
      <label htmlFor={id} className="mb-1 block text-sm font-medium">
        {label}
        {required ? " (at least one required)" : " (optional)"}
      </label>
      <input
        id={id}
        type="file"
        multiple
        accept={ACCEPT}
        aria-describedby={warning ? `${hintId} ${warnId}` : hintId}
        onChange={(e) => onChange(Array.from(e.target.files ?? []))}
      />
      <p id={hintId} className="mt-1 text-xs text-slate-500">
        Up to {MAX_FILES} files, 10 MB each: PDF, PNG, JPEG or plain text.
      </p>
      {warning && (
        <p id={warnId} className="mt-1 text-sm text-amber-700">
          {warning}
        </p>
      )}
      {files.length > 0 && (
        <ul className="mt-1 text-sm text-slate-700">
          {files.map((f) => (
            <li key={`${f.name}-${f.size}`}>{f.name}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
