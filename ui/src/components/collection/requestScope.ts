export type CollectionRequest = { collectionId: string; generation: number }

/** Keep delayed collection responses out of a different or revoked panel. */
export class CollectionRequestScope {
  private selected: string | null = null
  private generation = 0
  private reads = 0
  private readable = new Set<string>()

  select(collectionId: string | null) {
    if (collectionId !== this.selected) this.generation += 1
    this.selected = collectionId
  }

  permissions(collectionIds: string[]) {
    const next = new Set(collectionIds)
    if (this.selected && this.readable.has(this.selected) && !next.has(this.selected)) this.generation += 1
    this.readable = next
  }

  capture(collectionId: string): CollectionRequest {
    return { collectionId, generation: this.generation }
  }

  accepts(request: CollectionRequest) {
    return this.selected === request.collectionId && this.generation === request.generation
      && this.readable.has(request.collectionId)
  }

  async read<T>(request: CollectionRequest, fetchValue: () => Promise<T>, apply: (value: T) => void) {
    const sequence = ++this.reads
    const value = await fetchValue()
    if (sequence === this.reads && this.accepts(request)) apply(value)
  }
}
