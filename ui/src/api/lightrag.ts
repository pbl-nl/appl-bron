import axios, { AxiosError } from 'axios'
import i18next from 'i18next'
import { backendBaseUrl } from '@/lib/constants'
import { errorMessage } from '@/lib/utils'
import { INPUT_SECURITY_MESSAGE, isInputSecurityResponse } from '@/lib/inputSecurity'
import { useSettingsStore } from '@/stores/settings'
import { invalidateDemoSession, isDemoMode, isDemoSessionValid } from '@/lib/demoSession'

const transportMessage = (key: string, fallback: string, values: Record<string, string | number> = {}) =>
  i18next.t(`retrieval:transport.${key}`, { defaultValue: fallback, ...values }) || fallback

/**
 * Specifies the retrieval mode:
 * - "naive": Performs a basic search without advanced techniques.
 * - "local": Focuses on context-dependent information.
 * - "global": Utilizes global knowledge.
 * - "hybrid": Combines local and global retrieval methods.
 * - "mix": Integrates knowledge graph and vector retrieval.
 * - "bypass": Bypasses knowledge retrieval and directly uses the LLM.
 */
export type QueryMode = 'naive' | 'local' | 'global' | 'hybrid' | 'mix' | 'bypass'

export type Message = {
  role: 'user' | 'assistant' | 'system'
  content: string
  thinkingContent?: string
  displayContent?: string
  thinkingTime?: number | null
  pathrag?: PathContextInfo
  media?: MediaContextInfo
  source_coverage?: SourceCoverage
  document_ids?: number[] | null
  referenced_document_ids?: number[]
  cited_reference_ids?: (string | number)[]
  corpus_version?: string
  references?: SourceReference[]
  retrieval_plan?: RetrievalPlan
  exploration?: ExplorationInfo
  calculations?: SourceCalculation[]
  context_usage?: ContextUsage
  request_usage?: RequestUsage
  context_audit?: ContextAudit
  progress?: QueryProgress
  run_id?: string
  case_id?: string
  answer_review?: Record<string, unknown>
}

export type Publication = { document_id?: number; title: string; date?: string; type?: string; source_url?: string; local_pdf?: string; filename?: string; pages?: number; queryable?: boolean; status?: string; duplicate_registrations?: number; coverage_note?: string; media_extraction_status?: string }
export type PublicationCatalogue = { publications: Publication[]; counts?: { publications: number; queryable: number; processed_registrations: number; duplicate_registrations: number; pending: number; failed: number; deleted: number }; version?: string }
export type QueryProgress = { stage: string; label: string }
export type SourceCalculation = {
  operation: 'sum' | 'difference' | 'mean'
  result: string
  unit: string
  approximate: boolean
  operands: { label: string; literal: string; unit: string; quote: string; reference_id: string; label_reference_id?: string }[]
  reference_ids: string[]
}
export type ExplorationInfo = {
  related?: { concepts: string[]; sources: SourceReference[] }[]
  omitted_tables?: { evidence_id: string; title: string; labels: string[]; pages: number[]; reason: 'budget' }[]
  uncovered?: string[]
}
export type SourceReference = { id?: string; reference_id?: string | number; evidence_id?: string; title?: string; document_title?: string; text?: string; content?: string; excerpt?: string; url?: string; source_url?: string; pdf_url?: string; viewer_url?: string; document_id?: number; page?: number; pages?: number[]; file_path?: string }
export type RetrievalPlan = { queries?: (string | { query?: string; purpose?: string })[]; subqueries?: string[]; aspects?: string[]; resolved_query?: string; needs?: { quantitative?: boolean; methods?: boolean; comparison?: boolean }; needs_tables?: boolean; needs_methods?: boolean; [key: string]: unknown }
export type ContextUsage = {
  input_tokens: number; history_tokens?: number; question_tokens?: number; evidence_tokens?: number; instruction_tokens?: number
  output_tokens?: number; output_reserve_tokens?: number; request_total_tokens?: number; context_window_tokens: number | null
  estimated: boolean; history_truncated?: boolean; dropped_history_messages?: number; excluded_history_messages?: number
  source_context_pending?: boolean; evidence_budget_tokens?: number
}
export type ContextInfo = { model: string; context_window_tokens: number | null; context_window_source?: string; output_reserve_tokens: number; history_budget_tokens: number }
export type RequestUsage = {
  input_tokens: number; output_tokens: number; llm_call_count: number
  embedding_input_tokens_estimate?: number | null
  recorded_llm_usage_complete: boolean; all_tokens_measured: boolean
  cost?: number | null; currency?: string | null; price_date?: string | null
  calls?: { stage: string; input_tokens?: number | null; output_tokens?: number | null; estimated: boolean }[]
  request_ledger?: { limit_tokens: number; charged_or_reserved_tokens: number; stop_reason?: string; estimate_overrun?: boolean } | null
}
export type ContextAudit = {
  strategy?: string
  temporal?: { mode: string; cutoff?: string | null; needs_clarification?: boolean }
  repair?: { rounds: number; queries: string[]; stop_reason: string }
  coverage?: { aspect: string; status: string; evidence_ids: string[] }[]
}
export type QueryMetadata = Pick<Message, 'document_ids' | 'referenced_document_ids' | 'cited_reference_ids' | 'corpus_version' | 'references' | 'retrieval_plan' | 'exploration' | 'calculations' | 'context_usage' | 'request_usage' | 'context_audit' | 'run_id'>

export type SourceCoverage = {
  requested: { title: string; pdf_url: string }[]
  missing: { title: string; pdf_url: string }[]
}

export type MediaContextInfo = {
  method: 'none' | 'layout' | 'structured' | 'verified'
  objects: { id: string; title: string; labels: string[]; pages: number[]; pdf_url: string }[]
}

export type PathContextInfo = {
  paths: { nodes: string[] }[]
  added_chunks: { chunk_id: string }[]
  fallback?: string
}

export type QueryRequest = {
  collection_id?: string
  chat_id?: string
  query: string
  document_ids?: number[] | null
  retrieval_strategy?: 'legacy' | 'fused' | 'decomposed' | 'graph' | 'reranked' | 'iterative'
  evidence_budget?: number
  planning_strategy?: 'current' | 'original' | 'complementary' | 'standard'
  intent_policy?: 'current' | 'clarify'
  table_passage_policy?: 'current' | 'compact'
  method_reservation_policy?: 'current' | 'selected-documents-v1'
  temporal_policy?: 'current' | 'research'
  context_strategy?: 'none' | 'metadata' | 'structured' | 'adaptive'
  metadata_route?: 'off' | 'verified-v1'
  query_policy?: 'current' | 'bounded' | 'original_fast'
  query_fusion?: 'current' | 'family'
  context_lexical?: boolean
  context_vector_strategy?: 'none' | 'contextual' | 'hybrid'
  history_policy?: 'current' | 'bounded'
  history_token_budget?: number
  temporal_cutoff?: string | null
  followup_max_queries?: number
  request_token_limit?: number
  retrieval_deadline_ms?: number
  graph_traversal?: 'paths' | 'neighbors' | 'source_seeded'
  graph_max_hops?: number
  /** Add source-backed paths between entities using the existing knowledge graph. */
  use_paths?: boolean
  media_method?: 'none' | 'layout' | 'structured' | 'verified'
  reasoning_effort?: 'low' | 'medium'
  path_settings?: { max_hops: number; max_paths: number; max_seeds: number; alpha: number; threshold: number; budget: number }
  media_budget?: number
  include_references?: boolean
  /** Specifies the retrieval mode. */
  mode: QueryMode
  /** If True, only returns the retrieved context without generating a response. */
  only_need_context?: boolean
  /** If True, only returns the generated prompt without producing a response. */
  only_need_prompt?: boolean
  /** Defines the response format. Examples: 'Multiple Paragraphs', 'Single Paragraph', 'Bullet Points'. */
  response_type?: string
  /** If True, enables streaming output for real-time responses. */
  stream?: boolean
  /** Number of top items to retrieve. Represents entities in 'local' mode and relationships in 'global' mode. */
  top_k?: number
  /** Maximum number of text chunks to retrieve and keep after reranking. */
  chunk_top_k?: number
  /** Maximum number of tokens allocated for entity context in unified token control system. */
  max_entity_tokens?: number
  /** Maximum number of tokens allocated for relationship context in unified token control system. */
  max_relation_tokens?: number
  /** Maximum total tokens budget for the entire query context (entities + relations + chunks + system prompt). */
  max_total_tokens?: number
  /**
   * Stores past conversation history to maintain context.
   * Format: [{"role": "user/assistant", "content": "message"}].
   */
  conversation_history?: Message[]
  /** Number of complete conversation turns (user-assistant pairs) to consider in the response context. */
  history_turns?: number
  /** User-provided prompt for the query. If provided, this will be used instead of the default value from prompt template. */
  user_prompt?: string
  /** Enable reranking for retrieved text chunks. If True but no rerank model is configured, a warning will be issued. Default is True. */
  enable_rerank?: boolean
}

export type QueryResponse = QueryMetadata & {
  response: string
  pathrag?: PathContextInfo
  media?: MediaContextInfo
  source_coverage?: SourceCoverage
}

// Axios instance
const axiosInstance = axios.create({
  baseURL: backendBaseUrl,
  headers: {
    'Content-Type': 'application/json'
  }
})

// Interceptor: add api key and check authentication
axiosInstance.interceptors.request.use((config) => {
  if (isDemoMode()) {
    if (!isDemoSessionValid()) throw new Error(transportMessage('sessionExpired', 'Je sessie is verlopen. Meld je opnieuw aan.'))
    return config
  }
  const apiKey = useSettingsStore.getState().apiKey
  const token = localStorage.getItem('LIGHTRAG-API-TOKEN');

  // Always include token if it exists, regardless of path
  if (token) {
    config.headers['Authorization'] = `Bearer ${token}`
  }
  if (apiKey) {
    config.headers['X-API-Key'] = apiKey
  }
  return config
})

// Interceptor：hanle error
axiosInstance.interceptors.response.use(
  (response) => {
    if (isDemoMode() && typeof response.data === 'string' && response.headers['content-type']?.includes('text/html')) {
      invalidateDemoSession()
      throw new Error(transportMessage('sessionExpired', 'Je sessie is verlopen. Meld je opnieuw aan.'))
    }
    return response
  },
  (error: AxiosError) => {
    if (error.response) {
      if (isInputSecurityResponse(error.response.data)) throw new Error(INPUT_SECURITY_MESSAGE)
      if (isDemoMode() && [401, 403].includes(error.response.status)) {
        invalidateDemoSession()
        return Promise.reject(new Error(transportMessage('sessionDenied', 'Je sessie is verlopen of je hebt geen toegang. Meld je opnieuw aan.')))
      }
      if (error.response?.status === 401) {
        return Promise.reject(new Error('Authentication required'));
      }
      throw new Error(
        `${error.response.status} ${error.response.statusText}\n${JSON.stringify(
          error.response.data
        )}\n${error.config?.url}`
      )
    }
    throw error
  }
)

// Collection query API
export const queryText = async (request: QueryRequest): Promise<QueryResponse> => {
  const response = await axiosInstance.post(collectionEndpoint(request.collection_id, '/pilot/query'), request)
  return response.data
}

const collectionEndpoint = (id: string | undefined, path: string) => id ? `/api/collections/${encodeURIComponent(id)}${path}` : path
export const getPublicationCatalogue = async (collectionId?: string): Promise<PublicationCatalogue> => {
  const data = (await axiosInstance.get(collectionEndpoint(collectionId, '/bibliotheek'))).data
  return Array.isArray(data) ? { publications: data } : data
}
export const getContextInfo = async (): Promise<ContextInfo> => (await axiosInstance.get('/pilot/context-info')).data
export const estimateContext = async (request: QueryRequest, signal?: AbortSignal): Promise<ContextUsage> =>
  (await axiosInstance.post(collectionEndpoint(request.collection_id, '/pilot/context-estimate'), request, { signal })).data.context_usage

export const queryTextStream = async (
  request: QueryRequest,
  onChunk: (chunk: string) => void,
  onError?: (error: string) => void,
  onPaths?: (info: PathContextInfo) => void,
  onMedia?: (info: MediaContextInfo) => void,
  onCoverage?: (info: SourceCoverage) => void,
  onProgress?: (info: QueryProgress) => void,
  onMetadata?: (info: QueryMetadata) => void,
  signal?: AbortSignal
) => {
  if (isDemoMode() && !isDemoSessionValid()) throw new Error(transportMessage('sessionExpired', 'Je sessie is verlopen. Meld je opnieuw aan.'))
  const apiKey = isDemoMode() ? null : useSettingsStore.getState().apiKey;
  const token = isDemoMode() ? null : localStorage.getItem('LIGHTRAG-API-TOKEN');
  const headers: HeadersInit = {
    'Content-Type': 'application/json',
    'Accept': 'application/x-ndjson',
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  if (apiKey) {
    headers['X-API-Key'] = apiKey;
  }

  try {
    const queryEndpoint = collectionEndpoint(request.collection_id, '/pilot/query/stream');
    const response = await fetch(`${backendBaseUrl}${queryEndpoint}`, {
      method: 'POST',
      headers: headers,
      body: JSON.stringify(request),
      signal,
    });

    if (isDemoMode() && ([401, 403].includes(response.status) || response.headers.get('content-type')?.includes('text/html'))) {
      invalidateDemoSession()
      throw new Error(transportMessage('sessionExpired', 'Je sessie is verlopen. Meld je opnieuw aan.'))
    }

    if (!response.ok) {
      // Handle 401 Unauthorized error specifically
      if (response.status === 401) {
        // Create a specific authentication error
        const authError = new Error('Authentication required');
        throw authError;
      }

      // Handle other common HTTP errors with specific messages
      let errorBody = 'Unknown error';
      try {
        errorBody = await response.text(); // Try to get error details from body
      } catch { /* ignore */ }

      let parsedError: unknown
      try { parsedError = JSON.parse(errorBody) } catch { /* Preserve existing handling for non-JSON errors. */ }
      if (isInputSecurityResponse(parsedError)) throw new Error(INPUT_SECURITY_MESSAGE)

      // Format error message similar to axios interceptor for consistency
      const url = `${backendBaseUrl}${queryEndpoint}`;
      throw new Error(
        `${response.status} ${response.statusText}\n${JSON.stringify(
          { error: errorBody }
        )}\n${url}`
      );
    }

    if (!response.body) {
      throw new Error(transportMessage('invalidResponse', 'Het antwoord van de server kon niet worden verwerkt'));
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        break; // Stream finished
      }

      // Decode the chunk and add to buffer
      buffer += decoder.decode(value, { stream: true }); // stream: true handles multi-byte chars split across chunks

      // Process complete lines (NDJSON)
      const lines = buffer.split('\n');
      buffer = lines.pop() || ''; // Keep potentially incomplete line in buffer

      for (const line of lines) {
        if (line.trim()) {
          try {
            const parsed = JSON.parse(line);
            if (parsed.pathrag) onPaths?.(parsed.pathrag);
            if (parsed.media) onMedia?.(parsed.media);
            if (parsed.source_coverage) onCoverage?.(parsed.source_coverage);
            if (parsed.progress) onProgress?.(parsed.progress);
            if (parsed.context_usage || parsed.request_usage || parsed.context_audit || parsed.references || parsed.retrieval_plan || parsed.corpus_version || parsed.document_ids !== undefined) {
              const { response: _response, error: _error, progress: _progress, ...metadata } = parsed;
              onMetadata?.(metadata);
            }
            if (parsed.response) {
              onChunk(parsed.response);
            } else if (parsed.error && onError) {
              onError(parsed.error);
            }
          } catch (error) {
            console.error('Error parsing stream chunk:', line, error);
            if (onError) onError(transportMessage('invalidResponse', 'Het antwoord van de server kon niet worden verwerkt'));
          }
        }
      }
    }

    // Process any remaining data in the buffer after the stream ends
    if (buffer.trim()) {
      try {
        const parsed = JSON.parse(buffer);
        if (parsed.pathrag) onPaths?.(parsed.pathrag);
        if (parsed.media) onMedia?.(parsed.media);
        if (parsed.source_coverage) onCoverage?.(parsed.source_coverage);
        if (parsed.progress) onProgress?.(parsed.progress);
        if (parsed.context_usage || parsed.request_usage || parsed.context_audit || parsed.references || parsed.retrieval_plan || parsed.corpus_version || parsed.document_ids !== undefined) {
          const { response: _response, error: _error, progress: _progress, ...metadata } = parsed;
          onMetadata?.(metadata);
        }
        if (parsed.response) {
          onChunk(parsed.response);
        } else if (parsed.error && onError) {
          onError(parsed.error);
        }
      } catch (error) {
        console.error('Error parsing final chunk:', buffer, error);
        if (onError) onError(transportMessage('invalidFinalResponse', 'Het laatste deel van het antwoord kon niet worden verwerkt'));
      }
    }

  } catch (error) {
    const message = errorMessage(error);

    if (message === INPUT_SECURITY_MESSAGE) {
      onError?.(message)
      return
    }

    // Check if this is an authentication error
    if (message === 'Authentication required') {
      console.error('Authentication required for stream request');
      if (onError) {
        onError(transportMessage('signIn', 'Log in om een vraag te stellen'));
      }
      return; // Exit early, no need for further error handling
    }

    // Check for specific HTTP error status codes in the error message
    const statusCodeMatch = message.match(/^(\d{3})\s/);
    if (statusCodeMatch) {
      const statusCode = parseInt(statusCodeMatch[1], 10);

      // Handle specific status codes with user-friendly messages
      let userMessage = message;

      switch (statusCode) {
      case 403:
        userMessage = transportMessage('forbidden', 'Je hebt geen toegang tot deze bron (403)');
        console.error('Permission denied for stream request:', message);
        break;
      case 404:
        userMessage = transportMessage('notFound', 'De gevraagde bron bestaat niet (404)');
        console.error('Resource not found for stream request:', message);
        break;
      case 429:
        userMessage = transportMessage('rateLimited', 'Er zijn te veel verzoeken. Probeer het later opnieuw (429)');
        console.error('Rate limited for stream request:', message);
        break;
      case 500:
      case 502:
      case 503:
      case 504:
        userMessage = transportMessage('serverError', `De server geeft een fout. Probeer het later opnieuw (${statusCode})`, { status: statusCode });
        console.error('Server error for stream request:', message);
        break;
      default:
        console.error('Stream request failed with status code:', statusCode, message);
      }

      if (onError) {
        onError(userMessage);
      }
      return;
    }

    // Handle network errors (like connection refused, timeout, etc.)
    if (message.includes('NetworkError') ||
        message.includes('Failed to fetch') ||
        message.includes('Network request failed')) {
      console.error('Network error for stream request:', message);
      if (onError) {
        onError(transportMessage('network', 'Geen verbinding met BRON. Controleer of de app actief is.'));
      }
      return;
    }

    // Handle JSON parsing errors during stream processing
    if (message.includes('Error parsing') || message.includes('SyntaxError')) {
      console.error('JSON parsing error in stream:', message);
      if (onError) {
        onError(transportMessage('invalidResponse', 'Het antwoord van de server kon niet worden verwerkt'));
      }
      return;
    }

    // Handle other errors
    console.error('Unhandled stream error:', message);
    if (onError) {
      onError(message);
    } else {
      console.error('No error handler provided for stream error:', message);
    }
  }
};
