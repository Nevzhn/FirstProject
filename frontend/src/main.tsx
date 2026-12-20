import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import {
  Archive,
  ArrowDownWideNarrow,
  ArrowUpWideNarrow,
  BookOpen,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  FileVideo,
  Layers3,
  LoaderCircle,
  MessageSquareText,
  Plus,
  RefreshCw,
  Search,
  X,
} from 'lucide-react'
import '@fontsource-variable/manrope'
import './style.css'
import { api, list, date, clock, type Row, stage, type Hit } from './api'
import { Detail, Status } from './detail'
import { Upload } from './forms'

const cache = new QueryClient({ defaultOptions: { queries: { retry: 1, staleTime: 2000 } } })
function Manual() {
  const [text, set] = useState(''),
    [query, search] = useState('')
  const result = useQuery({
    queryKey: ['manual', query],
    enabled: !!query,
    queryFn: () =>
      api<Hit[]>('/documentation/search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query, model_id: 'DEMO-HINGE-01', document_version: '1.0', limit: 5 }),
      }),
  })
  return (
    <div className="manual stack">
      <h1>Поиск по регламенту</h1>
      <p>DEMO-HINGE-01 · Версия 1.0 · Учебный шарнирный макет</p>
      <form
        className="searchform"
        onSubmit={(e) => {
          e.preventDefault()
          if (text.trim() === query) result.refetch()
          else search(text.trim())
        }}
      >
        <input
          aria-label="Запрос"
          value={text}
          required
          maxLength={2000}
          onChange={(e) => set(e.target.value)}
          placeholder="Что проверить при люфте соединения?"
        />
        <button className="primary" disabled={!text.trim() || result.isFetching}>
          <Search />
          Найти
        </button>
      </form>
      {!query && (
        <div className="times">
          {['Проверка крепления', 'Люфт соединения', 'Щелчок при движении'].map((t) => (
            <button
              key={t}
              onClick={() => {
                set(t)
                search(t)
              }}
            >
              {t}
            </button>
          ))}
        </div>
      )}
      {result.isFetching && <p>Поиск по документации…</p>}
      {result.error && <div role="alert">{result.error.message}</div>}
      {result.data?.length === 0 && <p>Подходящих разделов нет.</p>}
      {result.data?.map(({ chunk: c }) => (
        <section className="panel stack" key={c.section_id}>
          <b>{c.section_id}</b>
          <h2>{c.title}</h2>
          <div className="prose">{c.text}</div>
        </section>
      ))}
      <small>
        Регламент вымышленный. Для проверки реальных изделий используйте утверждённую документацию.
      </small>
    </div>
  )
}
const filters = [
  { label: 'Все испытания', icon: Layers3, matches: (_: Row) => true },
  {
    label: 'В обработке',
    icon: LoaderCircle,
    matches: (r: Row) => r.workflow_status === 'processing' || !!r.progress?.processing,
  },
  { label: 'Требуют ответа', icon: MessageSquareText, matches: (r: Row) => r.requires_your_response },
  { label: 'Завершены', icon: CheckCircle2, matches: (r: Row) => r.workflow_status === 'resolved' },
]
function Journal({ rows, newTest, loading }: { rows: Row[]; newTest: () => void; loading: boolean }) {
  const [filter, pick] = useState(0),
    [search, set] = useState(''),
    [asc, sort] = useState(false),
    [page, move] = useState(0)
  const filtered = rows.filter(
    (r) =>
      filters[filter].matches(r) &&
      (r.original_filename + ' ' + r.id).toLowerCase().includes(search.trim().toLowerCase()),
  )
  if (asc) filtered.reverse()
  const size = 10,
    pages = Math.ceil(filtered.length / size),
    current = Math.min(page, Math.max(0, pages - 1))
  const visible = filtered.slice(current * size, (current + 1) * size)
  return (
    <>
      <section className="hero">
        <div>
          <h1>Испытания</h1>
          <p>Анализ записей и контроль проверок</p>
        </div>
        <button onClick={newTest}>
          <Plus />
          Новое испытание
        </button>
      </section>
      <div className="stats">
        {filters.map(({ label, icon: Icon, matches }, i) => (
          <button
            key={label}
            aria-pressed={i === filter}
            onClick={() => {
              pick(i)
              move(0)
            }}
          >
            <span className="statIcon">
              <Icon />
            </span>
            <span>
              {label}
              <strong>{loading ? '—' : rows.filter(matches).length}</strong>
            </span>
          </button>
        ))}
      </div>
      <section className="panel journal">
        <div className="between toolbar">
          <h2>Журнал испытаний</h2>
          <div className="tools">
            <label className="search">
              <Search />
              <input
                placeholder="Имя или ID"
                aria-label="Поиск по имени или ID"
                value={search}
                onChange={(e) => {
                  set(e.target.value)
                  move(0)
                }}
              />
              {search && (
                <button className="icon" aria-label="Очистить" onClick={() => set('')}>
                  <X />
                </button>
              )}
            </label>
            <button
              onClick={() => {
                sort(!asc)
                move(0)
              }}
            >
              {asc ? <ArrowUpWideNarrow /> : <ArrowDownWideNarrow />}
              {asc ? 'Сначала старые' : 'Сначала новые'}
            </button>
          </div>
        </div>
        {visible.length > 0 ? (
          <>
            <div className="grid head">
              <span>Запись</span>
              <span>Дата загрузки</span>
              <span>Длительность</span>
              <span>Статус</span>
              <span>Задания</span>
              <span />
            </div>
            {visible.map((r) => (
              <a href={'#/inspections/' + r.id} className="grid row" key={r.id}>
                <div className="name">
                  <span className="fileicon">
                    <FileVideo />
                  </span>
                  <div>
                    <strong>{r.original_filename}</strong>
                    <small>#{r.id.slice(0, 8)}</small>
                  </div>
                </div>
                <span className="date">{date(r.created_at)}</span>
                <span className="duration">{clock(r.duration_seconds)}</span>
                <div className="status">
                  <Status value={r.workflow_status} />
                  {r.status !== 'completed' && r.status !== 'failed' && <small>{stage(r)}</small>}
                </div>
                <div className="count">
                  {r.progress?.total ? (
                    <>
                      <progress value={r.progress.resolved} max={r.progress.total} />
                      {r.progress.resolved} / {r.progress.total}
                    </>
                  ) : (
                    '—'
                  )}
                </div>
                <ChevronRight />
              </a>
            ))}
            <footer className="between">
              <small>
                {current * size + 1}–{current * size + visible.length} из {filtered.length}
              </small>
              <div className="tools">
                <button
                  className="icon"
                  aria-label="Назад"
                  disabled={!current}
                  onClick={() => move(current - 1)}
                >
                  <ChevronLeft />
                </button>
                <small>
                  {current + 1} / {pages}
                </small>
                <button
                  className="icon"
                  aria-label="Далее"
                  disabled={current >= pages - 1}
                  onClick={() => move(current + 1)}
                >
                  <ChevronRight />
                </button>
              </div>
            </footer>
          </>
        ) : (
          <div className="empty">
            <Archive />
            <h2>
              {loading
                ? 'Загружаем испытания…'
                : rows.length
                  ? 'Совпадений нет'
                  : 'Здесь появятся испытания'}
            </h2>
            {!loading &&
              (rows.length ? (
                <button
                  onClick={() => {
                    set('')
                    pick(0)
                    move(0)
                  }}
                >
                  Сбросить фильтры
                </button>
              ) : (
                <>
                  <small>Добавьте первую запись для анализа и формирования чек-листа.</small>
                  <button onClick={newTest}>
                    <Plus />
                    Загрузить запись
                  </button>
                </>
              ))}
          </div>
        )}
      </section>
    </>
  )
}

function App() {
  const [route, go] = useState(location.hash),
    [show, toggle] = useState(false)
  useEffect(() => {
    const onChange = () => {
      go(location.hash)
      scrollTo(0, 0)
    }
    addEventListener('hashchange', onChange)
    return () => removeEventListener('hashchange', onChange)
  }, [])
  const manual = route === '#/manual',
    id = route.match(/^#\/inspections\/([\da-f-]{36})$/i)?.[1]
  const result = useQuery({
    queryKey: ['inspections', 'list'],
    queryFn: ({ signal }) => list(signal),
    enabled: !id && !manual,
    refetchInterval: (q) =>
      q.state.data?.some((r) => r.workflow_status === 'processing' || r.progress?.processing)
        ? 3500
        : 30000,
  })
  const refresh = () => cache.invalidateQueries()
  return (
    <>
      <header>
        <div className="wrap">
          <a className="brand" href="#/">
            <img src="/mark.svg" alt="" />
            Контур
          </a>
          <nav>
            <a href="#/" className={!manual ? 'current' : ''}>
              <ClipboardList />
              Испытания
            </a>
            <a href="#/manual" className={manual ? 'current' : ''}>
              <BookOpen />
              Регламент
            </a>
          </nav>
          <div className="tools">
            <span className="mode">
              <i />
              Учебный профиль
            </span>
            <button
              className="icon"
              title="Обновить данные"
              aria-label="Обновить данные"
              onClick={refresh}
            >
              <RefreshCw className={result.isFetching ? 'spin' : ''} />
            </button>
          </div>
        </div>
      </header>
      <main className="wrap">
        {manual ? (
          <Manual />
        ) : id ? (
          <Detail key={id} id={id} />
        ) : (
          <>
            {result.error && (
              <div role="alert">
                {result.error.message} <button onClick={refresh}>Повторить</button>
              </div>
            )}
            {(!result.error || result.data) && (
              <Journal
                rows={result.data || []}
                loading={result.isPending}
                newTest={() => toggle(true)}
              />
            )}
          </>
        )}
      </main>
      {show && <Upload close={() => toggle(false)} />}
    </>
  )
}
createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={cache}>
    <App />
  </QueryClientProvider>,
)
