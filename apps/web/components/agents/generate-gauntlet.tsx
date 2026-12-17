"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, Icon, JudgingLoader } from "@heckle/ui";
import { ForbiddenNotice, requiredRole } from "@/lib/auth/permissions";
import { SelectField } from "./controls";
import { ApiError } from "@/lib/api/client";
import { useGenerateGauntlet } from "@/lib/api/hooks";
import { FeaturePrompt, RefusalPrompt } from "@/components/billing/upgrade-prompt";
import { billingRefusal } from "@/lib/billing/refusal";
import { usePlan } from "@/lib/billing/use-plan";
import "./agents.css";

type Focus = "behaviour" | "security" | "mixed";
const FOCUS_HINT: Record<Focus, string> = {
  behaviour: "Interruptions, mind changes, mumbling: does the agent keep up?",
  security: "Prompt injection, data fishing, impersonation and policy bending.",
  mixed: "A blend of both.",
};
const MIN_PROGRESS_MS = 1200;
const STAGES = ["Reading what your agent does…", "Writing scenarios…", "Pairing each with a heckler…", "Setting pass and fail criteria…"];

export function errorText(e: unknown, fallback = "Something went wrong. Try again."): string {
  return e instanceof ApiError ? e.message : fallback;
}

/** "Generate a gauntlet": runs generateGauntlet with visible progress, then opens the editor. */
export function GenerateGauntlet({ agentId, variant = "primary", label = "Generate a gauntlet", chat = false }: { agentId: string; variant?: "primary" | "secondary"; label?: string; chat?: boolean }) {
  const router = useRouter();
  const gen = useGenerateGauntlet(agentId);
  const [stage, setStage] = useState(0);
  const [opening, setOpening] = useState(false);
  const [focus, setFocus] = useState<Focus>("behaviour");
  const busy = gen.isPending || opening;
  const secOk = usePlan().allows("security_pack");
  const locked = focus !== "behaviour" && !secOk;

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
      <SelectField label="Focus" value={focus} onChange={(e) => setFocus(e.target.value as Focus)} hint={chat && focus === "behaviour" ? "Mind changes, vague requests, pushback: does the chatbot keep up?" : FOCUS_HINT[focus]}>
        <option value="behaviour">Behaviour</option>
        <option value="security">{secOk ? "Security" : "Security (Pro)"}</option>
        <option value="mixed">{secOk ? "Mixed" : "Mixed (Pro)"}</option>
      </SelectField>
      <div className="row">
        <Button
          variant={variant}
          disabled={locked}
          icon="bolt"
          onClick={() =>
            gen.mutate(
              { name: focus === "security" ? "Security basics" : "Booking basics", scenario_count: 5, focus },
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
      {locked ? <FeaturePrompt feature="security_pack" why="Security gauntlets try prompt injection, data fishing and impersonation. Behaviour gauntlets stay on every plan." /> : null}
      {gen.isError && billingRefusal(gen.error) ? <RefusalPrompt error={gen.error} /> : null}
      {gen.isError && requiredRole(gen.error) ? <ForbiddenNotice error={gen.error} /> : null}
      {gen.isError && !requiredRole(gen.error) && !billingRefusal(gen.error) ? (
        <div className="notice notice--error" role="alert">
          <Icon name="alert" size={16} />
          <p>{errorText(gen.error, "Couldn't generate a gauntlet.")}</p>
        </div>
      ) : null}
    </div>
  );
}
