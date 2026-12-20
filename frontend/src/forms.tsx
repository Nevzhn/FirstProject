import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { UploadCloud, X, ArrowUpRight, Send, FileVideo } from 'lucide-react'
import { type Question, profile, submit } from './api'

function FileField({ video = false }: { video?: boolean }) {
  const [file, set] = useState<File>(),
    [preview, show] = useState(''),
    [over, drag] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (!file) {
      show('')
      return
    }
    const url = URL.createObjectURL(file)
    show(url)
    return () => URL.revokeObjectURL(url)
  }, [file])
  function choose(f?: File) {
    const el = input.current!
    el.setCustomValidity(
      f && f.size > 500 * 1024 * 1024
        ? 'Размер файла превышает 500 МБ'
        : f && !f.size
          ? 'Выбран пустой файл'
          : '',
    )
    set(f)
    if (f) el.reportValidity()
  }
  return (
    <div>
      <label
        className={'drop ' + (over ? 'over' : '')}
        onDragOver={(e) => {
          e.preventDefault()
          drag(true)
        }}
        onDragLeave={() => drag(false)}
        onDrop={(e) => {
          e.preventDefault()
          drag(false)
          const f = e.dataTransfer.files[0]
          if (f) {
            const files = new DataTransfer()
            files.items.add(f)
            input.current!.files = files.files
            choose(f)
          }
        }}
      >
        <input
          ref={input}
          name="file"
          type="file"
          aria-label="Файл записи"
          accept={video ? 'video/*' : 'video/*,audio/*'}
          required
          onChange={(e) => choose(e.target.files?.[0])}
        />
        {file ? (
          <>
            <FileVideo />
            {file.name} · {(file.size / 1048576).toFixed(1)} МБ <small>Заменить файл</small>
          </>
        ) : (
          <>
            <UploadCloud size={29} />
            <strong>Выберите {video ? 'видео' : 'запись'} или перетащите сюда</strong>
            <small>{video ? 'Видео' : 'Видео или аудио'} до 500 МБ</small>
          </>
        )}
      </label>
      {preview && <video controls className="preview" src={preview} preload="metadata" />}
    </div>
  )
}

export function SubmitForm({
  question,
  close,
  after,
}: {
  question?: Question
  close?: () => void
  after?: () => void
}) {
  const cache = useQueryClient()
  const [progress, set] = useState<number | null>(null),
    [error, fail] = useState('')
  const busy = progress !== null
  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (busy) return
    const form = new FormData(e.currentTarget)
    if (!form.get('documentation_profile')) form.delete('documentation_profile')
    const time = form.get('performed_at')
    if (time) form.set('performed_at', new Date(String(time)).toISOString())
    else form.delete('performed_at')
    if (form.has('comment') && !String(form.get('comment')).trim()) {
      fail('Добавьте комментарий')
      return
    }
    set(0)
    fail('')
    try {
      const data = await submit<{ id: string }>(question?.answer_url || '/inspections', form, set)
      await cache.invalidateQueries({ queryKey: ['inspections'] })
      if (question) after?.()
      else {
        close?.()
        location.hash = '/inspections/' + data.id
      }
    } catch (err) {
      fail((err as Error).message)
    } finally {
      set(null)
    }
  }
  return (
    <form onSubmit={send} className="stack">
      <fieldset disabled={busy} className="stack">
        {!question ? (
          <>
            <FileField />
            <label>
              Профиль документации
              <select name="documentation_profile">
                <option value={profile}>DEMO-HINGE-01 · Версия 1.0</option>
                <option value="">Без профиля · только анализ записи</option>
              </select>
            </label>
            <label>
              Дата и время испытания <small>необязательно</small>
              <input type="datetime-local" name="performed_at" />
            </label>
            <small>
              Учебный регламент применяется только к демонстрационному макету. Без профиля чек-лист не
              создаётся.
            </small>
          </>
        ) : question.expected_response === 'video' ? (
          <FileField video />
        ) : (
          <>
            {question.choices.map((c) => (
              <label key={c.value} className="choice">
                <input required type="radio" name="choice" value={c.value} />
                {c.label}
              </label>
            ))}
            <label>
              Комментарий
              <textarea
                name="comment"
                maxLength={2000}
                required
                placeholder="Опишите результат проверки"
              />
            </label>
          </>
        )}
        {error && <div role="alert">{error}</div>}
        {busy && <progress value={progress!} max={100} />}
        <div className="actions">
          {close && (
            <button type="button" onClick={close}>
              Отмена
            </button>
          )}
          <button className="primary">
            {busy ? (
              progress === 100 ? (
                'Сохраняем…'
              ) : (
                'Загрузка ' + progress + '%'
              )
            ) : question ? (
              <>
                <Send />
                Отправить ответ
              </>
            ) : (
              <>
                <ArrowUpRight />
                Начать испытание
              </>
            )}
          </button>
        </div>
      </fieldset>
    </form>
  )
}

export function Upload({ close }: { close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current!
    d.showModal()
    return () => d.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-label="Новое испытание"
      onCancel={(e) => {
        e.preventDefault()
        if (!ref.current?.querySelector('fieldset:disabled')) close()
      }}
    >
      <div className="between">
        <h2>Новое испытание</h2>
        <button
          className="icon"
          aria-label="Закрыть"
          onClick={() => {
            if (!ref.current?.querySelector('fieldset:disabled')) close()
          }}
        >
          <X />
        </button>
      </div>
      <SubmitForm close={close} />
    </dialog>
  )
}
