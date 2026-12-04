/** A shield mark for security hecklers. The design system has no shield icon yet, so this is drawn locally. */
export function SecurityBadge({ className }: { className?: string }) {
  return (
    <span className={`hk-badge hk-badge--neutral${className ? ` ${className}` : ""}`} data-testid="security-badge">
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M12 3 4 6v6c0 4.5 3.2 7.8 8 9 4.8-1.2 8-4.5 8-9V6l-8-3Z" />
        <path d="m9 12 2 2 4-4" />
      </svg>
      Security
    </span>
  );
}
