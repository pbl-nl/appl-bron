import { useTranslation } from 'react-i18next'
import { useEffect, useState } from 'react'
import { Check, LoaderCircle } from 'lucide-react'
import type { QueryProgress } from '@/api/lightrag'

function phase(stage: string) {
  if (stage === 'calculating') return 'calculation'
  if (stage === 'checking') return 'review'
  if (stage === 'answering') return 'answer'
  if (['searching', 'methods', 'tables', 'selecting'].includes(stage)) return 'sources'
  return 'question'
}

export default function AnswerProgress({ progress }: { progress?: QueryProgress }) {
  const { t } = useTranslation('retrieval')
  const current = phase(progress?.stage || 'prepare')
  const [started] = useState(() => Date.now())
  const [seconds, setSeconds] = useState(0)
  const [seen, setSeen] = useState<string[]>([current])
  useEffect(() => {
    setSeen((previous) => (previous.includes(current) ? previous : [...previous, current]))
  }, [current])
  useEffect(() => {
    const timer = window.setInterval(
      () => setSeconds(Math.floor((Date.now() - started) / 1000)),
      1000
    )
    return () => window.clearInterval(timer)
  }, [started])
  return (
    <div className="mb-4 rounded-xl border border-sky-100 bg-sky-50/50 p-3 dark:border-sky-900 dark:bg-sky-950/30">
      <div className="flex items-center gap-2 text-sm text-slate-600 dark:text-slate-300">
        <LoaderCircle
          className="size-4 animate-spin motion-reduce:animate-none"
          aria-hidden="true"
        />
        <span role="status" aria-live="polite">
          {t(`progress.stage.${progress?.stage || 'prepare'}`, { defaultValue: t('progress.stage.prepare') })}
        </span>
        <span className="ml-auto shrink-0 text-xs tabular-nums" aria-hidden="true">
          {seconds} s
        </span>
      </div>
      <ol
        className="mt-2 flex flex-wrap gap-2 text-[11px] text-slate-500 dark:text-slate-400"
        aria-label={t('progress.completed')}
      >
        {seen.map((item) => (
          <li
            key={item}
            className="flex items-center gap-1 rounded border border-slate-200 px-2 py-0.5 dark:border-slate-700"
            aria-current={item === current ? 'step' : undefined}
          >
            {item !== current && <Check className="size-3" aria-hidden="true" />}
            {t(`progress.phase.${item}`)}
          </li>
        ))}
      </ol>
    </div>
  )
}
