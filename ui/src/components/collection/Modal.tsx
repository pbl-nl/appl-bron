import { useTranslation } from 'react-i18next'
import { collectionText as tr } from '@/lib/interfaceLanguage'
import { useEffect, useRef, type ReactNode } from 'react'
import { X } from 'lucide-react'
import Button from '@/components/ui/Button'

export default function Modal({
  title,
  children,
  onClose
}: {
  title: string
  children: ReactNode
  onClose: () => void
}) {
  useTranslation('collections')
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => dialog?.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
      className="bg-background text-foreground m-auto max-h-[90dvh] w-[min(620px,calc(100vw-32px))] overflow-auto rounded-2xl border p-0 shadow-2xl backdrop:bg-slate-950/30"
    >
      <div className="flex items-center justify-between border-b px-6 py-4">
        <h2 className="text-lg font-semibold">{title}</h2>
        <Button variant="ghost" size="icon" aria-label={tr("Venster sluiten")} onClick={onClose}>
          <X className="size-4" />
        </Button>
      </div>
      <div className="p-6">{children}</div>
    </dialog>
  )
}
