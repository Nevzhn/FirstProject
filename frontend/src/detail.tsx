import { useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, CheckCircle2, Clock3, Download, FileText, Play, Video } from 'lucide-react'
import { api, clock, date, stage, statuses, type Inspection, type Summary, type Recording } from './api'
import { SubmitForm } from './forms'

export function Status({ value }: { value: string }) {
  return (
    <span className={'badge ' + value}>
      <i />
      {statuses[value] || value}
    </span>
  )
}

export function Detail({ id }: { id: string }) {
  const path = '/inspections/' + id
  const info = useQuery({
    queryKey: ['inspections', id],
    queryFn: () => api<Inspection>(path),
    refetchInterval: (q) =>
      q.state.data?.workflow_status === 'processing' || q.state.data?.progress?.processing
        ? 3000
        : 15000,
  })
  const row = info.data
  const done = row?.status === 'completed'
  const summary = useQuery({
    queryKey: ['inspections', id, 'summary'],
    enabled: done,
    queryFn: () => api<Summary>(path + '/checklist/summary'),
    refetchInterval: row?.progress?.processing ? 3000 : 15000,
  })
  const files = useQuery({
    queryKey: ['inspections', id, 'files'],
    queryFn: () => api<Recording[]>(path + '/recordings'),
    refetchInterval:
      row?.progress?.processing || row?.status === 'pending' || row?.status === 'processing'
        ? 3500
        : false,
  })
  const [saved, mark] = useState(false)
  const [chosen, select] = useState(id),
    [tab, open] = useState('Речь'),
    [notice, tell] = useState('')
  const player = useRef<HTMLVideoElement>(null)
  const url = '/api' + path + '/recordings/' + chosen + '/content'
  function seek(t: number, key = id) {
    const v = player.current!
    tell('')
    if (chosen !== key) {
      select(key)
      v.onloadedmetadata = () => {
        v.currentTime = t
        v.onloadedmetadata = null
      }
    } else v.currentTime = t
    v.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }
  const s = summary.data
  const problem = info.error || files.error || summary.error
  return (
    <>
      <a className="back" href="#/">
        <ArrowLeft />К испытаниям
      </a>
      {problem && (
        <div role="alert">
          {problem.message}{' '}
          <button
            onClick={() => {
              info.refetch()
              files.refetch()
              if (done) summary.refetch()
            }}
          >
            Повторить
          </button>
        </div>
      )}
      {!row && !problem && <p>Загружаем испытание…</p>}
      {row && (
        <>
          <div className="between title">
            <div>
              <h1>{row.original_filename}</h1>
              <small>
                {date(row.created_at)} · {row.documentation_profile || 'Без профиля'}
              </small>
            </div>
            <Status value={row.workflow_status} />
          </div>
          {!done && (
            <section className="panel stage">
              <h2>{stage(row)}</h2>
              {row.status === 'failed' ? (
                <p role="alert">{row.error}</p>
              ) : (
                <>
                  <progress
                    {...(row.processing_stage === 'analyzing_frames'
                      ? { value: row.processed_frames, max: row.total_frames }
                      : {})}
                  />
                  <small>Статус обновляется автоматически. Можно вернуться к списку испытаний.</small>
                </>
              )}
            </section>
          )}
          {s?.report && (
            <section className="panel report">
              <div className="stack">
                <h2>Итоги проверки</h2>
                <strong>{s.report.outcome}</strong>
                {s.report.findings.map((text) => (
                  <p key={text}>{text}</p>
                ))}
                {s.report.next_step && (
                  <a
                    href="#checklist"
                    onClick={(e) => {
                      e.preventDefault()
                      document
                        .getElementById(
                          s.next_action ? 'task-' + s.next_action.task_number : 'checklist',
                        )
                        ?.scrollIntoView({ behavior: 'smooth' })
                    }}
                  >
                    {s.report.next_step}
                  </a>
                )}
              </div>
              {s.report.highlights.length > 0 && (
                <div>
                  <small>Из исходной записи</small>
                  {s.report.highlights.map((h) => (
                    <button key={h.seconds + h.text} className="line" onClick={() => seek(h.seconds)}>
                      <b>{clock(h.seconds)}</b>
                      {h.text}
                    </button>
                  ))}
                </div>
              )}
            </section>
          )}
          <div className="columns">
            <div className="stack">
              <section className="panel stack">
                <div className="between">
                  <h2>Материалы</h2>
                  <a
                    href={url}
                    download={files.data?.find((f) => f.id === chosen)?.original_filename || 'video'}
                  >
                    <Download />
                    Скачать
                  </a>
                </div>
                <video
                  ref={player}
                  src={url}
                  controls
                  playsInline
                  preload="metadata"
                  onError={() => tell('Браузер не смог воспроизвести файл. Скачайте его для просмотра.')}
                />
                {notice && <small>{notice}</small>}
                <div>
                  {files.data?.map((f, i) => (
                    <button
                      key={f.id}
                      className={'file ' + (chosen === f.id ? 'active' : '')}
                      onClick={() => {
                        tell('')
                        select(f.id)
                      }}
                    >
                      <Video />
                      <span>
                        {f.original_filename}
                        <small>
                          {f.kind === 'original' ? 'Исходная запись' : 'Ответ ' + i} ·{' '}
                          {f.error ||
                            {
                              pending: 'В очереди',
                              processing: 'Подготовка',
                              completed: 'Готово',
                              failed: 'Ошибка',
                            }[f.status]}
                        </small>
                      </span>
                      {clock(f.duration_seconds)}
                    </button>
                  ))}
                </div>
              </section>
              {done && (
                <section className="panel">
                  <div className="tabs">
                    {['Речь', 'Наблюдения', 'Кадры'].map((t) => (
                      <button key={t} className={tab === t ? 'active' : ''} onClick={() => open(t)}>
                        {t}
                      </button>
                    ))}
                  </div>
                  <div className="scroll">
                    {tab === 'Речь' &&
                      (row.transcription?.segments.length ? (
                        row.transcription.segments.map((v, i) => (
                          <button className="line" key={i} onClick={() => seek(v.start_seconds)}>
                            <b>{clock(v.start_seconds)}</b>
                            {v.text}
                          </button>
                        ))
                      ) : (
                        <p>{row.transcription?.text || 'Речь не распознана.'}</p>
                      ))}
                    {tab === 'Наблюдения' &&
                      (row.event_observations?.length ? (
                        row.event_observations.map((v, i) => (
                          <button className="line" key={i} onClick={() => seek(v.start_seconds)}>
                            <b>{clock(v.start_seconds)}</b>
                            <span>
                              {v.statement}
                              <small>{v.reason}</small>
                            </span>
                          </button>
                        ))
                      ) : (
                        <p>Событий по ключевым словам нет.</p>
                      ))}
                    {tab === 'Кадры' &&
                      (row.visual_observations?.length ? (
                        row.visual_observations.map((v, i) => (
                          <button
                            className="line"
                            key={i}
                            onClick={() => seek(v.requested_timestamp_seconds)}
                          >
                            <b>{clock(v.requested_timestamp_seconds)}</b>
                            {v.description}
                          </button>
                        ))
                      ) : (
                        <p>Нет описаний обзорных кадров.</p>
                      ))}
                  </div>
                </section>
              )}
            </div>
            <section className="panel stack">
              <div className="between">
                <h2 id="checklist">Чек-лист</h2>
                {s && (
                  <b>
                    {s.progress.resolved} из {s.progress.total}
                  </b>
                )}
              </div>
              {saved && (
                <button className="success" onClick={() => mark(false)}>
                  <CheckCircle2 />
                  Ответ сохранён · Закрыть
                </button>
              )}
              {!s && (
                <p>
                  {done
                    ? 'Загружаем задания…'
                    : 'Задания появятся после обработки записи с профилем документации.'}
                </p>
              )}
              {s && (
                <>
                  {s.progress.total > 0 && (
                    <progress value={s.progress.resolved} max={s.progress.total} />
                  )}
                  <small>
                    {s.tasks.length
                      ? 'Учебные проверки. Закрытие заданий не подтверждает исправность изделия.'
                      : s.message}
                  </small>
                  {s.incomplete && (
                    <div role="alert">Список неполный. Обработана только часть наблюдений.</div>
                  )}
                  {s.tasks.map((task) => {
                    const q = s.questions.find((q) => q.task_number === task.number)
                    return (
                      <article className="task stack" id={'task-' + task.number} key={task.number}>
                        <b className="inline">
                          {task.resolved ? <CheckCircle2 /> : <Clock3 />}
                          {task.status}
                        </b>
                        <strong>{task.action}</strong>
                        <div>{task.reason}</div>
                        <small className="inline">
                          <FileText />
                          {task.source}
                        </small>
                        <div className="times">
                          {task.time_ranges.map((t) => (
                            <button key={t.start_seconds} onClick={() => seek(t.start_seconds)}>
                              <Play />
                              {clock(t.start_seconds)}
                            </button>
                          ))}
                        </div>
                        {task.text_answer && <p>{task.text_answer.comment}</p>}
                        {task.confirmation && <p>{task.confirmation.comment}</p>}
                        {q && !task.resolved && (
                          <div className="ask stack">
                            {q.question !== task.action && <strong>{q.question}</strong>}
                            {q.attempt > 0 && <small>Видеоответов отправлено · {q.attempt}</small>}
                            {q.reason && <div>{q.reason}</div>}
                            {!!q.frame_checks?.length && q.latest_material_id && (
                              <div>
                                <small>Оценки модели · последний видеоответ</small>
                                <div className="samples">
                                  {q.frame_checks.map((f, i) => {
                                    const label = {
                                      visible: 'Цель видна',
                                      not_visible: 'Цель не видна',
                                      uncertain: 'Неясно',
                                    }[f.status]
                                    return (
                                      <button
                                        key={i}
                                        className={f.status}
                                        title={label + ' · ' + f.seconds.toFixed(2) + ' с'}
                                        aria-label={label + ' на ' + f.seconds.toFixed(2) + ' секунде'}
                                        onClick={() => seek(f.seconds, q.latest_material_id!)}
                                      >
                                        {clock(f.seconds)}
                                        <span>{label}</span>
                                      </button>
                                    )
                                  })}
                                </div>
                              </div>
                            )}
                            {q.latest_material_id && (
                              <button onClick={() => seek(0, q.latest_material_id!)}>
                                <Play />
                                Открыть последний ответ
                              </button>
                            )}
                            {q.answer_url && (
                              <SubmitForm
                                key={q.id + q.expected_response + q.attempt}
                                question={q}
                                after={() => mark(true)}
                              />
                            )}
                          </div>
                        )}
                      </article>
                    )
                  })}
                </>
              )}
            </section>
          </div>
        </>
      )}
    </>
  )
}
