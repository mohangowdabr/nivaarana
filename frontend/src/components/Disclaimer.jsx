import { useI18n } from "../i18n";

export default function Disclaimer() {
  const { t } = useI18n();
  return (
    <footer className="mt-auto border-t-2 border-stone-300 bg-care-sand/80">
      <div className="max-w-5xl mx-auto px-4 py-4 flex flex-col sm:flex-row items-center justify-between gap-2 text-slate-800">
        <p className="text-base font-extrabold text-care-navy flex items-center gap-2">
          <span
            className="inline-block h-2.5 w-2.5 rounded-full bg-care-teal"
            aria-hidden="true"
          />
          {t("disclaimer")}
        </p>
        <p className="text-sm text-slate-700 font-medium">
          Nivaaran reminds and reports medicine schedules only — it does not give medical advice.
        </p>
      </div>
    </footer>
  );
}
