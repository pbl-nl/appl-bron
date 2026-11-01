import { useCallback, useEffect, useState } from 'react'
import {
  Check,
  History,
  Library,
  LoaderCircle,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Users
} from 'lucide-react'
import Button from '@/components/ui/Button'
import Modal from '@/components/collection/Modal'
import { api, ApiError } from '@/api/collections'

type Role = 'member' | 'curator' | 'admin'
type User = { email: string; role: Role; active: boolean; revision: number; has_signed_in: boolean }
type Group = { id: string; name: string; active: boolean; revision: number; emails: string[] }
type Grant = { group_id: string; permission: 'read' | 'edit' }
type Collection = {
  id: string
  name: string
  description: string
  visibility: 'organisation' | 'groups'
  revision: number
  grants: Grant[]
  document_count: number
  manager_email: string | null
}
type Event = {
  id: number
  actor: string
  origin: string
  action: string
  target: string
  before_state: Record<string, unknown> | null
  after_state: Record<string, unknown>
  created_at: string
}
type State = { accounts: User[]; groups: Group[]; collections: Collection[]; events: Event[] }
type Editor =
  | { type: 'user'; value?: User }
  | { type: 'group'; value?: Group }
  | { type: 'collection'; value: Collection }
const roles: Record<Role, string> = {
  member: 'Gebruiker',
  curator: 'Kennisbeheerder',
  admin: 'Administrator'
}
const input = 'w-full rounded-lg border bg-background px-3 py-2.5 text-sm focus:outline-sky-700'
const tabs = [
  { id: 'users', title: 'Gebruikers', Icon: Users },
  { id: 'groups', title: 'Groepen', Icon: ShieldCheck },
  { id: 'collections', title: 'Collectierechten', Icon: Library },
  { id: 'audit', title: 'Logboek', Icon: History }
] as const
type Tab = (typeof tabs)[number]['id']
const errorText = (error: unknown) =>
  error instanceof Error ? error.message : 'De wijziging is niet gelukt.'

function UserEditor({
  value,
  busy,
  save
}: {
  value?: User
  busy: boolean
  save: (body: unknown) => void
}) {
  const [email, setEmail] = useState(value?.email || '')
  const [role, setRole] = useState<Role>(value?.role || 'member')
  const [active, setActive] = useState(value?.active ?? true)
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        save({ email, role, active, revision: value?.revision || 0 })
      }}
      className="space-y-5"
    >
      <label className="block text-sm font-medium">
        E-mailadres
        <input
          type="email"
          required
          maxLength={254}
          readOnly={Boolean(value)}
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className={`${input} read-only:bg-muted mt-2`}
          placeholder="naam@scp.nl"
        />
      </label>
      <label className="block text-sm font-medium">
        Rol
        <select
          value={role}
          onChange={(e) => setRole(e.target.value as Role)}
          className={`${input} mt-2`}
        >
          {Object.entries(roles).map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <p className="rounded-xl bg-slate-50 p-4 text-sm leading-6 text-slate-600 dark:bg-slate-900 dark:text-slate-300">
        {role === 'admin'
          ? 'Beheert gebruikers, groepen en alle organisatiecollecties. Persoonlijke collecties van anderen blijven privé.'
          : role === 'curator'
            ? 'Kan organisatiecollecties aanmaken en de eigen organisatiecollecties vullen. Een administrator bepaalt met wie ze worden gedeeld.'
            : 'Kan eigen privécollecties aanmaken en raadpleegt organisatiekennis volgens de toegekende groepsrechten.'}
      </p>
      <label className="flex items-center gap-3 text-sm">
        <input
          type="checkbox"
          checked={active}
          onChange={(e) => setActive(e.target.checked)}
          className="size-4 accent-sky-800"
        />
        Toegang actief
      </label>
      {!active && (
        <p className="text-muted-foreground text-xs leading-5">
          De toegang wordt geblokkeerd; documenten, gesprekken en groepsindeling blijven bewaard.
          Bij heractiveren gelden de bestaande rechten weer.
        </p>
      )}
      {!value && (
        <p className="text-muted-foreground text-xs leading-5">
          Deze gebruiker meldt zich aan via de bestaande organisatieaanmelding. BRON maakt geen
          wachtwoord aan en verstuurt geen uitnodigingsmail.
        </p>
      )}
      <Button type="submit" disabled={busy || !email.trim()}>
        {busy && <LoaderCircle className="mr-2 size-4 animate-spin" />}Rechten opslaan
      </Button>
    </form>
  )
}

function GroupEditor({
  value,
  accounts,
  busy,
  save
}: {
  value?: Group
  accounts: User[]
  busy: boolean
  save: (body: unknown) => void
}) {
  const [name, setName] = useState(value?.name || '')
  const [active, setActive] = useState(value?.active ?? true)
  const [emails, setEmails] = useState<string[]>(value?.emails || [])
  const [search, setSearch] = useState('')
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        save({ name, emails, active, revision: value?.revision || 0 })
      }}
      className="space-y-5"
    >
      <label className="block text-sm font-medium">
        Groepsnaam
        <input
          required
          maxLength={120}
          value={name}
          onChange={(e) => setName(e.target.value)}
          className={`${input} mt-2`}
          placeholder="Bijvoorbeeld: onderzoeksteam Zorg"
        />
      </label>
      <label className="flex items-center gap-3 text-sm">
        <input
          type="checkbox"
          checked={active}
          onChange={(e) => setActive(e.target.checked)}
          className="size-4 accent-sky-800"
        />
        Groep actief
      </label>
      <p className="text-muted-foreground text-xs leading-5">
        Een inactieve groep geeft geen toegang tot collecties. De ledenlijst en rechten blijven
        bewaard.
      </p>
      <div>
        <p className="mb-2 text-sm font-medium">Leden · {emails.length} geselecteerd</p>
        <input
          aria-label="Zoeken in groepsleden"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className={input}
          placeholder="Zoek een gebruiker"
        />
        <div className="mt-3 max-h-64 overflow-auto rounded-xl border">
          {accounts
            .filter((u) => u.email.includes(search.toLowerCase()))
            .map((u) => (
              <label
                key={u.email}
                className="flex items-start gap-3 border-b p-3 text-sm last:border-0"
              >
                <input
                  type="checkbox"
                  checked={emails.includes(u.email)}
                  onChange={(e) =>
                    setEmails((current) =>
                      e.target.checked
                        ? [...current, u.email]
                        : current.filter((x) => x !== u.email)
                    )
                  }
                  className="mt-1 size-4 shrink-0 accent-sky-800"
                />
                <span className="min-w-0 break-words">
                  {u.email}
                  <span className="text-muted-foreground mt-1 block text-xs">
                    {roles[u.role]}
                    {!u.active && ' · toegang geblokkeerd'}
                    {!u.has_signed_in && ' · nog niet aangemeld'}
                  </span>
                </span>
              </label>
            ))}
          {!accounts.length && (
            <p className="text-muted-foreground p-4 text-sm">Voeg eerst gebruikers toe.</p>
          )}
        </div>
      </div>
      <Button type="submit" disabled={busy || !name.trim()}>
        {busy && <LoaderCircle className="mr-2 size-4 animate-spin" />}Groep opslaan
      </Button>
    </form>
  )
}

function CollectionEditor({
  value,
  groups,
  busy,
  save
}: {
  value: Collection
  groups: Group[]
  busy: boolean
  save: (body: unknown) => void
}) {
  const [name, setName] = useState(value.name),
    [description, setDescription] = useState(value.description)
  const [visibility, setVisibility] = useState(value.visibility),
    [grants, setGrants] = useState<Grant[]>(value.grants)
  const permission = (group: string, level: string) =>
    setGrants((current) => [
      ...current.filter((g) => g.group_id !== group),
      ...(level ? [{ group_id: group, permission: level as Grant['permission'] }] : [])
    ])
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        save({ name, description, visibility, grants, revision: value.revision })
      }}
      className="space-y-5"
    >
      <label className="block text-sm font-medium">
        Collectienaam
        <input
          required
          maxLength={160}
          value={name}
          onChange={(e) => setName(e.target.value)}
          className={`${input} mt-2`}
        />
      </label>
      <label className="block text-sm font-medium">
        Beschrijving
        <textarea
          maxLength={1000}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          className={`${input} mt-2`}
          rows={2}
        />
      </label>
      <fieldset className="space-y-3 rounded-xl border p-4">
        <legend className="px-1 text-sm font-medium">Wie mag deze collectie raadplegen?</legend>
        <label className="flex items-center gap-3 text-sm">
          <input
            type="radio"
            name="visibility"
            checked={visibility === 'groups'}
            onChange={() => setVisibility('groups')}
          />
          Alleen geselecteerde groepen
        </label>
        <label className="flex items-center gap-3 text-sm">
          <input
            type="radio"
            name="visibility"
            checked={visibility === 'organisation'}
            onChange={() => setVisibility('organisation')}
          />
          Iedereen binnen de organisatie
        </label>
      </fieldset>
      <div>
        <p className="text-sm font-medium">Rechten per groep</p>
        <p className="text-muted-foreground mt-1 mb-3 text-xs leading-5">
          Lezen omvat vragen stellen, bronnen openen en de kennisgraaf bekijken. Bewerken omvat ook
          documenten toevoegen en verwerking opnieuw starten.
        </p>
        <div className="max-h-64 space-y-3 overflow-auto">
          {groups.map((group) => (
            <label
              key={group.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-sm"
            >
              <span>
                {group.name}
                {!group.active && (
                  <span className="text-muted-foreground ml-2 text-xs">inactief</span>
                )}
              </span>
              <select
                aria-label={`Rechten voor ${group.name}`}
                className="bg-background rounded-lg border px-2 py-2 text-xs"
                value={grants.find((g) => g.group_id === group.id)?.permission || ''}
                onChange={(e) => permission(group.id, e.target.value)}
              >
                <option value="">
                  {visibility === 'organisation' ? 'Algemene leestoegang' : 'Geen toegang'}
                </option>
                <option value="read">Lezen</option>
                <option value="edit">Lezen en bewerken</option>
              </select>
            </label>
          ))}
          {!groups.length && (
            <p className="bg-muted rounded-lg p-3 text-sm">
              Maak eerst een groep, of kies toegang voor de hele organisatie.
            </p>
          )}
        </div>
      </div>
      <p className="text-muted-foreground text-xs leading-5">
        Administrators houden toegang. De maker behoudt toegang zolang die kennisbeheerder is.
        {value.manager_email && ` Maker: ${value.manager_email}.`}
        {visibility === 'groups' &&
          !grants.length &&
          ' Zonder groepsrechten is de collectie alleen voor deze beheerders beschikbaar.'}
      </p>
      <Button type="submit" disabled={busy || !name.trim()}>
        {busy && <LoaderCircle className="mr-2 size-4 animate-spin" />}Collectierechten opslaan
      </Button>
    </form>
  )
}

function AuditState({ value, groups }: { value: Record<string, unknown> | null; groups: Group[] }) {
  if (!value) return <p className="text-muted-foreground text-xs">Bestond nog niet</p>
  return (
    <dl className="space-y-1 text-xs leading-5">
      {typeof value.email === 'string' && (
        <div>
          <dt className="text-muted-foreground inline">Gebruiker: </dt>
          <dd className="inline">{value.email}</dd>
        </div>
      )}
      {typeof value.name === 'string' && (
        <div>
          <dt className="text-muted-foreground inline">Naam: </dt>
          <dd className="inline">{value.name}</dd>
        </div>
      )}
      {typeof value.role === 'string' && (
        <div>
          <dt className="text-muted-foreground inline">Rol: </dt>
          <dd className="inline">{roles[value.role as Role]}</dd>
        </div>
      )}
      {typeof value.active === 'boolean' && (
        <div>
          <dt className="text-muted-foreground inline">Toegang: </dt>
          <dd className="inline">{value.active ? 'Actief' : 'Inactief'}</dd>
        </div>
      )}
      {typeof value.visibility === 'string' && (
        <div>
          <dt className="text-muted-foreground inline">Doelgroep: </dt>
          <dd className="inline">
            {value.visibility === 'organisation' ? 'Hele organisatie' : 'Geselecteerde groepen'}
          </dd>
        </div>
      )}
      {Array.isArray(value.emails) && (
        <div>
          <dt className="text-muted-foreground inline">Leden: </dt>
          <dd className="inline break-words">{value.emails.join(', ') || 'Geen'}</dd>
        </div>
      )}
      {Array.isArray(value.grants) && (
        <div>
          <dt className="text-muted-foreground inline">Groepsrechten: </dt>
          <dd className="inline">
            {(value.grants as Grant[])
              .map(
                (g) =>
                  `${groups.find((group) => group.id === g.group_id)?.name || 'Groep'}: ${g.permission === 'edit' ? 'bewerken' : 'lezen'}`
              )
              .join('; ') || 'Geen'}
          </dd>
        </div>
      )}
    </dl>
  )
}

export default function Administration({ onChanged }: { onChanged: () => Promise<void> }) {
  const [state, setState] = useState<State | null>(null),
    [tab, setTab] = useState<Tab>('users')
  const [editor, setEditor] = useState<Editor | null>(null),
    [search, setSearch] = useState('')
  const [error, setError] = useState(''),
    [notice, setNotice] = useState(''),
    [busy, setBusy] = useState(false)
  const load = useCallback(async () => {
    try {
      setState(await api<State>('/api/admin'))
    } catch (e) {
      if (e instanceof ApiError && [401, 403].includes(e.status)) setState(null)
      throw e
    }
  }, [])
  useEffect(() => {
    let mounted = true
    api<State>('/api/admin')
      .then((s) => {
        if (mounted) setState(s)
      })
      .catch((e) => {
        if (mounted) setError(errorText(e))
      })
    return () => {
      mounted = false
    }
  }, [])
  const change = async (body: unknown) => {
    if (!editor) return
    setBusy(true)
    setError('')
    setNotice('')
    const endpoint =
      editor.type === 'user'
        ? '/api/admin/accounts'
        : editor.type === 'group'
          ? `/api/admin/groups${editor.value ? '/' + editor.value.id : ''}`
          : '/api/admin/collections/' + editor.value.id
    try {
      await api(endpoint, {
        method: editor.type === 'group' && !editor.value ? 'POST' : 'PUT',
        body: JSON.stringify(body)
      })
      setEditor(null)
      setNotice('De wijziging is opgeslagen.')
      await onChanged()
      await load()
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  const switchTab = (next: Tab) => {
    setTab(next)
    setSearch('')
    setError('')
    setNotice('')
  }
  const query = search.toLocaleLowerCase()
  return (
    <div className="mx-auto w-full max-w-5xl px-5 py-8 md:px-10">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold tracking-wider text-sky-800 uppercase">
            Organisatiebeheer
          </p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight">Beheer & toegang</h1>
          <p className="text-muted-foreground mt-3 max-w-xl text-sm leading-6">
            Bepaal wie organisatiekennis mag gebruiken en beheren. Persoonlijke collecties blijven
            van hun eigenaar.
          </p>
        </div>
        <Button
          variant="outline"
          size="icon"
          aria-label="Beheeroverzicht vernieuwen"
          disabled={busy}
          onClick={() => {
            setError('')
            void load().catch((e) => setError(errorText(e)))
          }}
        >
          <RefreshCw className="size-4" />
        </Button>
      </div>
      {state && (
        <div className="mt-7 grid grid-cols-3 gap-3">
          {[
            [state.accounts.filter((u) => u.active).length, 'actieve gebruikers'],
            [state.groups.filter((g) => g.active).length, 'actieve groepen'],
            [state.collections.length, 'organisatiecollecties']
          ].map(([count, label]) => (
            <div key={label} className="rounded-xl border bg-slate-50/60 p-4 dark:bg-slate-900">
              <p className="text-2xl font-semibold">{count}</p>
              <p className="text-muted-foreground mt-1 text-xs">{label}</p>
            </div>
          ))}
        </div>
      )}
      <div
        role="tablist"
        aria-label="Beheeronderdelen"
        className="mt-7 flex gap-1 overflow-x-auto border-b"
      >
        {tabs.map(({ id, title, Icon }, index) => (
          <button
            key={id}
            id={`admin-tab-${id}`}
            role="tab"
            aria-selected={tab === id}
            aria-controls="admin-panel"
            tabIndex={tab === id ? 0 : -1}
            onClick={() => switchTab(id)}
            onKeyDown={(e) => {
              if (['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(e.key)) {
                e.preventDefault()
                const next =
                  e.key === 'Home'
                    ? 0
                    : e.key === 'End'
                      ? tabs.length - 1
                      : (index + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length
                switchTab(tabs[next].id)
                document.getElementById(`admin-tab-${tabs[next].id}`)?.focus()
              }
            }}
            className={`flex shrink-0 items-center gap-2 border-b-2 px-3 py-3 text-sm ${tab === id ? 'border-sky-800 font-semibold text-sky-900 dark:text-sky-200' : 'text-muted-foreground border-transparent'}`}
          >
            <Icon className="size-4" />
            {title}
          </button>
        ))}
      </div>
      {notice && (
        <p
          role="status"
          className="mt-4 flex items-center gap-2 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800"
        >
          <Check className="size-4" />
          {notice}
        </p>
      )}
      {error && !editor && (
        <p role="alert" className="mt-4 rounded-lg bg-red-50 p-3 text-sm text-red-800">
          {error}
        </p>
      )}
      {!state ? (
        <p className="text-muted-foreground mt-8 text-sm">
          {error ? 'Het beheeroverzicht is niet beschikbaar.' : 'Beheeroverzicht laden…'}
        </p>
      ) : (
        <section
          id="admin-panel"
          role="tabpanel"
          aria-labelledby={`admin-tab-${tab}`}
          className="mt-5"
        >
          {tab !== 'audit' && (
            <div className="mb-5 flex flex-wrap gap-3">
              <div className="relative min-w-48 flex-1">
                <Search className="text-muted-foreground absolute top-3 left-3 size-4" />
                <input
                  aria-label="Zoeken in beheeroverzicht"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  className={`${input} pl-10`}
                  placeholder={
                    tab === 'users'
                      ? 'Zoek een gebruiker'
                      : tab === 'groups'
                        ? 'Zoek een groep'
                        : 'Zoek een collectie'
                  }
                />
              </div>
              {tab !== 'collections' && (
                <Button
                  onClick={() => {
                    setError('')
                    setEditor(tab === 'users' ? { type: 'user' } : { type: 'group' })
                  }}
                >
                  <Plus className="mr-2 size-4" />
                  {tab === 'users' ? 'Gebruiker toevoegen' : 'Groep maken'}
                </Button>
              )}
            </div>
          )}
          {tab === 'users' && (
            <div className="overflow-hidden rounded-xl border">
              {state.accounts
                .filter((u) => u.email.includes(query))
                .map((u) => (
                  <div
                    key={u.email}
                    className="flex flex-wrap items-center justify-between gap-3 border-b p-4 last:border-0"
                  >
                    <div className="min-w-0">
                      <p className="text-sm font-medium break-words">{u.email}</p>
                      <p className="text-muted-foreground mt-1 text-xs">
                        {roles[u.role]} · {u.active ? 'Actief' : 'Geblokkeerd'}
                        {!u.has_signed_in && ' · nog niet aangemeld'}
                      </p>
                    </div>
                    <Button
                      variant="outline"
                      size="sm"
                      aria-label={`Rechten voor ${u.email} wijzigen`}
                      onClick={() => {
                        setError('')
                        setEditor({ type: 'user', value: u })
                      }}
                    >
                      Rechten wijzigen
                    </Button>
                  </div>
                ))}
            </div>
          )}
          {tab === 'groups' && (
            <div className="space-y-3">
              {state.groups
                .filter((g) => g.name.toLowerCase().includes(query))
                .map((g) => (
                  <div
                    key={g.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-xl border p-4"
                  >
                    <div>
                      <p className="font-medium">{g.name}</p>
                      <p className="text-muted-foreground mt-1 text-xs">
                        {g.emails.length} leden · {g.active ? 'Actief' : 'Inactief'}
                      </p>
                    </div>
                    <Button
                      variant="outline"
                      size="sm"
                      aria-label={`Groep ${g.name} wijzigen`}
                      onClick={() => {
                        setError('')
                        setEditor({ type: 'group', value: g })
                      }}
                    >
                      Groep wijzigen
                    </Button>
                  </div>
                ))}
              {!state.groups.length && (
                <p className="text-muted-foreground rounded-xl border border-dashed p-6 text-sm">
                  Maak bijvoorbeeld een groep per onderzoeksteam. Daarna wijs je bij
                  Collectierechten de beschikbare kennis toe.
                </p>
              )}
            </div>
          )}
          {tab === 'collections' && (
            <div className="space-y-3">
              {state.collections
                .filter((c) => c.name.toLowerCase().includes(query))
                .map((c) => (
                  <div key={c.id} className="rounded-xl border p-5">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <h2 className="font-semibold">{c.name}</h2>
                        <p className="text-muted-foreground mt-2 text-xs">
                          {c.document_count} publicaties ·{' '}
                          {c.visibility === 'organisation'
                            ? 'Hele organisatie kan lezen'
                            : c.grants.length
                              ? 'Alleen geselecteerde groepen en beheerders'
                              : 'Alleen beheerders'}
                        </p>
                      </div>
                      <Button
                        variant="outline"
                        size="sm"
                        aria-label={`Toegang tot ${c.name} instellen`}
                        onClick={() => {
                          setError('')
                          setEditor({ type: 'collection', value: c })
                        }}
                      >
                        Toegang instellen
                      </Button>
                    </div>
                    {c.grants.length > 0 && (
                      <div className="mt-4 flex flex-wrap gap-2">
                        {c.grants.map((g) => (
                          <span
                            key={g.group_id}
                            className="rounded-full bg-sky-50 px-3 py-1 text-xs text-sky-900"
                          >
                            {state.groups.find((group) => group.id === g.group_id)?.name || 'Groep'}{' '}
                            · {g.permission === 'edit' ? 'bewerken' : 'lezen'}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
            </div>
          )}
          {tab === 'audit' && (
            <div className="space-y-3">
              <p className="text-muted-foreground mb-4 text-xs">
                De laatste 100 wijzigingen, inclusief wijzigingen via de server-CLI. Er staan geen
                API-sleutels of privégesprekken in dit logboek.
              </p>
              {state.events.map((event) => (
                <details key={event.id} className="rounded-xl border p-4">
                  <summary className="cursor-pointer text-sm">
                    <span className="font-medium">
                      {(
                        {
                          'account.create': 'Gebruiker toegevoegd',
                          'account.update': 'Gebruikersrechten gewijzigd',
                          'group.create': 'Groep gemaakt',
                          'group.update': 'Groep gewijzigd',
                          'collection.create': 'Collectie gemaakt',
                          'collection.access': 'Collectierechten gewijzigd'
                        } as Record<string, string>
                      )[event.action] || event.action}
                    </span>
                    <span className="text-muted-foreground mt-1 block text-xs">
                      {event.actor} ·{' '}
                      {new Date(event.created_at).toLocaleString('nl-NL', {
                        timeZone: 'Europe/Amsterdam'
                      })}{' '}
                      · {event.origin === 'cli' ? 'server-CLI' : 'beheerdashboard'}
                    </span>
                  </summary>
                  <div className="mt-4 grid gap-4 sm:grid-cols-2">
                    <div>
                      <p className="mb-2 text-xs font-semibold">Voor</p>
                      <AuditState value={event.before_state} groups={state.groups} />
                    </div>
                    <div>
                      <p className="mb-2 text-xs font-semibold">Na</p>
                      <AuditState value={event.after_state} groups={state.groups} />
                    </div>
                  </div>
                </details>
              ))}
              {!state.events.length && (
                <p className="text-muted-foreground rounded-xl border border-dashed p-6 text-sm">
                  Er zijn nog geen beheerwijzigingen vastgelegd.
                </p>
              )}
            </div>
          )}
        </section>
      )}
      {editor && state && (
        <Modal
          title={
            editor.type === 'user'
              ? editor.value
                ? 'Gebruikersrechten wijzigen'
                : 'Gebruiker toevoegen'
              : editor.type === 'group'
                ? editor.value
                  ? 'Groep wijzigen'
                  : 'Groep maken'
                : 'Collectierechten instellen'
          }
          onClose={() => {
            if (!busy) {
              setEditor(null)
              setError('')
            }
          }}
        >
          {error && (
            <p role="alert" className="mb-4 rounded-lg bg-red-50 p-3 text-sm text-red-800">
              {error}
            </p>
          )}
          {editor.type === 'user' ? (
            <UserEditor value={editor.value} busy={busy} save={(body) => void change(body)} />
          ) : editor.type === 'group' ? (
            <GroupEditor
              value={editor.value}
              accounts={state.accounts}
              busy={busy}
              save={(body) => void change(body)}
            />
          ) : (
            <CollectionEditor
              value={editor.value}
              groups={state.groups}
              busy={busy}
              save={(body) => void change(body)}
            />
          )}
        </Modal>
      )}
    </div>
  )
}
