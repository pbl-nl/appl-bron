import { ArrowUpRight, BookOpen, ChartNoAxesColumn, Microscope } from 'lucide-react'

const questions = [
  {
    label: 'Bevindingen begrijpen',
    icon: BookOpen,
    question: 'Waarom gaat bestaansonzekerheid volgens het SCP verder dan alleen geld?'
  },
  {
    label: 'Cijfers in context',
    icon: ChartNoAxesColumn,
    question:
      'Wat laten de tabellen over mantelzorg zien, en op welke groepen en onderzoeksperiode hebben die cijfers betrekking?'
  },
  {
    label: 'Onderzoek doorgronden',
    icon: Microscope,
    question:
      'Hoe is bestaansonzekerheid vanuit de beleving van mensen onderzocht, en wat zijn de beperkingen van die aanpak?'
  }
]

export default function SCPWelcome({
  onSelect,
  collectionName,
  selectedCount = 0,
  totalCount = 0
}: {
  onSelect: (question: string) => void
  collectionName?: string
  selectedCount?: number
  totalCount?: number
}) {
  return (
    <div className="mx-auto flex min-h-full w-full max-w-3xl flex-col justify-center px-3 py-8 md:px-6">
      <p className="mb-2 text-[11px] font-semibold tracking-[0.18em] text-sky-800 uppercase dark:text-sky-300">
        BRON · Publicatieverkenner
      </p>
      <h2 className="max-w-lg text-3xl leading-tight font-semibold tracking-tight text-slate-900 md:text-4xl dark:text-slate-100">
        Wat wil je onderzoeken?
      </h2>
      <p className="text-muted-foreground mt-4 max-w-xl text-[15px] leading-7">
        {collectionName ? `Je raadpleegt ${collectionName}. ` : 'Bevragen en raadplegen van openbare documenten met natuurlijke taal. '}
        Verken bevindingen, vergelijk perspectieven en bekijk hoe conclusies tot stand komen. Via de
        bronverwijzingen lees je de oorspronkelijke passages naast het antwoord.
      </p>
      <div className="mt-7 grid gap-3 sm:grid-cols-3">
        {(collectionName && collectionName !== 'SCP-publicaties' ? [
          { label: 'Bevindingen begrijpen', icon: BookOpen, question: 'Wat zijn de belangrijkste bevindingen in deze documenten?' },
          { label: 'Perspectieven vergelijken', icon: ChartNoAxesColumn, question: 'Waar vullen de documenten elkaar aan en waar verschillen hun conclusies?' },
          { label: 'Onderzoek doorgronden', icon: Microscope, question: 'Welke onderzoeksmethoden zijn gebruikt en welke beperkingen noemen de auteurs?' }
        ] : questions).map(({ label, icon: Icon, question }) => (
          <button
            key={label}
            type="button"
            onClick={() => onSelect(question)}
            className="group bg-background flex flex-col rounded-xl border border-slate-200 p-4 text-left transition-colors hover:border-sky-300 hover:bg-sky-50/40 focus-visible:outline-2 focus-visible:outline-sky-700 dark:border-slate-700 dark:hover:bg-sky-950/30"
          >
            <div className="mb-3 flex w-full items-center justify-between text-sky-800 dark:text-sky-300">
              <Icon className="size-4" />
              <ArrowUpRight className="size-3.5 opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100" />
            </div>
            <span className="text-muted-foreground mb-2 text-[11px] font-semibold">{label}</span>
            <span className="text-sm leading-6">{question}</span>
          </button>
        ))}
      </div>
      <p className="text-muted-foreground mt-5 text-xs leading-5">
        {totalCount
          ? `${selectedCount} van ${totalCount} publicaties geselecteerd. `
          : 'De collectie wordt geladen. '}
        Bepaal rechtsboven welke literatuur je wilt raadplegen.
      </p>
    </div>
  )
}
