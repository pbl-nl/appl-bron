import type { ChatPatch, PersonalChat } from '@/api/demo'
import { DemoApiError, patchChat, saveChatMessages } from '@/api/demo'
import type { MessageWithError } from './ChatMessage'

type SaveOperation = { patch: ChatPatch } | { messages: MessageWithError[] }
type StorageApi = { patch: typeof patchChat; messages: typeof saveChatMessages }

// One writer per open chat. Revision conflicts are never retried with a newer revision.
export class ChatSaveController {
  pending: SaveOperation | null = null
  busy = false
  error = ''
  conflict = false
  private disposed = false
  constructor(
    public chat: PersonalChat,
    private changed: () => void,
    private api: StorageApi = { patch: patchChat, messages: saveChatMessages }
  ) {}

  get blocked() { return this.busy || this.pending !== null }
  async write(operation: SaveOperation) {
    if (this.disposed || this.blocked) throw new Error('Rond eerst de vorige opslag af.')
    this.pending = operation
    if ('patch' in operation) this.chat = { ...this.chat, ...operation.patch }
    return this.perform()
  }
  async retry() {
    if (this.conflict) throw new Error('Laad eerst de versie uit het andere venster.')
    if (!this.pending || this.busy || this.disposed) return
    return this.perform()
  }
  clear() {
    this.disposed = true
    this.pending = null
    this.chat = { ...this.chat, messages: [], title: '', document_ids: null }
    this.changed = () => {}
  }
  private async perform() {
    const operation = this.pending!
    const { id, revision } = this.chat
    this.busy = true
    this.error = ''
    this.changed()
    try {
      const chat = 'patch' in operation
        ? await this.api.patch(id, revision, operation.patch)
        : await this.api.messages(id, revision, operation.messages)
      if (this.disposed) throw new Error('De sessie is afgesloten.')
      this.chat = chat
      this.pending = null
      this.conflict = false
    } catch (error) {
      if (!this.disposed) {
        this.error = error instanceof Error ? error.message : 'Opslaan is niet gelukt.'
        this.conflict = error instanceof DemoApiError && error.status === 409
      }
      throw error
    } finally {
      this.busy = false
      if (!this.disposed) this.changed()
    }
  }
}

export function upsertChat(chats: PersonalChatSummary[], chat: PersonalChatSummary) {
  return [chat, ...chats.filter(item => item.id !== chat.id)]
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
}
type PersonalChatSummary = Omit<PersonalChat, 'messages'>
