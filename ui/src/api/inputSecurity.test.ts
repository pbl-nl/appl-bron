import { expect, spyOn, test } from 'bun:test'
import axios, { AxiosError } from 'axios'
import { setDemoMode } from '@/lib/demoSession'
import { INPUT_SECURITY_MESSAGE } from '@/lib/inputSecurity'

test('both transports show the exact server rejection without status, JSON or URL wrappers', async () => {
  // The client is created at module load. Other UI tests can import it first;
  // isolate this transport fixture so its adapter is installed before creation.
  if (!process.env.BRON_INPUT_SECURITY_CHILD) {
    const child = Bun.spawnSync([process.execPath, 'test', import.meta.path], {
      env: { ...process.env, BRON_INPUT_SECURITY_CHILD: '1' }
    })
    if (child.exitCode !== 0) throw new Error(child.stderr.toString() || child.stdout.toString())
    return
  }
  const originalFetch = globalThis.fetch
  const originalStorage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
    length: 0, getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {}, key: () => null
  } })
  const create = axios.create.bind(axios)
  const factory = spyOn(axios, 'create').mockImplementation((config) => {
    const instance = create(config)
    instance.defaults.adapter = async (request) => {
      throw new AxiosError('Rejected', 'ERR_BAD_REQUEST', request, undefined, {
        status: 422, statusText: 'Unprocessable Entity', data: { detail: INPUT_SECURITY_MESSAGE }, headers: {}, config: request
      })
    }
    return instance
  })
  try {
    const { queryText, queryTextStream } = await import('./lightrag')
    setDemoMode(true)
    globalThis.fetch = (async () => Response.json({ detail: INPUT_SECURITY_MESSAGE }, { status: 422 })) as unknown as typeof fetch
    const request = { query: 'Veilige vraag', mode: 'mix' as const }
    const errors: string[] = []
    const answers: string[] = []
    await queryTextStream(request, (answer) => answers.push(answer), (error) => errors.push(error))
    expect(errors).toEqual([INPUT_SECURITY_MESSAGE])
    expect(answers).toEqual([])
    const error = await queryText(request).catch((value: unknown) => value)
    expect(error).toBeInstanceOf(Error)
    expect((error as Error).message).toBe(INPUT_SECURITY_MESSAGE)
  } finally {
    factory.mockRestore()
    globalThis.fetch = originalFetch
    setDemoMode(false)
    if (originalStorage) Object.defineProperty(globalThis, 'localStorage', originalStorage)
    else Reflect.deleteProperty(globalThis, 'localStorage')
  }
})
