"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, Field } from "@heckle/ui";
import { toE164 } from "@/lib/phone";

export function CtaForm() {
  const router = useRouter();
  const [value, setValue] = useState("");
  const [error, setError] = useState<string>();

  return (
    <form
      className="lp-form"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        const num = toE164(value);
        if (!num) {
          setError("Enter a full number with country code, like +1 415 555 0142.");
          return;
        }
        setError(undefined);
        router.push(`/get-heckled?number=${encodeURIComponent(num)}`);
      }}
    >
      <Field
        label="Your number"
        mono
        type="tel"
        name="number"
        autoComplete="tel"
        inputMode="tel"
        placeholder="+1 415 555 0142"
        value={value}
        error={error}
        onChange={(e) => {
          setValue(e.target.value);
          if (error) setError(undefined);
        }}
      />
      <Button type="submit" variant="primary" size="m" arrow>
        Call me
      </Button>
    </form>
  );
}
