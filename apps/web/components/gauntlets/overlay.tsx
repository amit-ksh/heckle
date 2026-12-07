"use client";

import { useEffect, useRef } from "react";
import { Button } from "@heckle/ui";
import "../agents/agents.css";

/** Escape closes; focus moves in on open, returns to the opener on close; Tab stays inside. */
function useModal(onClose: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const root = ref.current;
    const focusable = () => Array.from(root?.querySelectorAll<HTMLElement>("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])") ?? []).filter((e) => !e.hasAttribute("disabled"));
    focusable()[0]?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      } else if (e.key === "Tab") {
        const f = focusable();
        if (!f.length) return;
        const first = f[0];
        const last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      opener?.focus?.();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return ref;
}

interface ConfirmProps {
  title: string;
  body: string;
  confirmLabel: string;
  cancelLabel?: string;
  danger?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmDialog({ title, body, confirmLabel, cancelLabel = "Cancel", danger, onConfirm, onCancel }: ConfirmProps) {
  const ref = useModal(onCancel);
  return (
    <div className="overlay">
      <div ref={ref} className="dialog" role="alertdialog" aria-modal="true" aria-labelledby="dlg-title" aria-describedby="dlg-body">
        <h2 className="h3" id="dlg-title">
          {title}
        </h2>
        <p id="dlg-body">{body}</p>
        <div className="row">
          <Button variant={danger ? "danger" : "primary"} onClick={onConfirm}>
            {confirmLabel}
          </Button>
          <Button variant="secondary" onClick={onCancel}>
            {cancelLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}

/** A modal that holds a form or a result. Focus stays inside; Escape dismisses it. */
export function FormDialog({ title, onClose, children, wide }: { title: string; onClose: () => void; children: React.ReactNode; wide?: boolean }) {
  const ref = useModal(onClose);
  return (
    <div className="overlay">
      <div ref={ref} className="dialog" style={wide ? { width: "min(600px, 100%)" } : undefined} role="dialog" aria-modal="true" aria-labelledby="fdlg-title">
        <h2 className="h3" id="fdlg-title">
          {title}
        </h2>
        {children}
      </div>
    </div>
  );
}

export function Drawer({ label, onClose, children }: { label: string; onClose: () => void; children: React.ReactNode }) {
  const ref = useModal(onClose);
  return (
    // eslint-disable-next-line jsx-a11y/no-static-element-interactions -- backdrop click is a mouse convenience; Escape and the Close button are the keyboard paths
    <div className="overlay overlay--drawer" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside ref={ref} className="drawer" role="dialog" aria-modal="true" aria-label={label}>
        <div className="drawer__head">
          <span />
          <Button variant="ghost" size="s" icon="cross" onClick={onClose}>
            Close
          </Button>
        </div>
        {children}
      </aside>
    </div>
  );
}
