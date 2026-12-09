const STATUS_STYLES = {
  pending: {
    label: "Pending",
    classes: "bg-amber-100 text-amber-950 border-amber-400",
  },
  sent: {
    label: "Reminder Sent",
    classes: "bg-sky-100 text-sky-950 border-sky-400",
  },
  taken: {
    label: "Taken",
    classes: "bg-emerald-100 text-emerald-950 border-emerald-500",
  },
  skipped: {
    label: "Skipped",
    classes: "bg-slate-200 text-slate-900 border-slate-400",
  },
  missed: {
    label: "Missed",
    classes: "bg-rose-100 text-rose-950 border-rose-500",
  },
};

export default function StatusBadge({ status, size = "lg" }) {
  const key = String(status || "pending").toLowerCase();
  const config = STATUS_STYLES[key] || {
    label: status || "Unknown",
    classes: "bg-slate-100 text-slate-900 border-slate-400",
  };

  const sizeClasses =
    size === "sm"
      ? "px-3 py-1 text-sm"
      : "px-4 py-1.5 text-base sm:text-lg";

  return (
    <span
      className={`inline-flex items-center justify-center rounded-full border-2 font-bold tracking-wide uppercase ${sizeClasses} ${config.classes}`}
    >
      {config.label}
    </span>
  );
}
