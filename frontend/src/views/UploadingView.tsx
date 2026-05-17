interface FileProgress {
  loaded: number
  total: number
  done: boolean
  // 'pending' before this file's PUT has started.
  pending: boolean
}

interface Props {
  inputJson: FileProgress
  stl: FileProgress
}

export function UploadingView({ inputJson, stl }: Props) {
  return (
    <div className="mx-auto max-w-2xl bg-card rounded-lg border border-ink/10 shadow-sm p-8 space-y-6">
      <div>
        <h2 className="text-xl font-semibold tracking-tight text-ink">
          Uploading
        </h2>
        <p className="text-sm text-quiet mt-1.5">
          We upload <code className="bg-ink/5 px-1 rounded">input.json</code>{' '}
          first; the <code className="bg-ink/5 px-1 rounded">sketch.stl</code>{' '}
          arriving in S3 is what triggers the pipeline.
        </p>
      </div>
      <ProgressBar
        label="input.json"
        loaded={inputJson.loaded}
        total={inputJson.total}
        done={inputJson.done}
        pending={inputJson.pending}
      />
      <ProgressBar
        label="sketch.stl"
        loaded={stl.loaded}
        total={stl.total}
        done={stl.done}
        pending={stl.pending}
      />
    </div>
  )
}

function ProgressBar({
  label,
  loaded,
  total,
  done,
  pending,
}: {
  label: string
  loaded: number
  total: number
  done: boolean
  pending: boolean
}) {
  const pct = total > 0 ? Math.min(100, (loaded / total) * 100) : 0
  return (
    <div>
      <div className="flex justify-between text-sm">
        <span className="font-medium text-ink">{label}</span>
        <span className="text-quiet tabular-nums">
          {pending
            ? 'queued'
            : done
              ? 'done'
              : `${fmtBytes(loaded)} / ${fmtBytes(total)}`}
        </span>
      </div>
      <div className="h-2 bg-ink/10 rounded mt-1.5 overflow-hidden">
        <div
          className={
            'h-full transition-all ' +
            (done ? 'bg-emerald-500' : pending ? 'bg-ink/15' : 'bg-accent')
          }
          style={{ width: `${done ? 100 : pct}%` }}
        />
      </div>
    </div>
  )
}

function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}
