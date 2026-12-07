"use client";

import Link from "next/link";
import { Button, Icon, JudgingLoader } from "@heckle/ui";
import { GenerateGauntlet } from "@/components/agents/generate-gauntlet";
import type { Schemas } from "@/lib/api/client";
import "../agents/agents.css";

type Gauntlet = Schemas["Gauntlet"];

/** Shown while a gauntlet is still being written (the hook polls until it is ready). */
export function GeneratingGauntlet({ name }: { name: string }) {
  return (
    <div className="progress" data-testid="gauntlet-generating" role="status" aria-live="polite">
      <JudgingLoader label="Writing scenarios…" index="001" />
      <p className="muted">{`"${name}" is being written. This page updates when it is ready.`}</p>
    </div>
  );
}

/** Generation failed: say so and offer to start it again for the same agent. */
export function GenerationFailed({ gauntlet }: { gauntlet: Gauntlet }) {
  return (
    <div className="stack" data-testid="gauntlet-failed">
      <div className="notice notice--error" role="alert">
        <Icon name="alert" size={16} />
        <p>
          <b>{`Couldn't write the scenarios for "${gauntlet.name}".`}</b>{" "}
          <span data-testid="generation-error">{gauntlet.generation_error ?? "Nothing was saved."}</span>
        </p>
      </div>
      <div className="row">
        <GenerateGauntlet agentId={gauntlet.agent_id} label="Try again" />
        <Button as={Link} href="/gauntlets" variant="ghost">
          All gauntlets
        </Button>
      </div>
    </div>
  );
}
