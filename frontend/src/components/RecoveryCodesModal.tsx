import { useState } from "react";

interface Props {
  codes: string[];
  onDone: () => void;
}

export function RecoveryCodesModal({ codes, onDone }: Props) {
  const [copied, setCopied] = useState(false);
  const [confirmed, setConfirmed] = useState(false);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(codes.join("\n"));
    setCopied(true);
  };

  const handleDownload = () => {
    const blob = new Blob([codes.join("\n") + "\n"], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "datamix-recovery-codes.txt";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-700 bg-slate-900 p-6 shadow-2xl">
        <h2 className="text-lg font-semibold text-white">Save your recovery codes</h2>
        <p className="mt-1 text-sm text-slate-300">
          These 10 single-use codes are shown only once. Store them in a password manager in case
          you lose your passkey device.
        </p>

        <div className="mt-4 grid grid-cols-2 gap-2 rounded-xl border border-slate-800 bg-slate-950 p-3 font-mono text-xs text-emerald-300">
          {codes.map((code) => (
            <div key={code} className="select-all text-center">
              {code}
            </div>
          ))}
        </div>

        <div className="mt-4 flex gap-2">
          <button
            type="button"
            onClick={handleCopy}
            className="flex-1 rounded-lg border border-slate-700 px-3 py-2 text-sm font-medium text-slate-200 hover:bg-slate-800"
          >
            {copied ? "Copied" : "Copy all"}
          </button>
          <button
            type="button"
            onClick={handleDownload}
            className="flex-1 rounded-lg border border-slate-700 px-3 py-2 text-sm font-medium text-slate-200 hover:bg-slate-800"
          >
            Download .txt
          </button>
        </div>

        <label className="mt-4 flex items-center gap-2 text-xs text-slate-300">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(e) => setConfirmed(e.target.checked)}
            className="rounded border-slate-600"
          />
          I have saved these recovery codes in a safe place.
        </label>

        <button
          type="button"
          disabled={!confirmed}
          onClick={onDone}
          className="mt-4 w-full rounded-lg bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-40"
        >
          Continue
        </button>
      </div>
    </div>
  );
}
