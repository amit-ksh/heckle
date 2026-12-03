"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { Button, Icon } from "@heckle/ui";

export interface Toast {
  id: number;
  text: string;
  href?: string;
  linkLabel?: string;
}

export function useToasts() {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const dismiss = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), []);
  const push = useCallback((t: Omit<Toast, "id">) => {
    const id = Date.now() + Math.random();
    setToasts((l) => [...l, { ...t, id }]);
    setTimeout(() => setToasts((l) => l.filter((x) => x.id !== id)), 8000);
  }, []);
  return { toasts, push, dismiss };
}

export function Toasts({ toasts, onDismiss }: { toasts: Toast[]; onDismiss: (id: number) => void }) {
  return (
    <div className="toasts" role="status" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className="toast">
          <Icon name="lock" size={16} />
          <span>{t.text}</span>
          {t.href ? (
            <Link className="hk-link" href={t.href}>
              {t.linkLabel ?? "Open"}
            </Link>
          ) : null}
          <Button size="s" variant="ghost" onClick={() => onDismiss(t.id)}>
            Dismiss
          </Button>
        </div>
      ))}
    </div>
  );
}
