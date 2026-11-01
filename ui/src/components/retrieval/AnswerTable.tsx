import { ReactNode } from 'react'
import { Table2 } from 'lucide-react'

/** One semantic table treatment for every Markdown answer, including citations. */
export default function AnswerTable({ children }: { children?: ReactNode }) {
  return (
    <div className="bron-answer-table not-prose my-5 overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-700 dark:bg-slate-950">
      <div className="flex items-center gap-2 border-b border-slate-200 bg-slate-50 px-4 py-2.5 text-xs font-semibold text-slate-700 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200">
        <Table2 className="size-4" aria-hidden="true" />
        Tabel
        <span className="ml-auto text-[11px] font-normal text-slate-500 dark:text-slate-400">
          Waarden en bronverwijzingen
        </span>
      </div>
      <div
        className="max-h-[32rem] overflow-auto focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-sky-600"
        role="region"
        aria-label="Tabel; gebruik de pijltoetsen om te scrollen"
        tabIndex={0}
      >
        <table>{children}</table>
      </div>
    </div>
  )
}
