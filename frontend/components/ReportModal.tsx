"use client";

import { Markdown } from "./ui";

/** Full-screen viewer for generated postmortems and runbooks. */
export function ReportModal({ title, markdown, filename, loading, onClose }: {
  title: string; markdown: string; filename: string;
  loading: boolean; onClose: () => void;
}) {
  const download = () => {
    const blob = new Blob([markdown], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70
                    p-6 backdrop-blur-sm" onClick={onClose}>
      <div className="flex h-full max-h-[85vh] w-full max-w-3xl flex-col
                      overflow-hidden rounded-xl border border-line bg-surface
                      animate-fade-up"
           onClick={(e) => e.stopPropagation()}>
        <header className="panel-header shrink-0">
          <h2 className="panel-title">{title}</h2>
          <div className="flex gap-1.5">
            <button className="btn !py-1" onClick={download} disabled={loading}>
              Download .md
            </button>
            <button className="btn !py-1" onClick={() => navigator.clipboard
              .writeText(markdown)} disabled={loading}>
              Copy
            </button>
            <button className="btn !py-1" onClick={onClose}>Close</button>
          </div>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
          {loading ? (
            <div className="flex h-full items-center justify-center text-xs text-muted">
              Reconstructing the incident and writing the report…
            </div>
          ) : (
            <Markdown text={markdown} />
          )}
        </div>
      </div>
    </div>
  );
}
