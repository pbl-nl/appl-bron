import { expect, test } from 'bun:test'
import { CollectionRequestScope } from './requestScope'

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((done) => { resolve = done })
  return { promise, resolve }
}

test('late upload refresh from A cannot replace B documents or upload results', async () => {
  const scope = new CollectionRequestScope()
  scope.permissions(['a', 'b'])
  scope.select('a')
  const upload = scope.capture('a')
  const response = deferred<string[]>()
  let documents = ['B document']
  const pending = scope.read(upload, () => response.promise, (value) => { documents = value })
  scope.select('b')
  response.resolve(['A private document'])
  await pending
  expect(documents).toEqual(['B document'])
  expect(scope.accepts(upload)).toBe(false)
})

test('A to B to A navigation still rejects the first A response', async () => {
  const scope = new CollectionRequestScope()
  scope.permissions(['a', 'b'])
  scope.select('a')
  const old = scope.capture('a')
  scope.select('b')
  scope.select('a')
  expect(scope.accepts(old)).toBe(false)
  expect(scope.accepts(scope.capture('a'))).toBe(true)
})

test('permission loss and later restoration invalidate an outstanding response', async () => {
  const scope = new CollectionRequestScope()
  scope.permissions(['a'])
  scope.select('a')
  const response = deferred<string[]>()
  let documents: string[] = []
  const pending = scope.read(scope.capture('a'), () => response.promise, (value) => { documents = value })
  scope.permissions([])
  scope.permissions(['a'])
  response.resolve(['Revoked document'])
  await pending
  expect(documents).toEqual([])
})

test('an older poll cannot overwrite the newer post-upload document list', async () => {
  const scope = new CollectionRequestScope()
  scope.permissions(['a'])
  scope.select('a')
  const old = deferred<string[]>()
  let documents: string[] = []
  const pending = scope.read(scope.capture('a'), () => old.promise, (value) => { documents = value })
  await scope.read(scope.capture('a'), async () => ['New upload'], (value) => { documents = value })
  old.resolve([])
  await pending
  expect(documents).toEqual(['New upload'])
})
