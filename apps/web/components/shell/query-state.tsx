"use client";

import { Button, Icon, Skeleton } from "@heckle/ui";
import type { UseQueryResult } from "@tanstack/react-query";
import { ApiError } from "@/lib/api/client";

/** Loading, error and retry for a query. Renders `children(data)` once data is in. */
export function QueryState<T>({ query, children }: { query: UseQueryResult<T>; children: (data: T) => React.ReactNode }) {
  if (query.isPending) {
    return (
      <div className="qstate" role="status" aria-label="Loading">
        <Skeleton height={56} />
        <Skeleton height={56} width="92%" />
        <Skeleton height={56} width="84%" />
      </div>
    );
  }
  if (query.isError) {
    const msg = query.error instanceof ApiError ? query.error.message : "Couldn't load this. Check your connection and try again.";
    return (
      <div className="qstate qstate--error" role="alert">
        <Icon name="alert" size={20} />
        <p>{msg}</p>
        <Button size="s" variant="secondary" onClick={() => void query.refetch()}>
          Try again
        </Button>
      </div>
    );
  }
  return <>{children(query.data)}</>;
}
