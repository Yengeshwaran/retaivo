interface StatusPillProps {
  children: string;
  tone?: "neutral" | "success" | "warning" | "danger";
  dot?: boolean;
}

export function StatusPill({ children, tone = "neutral", dot = false }: StatusPillProps) {
  return (
    <span className={`status-pill status-pill-${tone}`}>
      {dot && <span className="status-dot" aria-hidden="true" />}
      {children}
    </span>
  );
}
