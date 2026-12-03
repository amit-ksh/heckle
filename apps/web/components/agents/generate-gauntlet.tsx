"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, Icon, JudgingLoader } from "@heckle/ui";
import { ApiError } from "@/lib/api/client";
import { useGenerateGauntlet } from "@/lib/api/hooks";
import "./agents.css";

const MIN_PROGRESS_MS = 1200;
const STAGES = ["Reading what your agent does…", "Writing scenarios…", "Pairing each with a heckler…", "Setting pass and fail criteria…"];

export function errorText(e: unknown, fallback = "Something went wrong. Try again."): string {
  return e instanceof ApiError ? e.message : fallback;
}

/** "Generate a gauntlet": runs generateGauntlet with visible progress, then opens the editor. */
export function GenerateGauntlet({ agentId, variant = "primary", label = "Generate a gauntlet" }: { agentId: string; variant?: "primary" | "secondary"; label?: string }) {
  const router = useRouter();
  const gen = useGenerateGauntlet(agentId);
  const [stage, setStage] = useState(0);
  const [opening, setOpening] = useState(false);
  const busy = gen.isPending || opening;

  useEffect(() => {
    if (!busy) return;
    setStage(0);
    const t = setInterval(() => setStage((s) => Math.min(s + 1, STAGES.length - 1)), 1400);
    return () => clearInterval(t);
  }, [busy]);

  if (busy) {
    return (
      <div className="progress" data-testid="gauntlet-progress">
        <JudgingLoader label={STAGES[stage]} index="001" />
        <ol className="progress__list" aria-hidden="true">
          {STAGES.map((s, i) => (
            <li key={s}>{i < stage ? "done " : i === stage ? "now  " : "     "}{s}</li>
          ))}
        </ol>
      </div>
    );
  }

  return (
    <div className="stack">
      <div className="row">
        <Button
          variant={variant}
          icon="bolt"
          onClick={() =>
            gen.mutate(
              { name: "Booking basics", scenario_count: 5 },
              {
                onSuccess: (g) => {
                  // Keep the progress readable even when the answer comes back instantly.
                  setOpening(true);
                  setTimeout(() => router.push(`/gauntlets/${g.id}`), MIN_PROGRESS_MS);
                },
              },
            )
          }
        >
          {gen.isError ? "Try again" : label}
        </Button>
      </div>
      {gen.isError ? (
        <div className="notice notice--error" role="alert">
          <Icon name="alert" size={16} />
          <p>{errorText(gen.error, "Couldn't generate a gauntlet.")}</p>
        </div>
      ) : null}
    </div>
  );
}
