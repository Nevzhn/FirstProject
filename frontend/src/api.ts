export type Row = {
  id: string
  original_filename: string
  created_at: string
  duration_seconds: number | null
  status: string
  workflow_status: string
  processing_stage: string
  processed_frames: number
  total_frames: number
  requires_your_response: boolean
  progress: { total: number; resolved: number; processing: number } | null
}
export type Inspection = Row & {
  error: string | null
  documentation_profile: string | null
  transcription: { text: string; segments: { text: string; start_seconds: number }[] } | null
  event_observations:
    | { statement: string; status: string; reason: string; start_seconds: number }[]
    | null
  visual_observations: { requested_timestamp_seconds: number; description: string }[] | null
}
export type Recording = {
  id: string
  original_filename: string
  kind: string
  status: string
  duration_seconds: number | null
  error: string | null
}
export type Question = {
  frame_checks: { seconds: number; status: 'visible' | 'not_visible' | 'uncertain' }[]
  id: string
  task_number: number
  question: string
  reason: string | null
  attempt: number
  expected_response: string | null
  answer_url: string | null
  choices: { value: string; label: string }[]
  latest_material_id: string | null
}
export type Summary = {
  next_action: Question | null
  report: {
    outcome: string
    findings: string[]
    highlights: { seconds: number; text: string }[]
    next_step: string | null
  }
  progress: NonNullable<Row['progress']>
  message: string
  incomplete: boolean
  workflow_status: string
  questions: Question[]
  tasks: {
    number: number
    action: string
    reason: string
    status: string
    source: string
    resolved: boolean
    text_answer: { comment: string } | null
    confirmation: { comment: string } | null
    time_ranges: { start_seconds: number }[]
  }[]
}
export type Hit = { chunk: { section_id: string; title: string; text: string }; score: number }
export const profile = 'DEMO-HINGE-01@1.0'
function errorText(code: number, body?: { detail?: unknown }) {
  if (typeof body?.detail === 'string') return body.detail
  if (code === 413) return 'Файл превышает лимит загрузки.'
  if (code === 404) return 'Запись не найдена.'
  if (code === 422) return 'Проверьте заполненные поля.'
  return code ? 'Ошибка сервера (' + code + '). Попробуйте ещё раз.' : 'Нет соединения с сервером.'
}
export async function api<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch('/api' + url, options).catch(() => {
    throw Error(errorText(0))
  })
  if (!res.ok) throw Error(errorText(res.status, await res.json().catch(() => null)))
  return res.json()
}
export async function list(signal: AbortSignal) {
  const rows = new Map<string, Row>()
  for (let offset = 0; ; offset += 100) {
    const page = await api<Row[]>('/inspections?limit=100&offset=' + offset, { signal })
    page.forEach((i) => rows.set(i.id, i))
    if (page.length < 100) return [...rows.values()]
  }
}
export function submit<T>(url: string, form: FormData, progress: (n: number) => void) {
  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', '/api' + url)
    xhr.responseType = 'json'
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) progress(Math.round((100 * e.loaded) / e.total))
    }
    xhr.onload = () =>
      xhr.status >= 200 && xhr.status < 300
        ? resolve(xhr.response)
        : reject(Error(errorText(xhr.status, xhr.response)))
    xhr.onerror = () => reject(Error(errorText(0)))
    xhr.send(form)
  })
}
export const stages: Record<string, string> = {
  queued: 'В очереди',
  extracting_media: 'Подготовка записи',
  transcribing: 'Распознавание речи',
  selecting_frames: 'Выбор кадров',
  analyzing_frames: 'Анализ кадров',
  retrieving_documents: 'Поиск требований',
  generating_checklist: 'Создание чек-листа',
  completed: 'Обработано',
  failed: 'Ошибка',
}
export const statuses: Record<string, string> = {
  processing: 'В обработке',
  waiting_for_user: 'Ждёт ответа',
  analyzing_response: 'Анализ ответа',
  needs_review: 'Ручная проверка',
  resolved: 'Завершено',
  failed: 'Ошибка',
  no_checklist: 'Без чек-листа',
}
export function stage(r: Row) {
  return (
    (stages[r.processing_stage] || 'Обработка') +
    (r.processing_stage === 'analyzing_frames'
      ? ' · ' + r.processed_frames + ' / ' + r.total_frames
      : '')
  )
}
export function clock(n: number | null) {
  if (n == null) return '—'
  return [Math.floor(n / 60), Math.floor(n % 60)].map((v) => String(v).padStart(2, '0')).join(':')
}
export function date(s: string) {
  return new Date(s)
    .toLocaleString('ru-RU', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
    .replace(' г.', '')
}
