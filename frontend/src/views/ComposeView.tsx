import { useMemo, useState } from 'react'
import type { InputJson, LifeStage, UserParameters } from '../api/contract'
import { SPECIES_CATALOG } from '../data/species'
import { USE_MOCK } from '../api/client'
import {
  getMockCarbonFixture,
  getMockFixture,
  setMockCarbonFixture,
  setMockFixture,
  type CarbonFixtureKey,
  type FixtureKey,
} from '../mocks/server'

export interface ComposeSubmission {
  species: string
  life_stage: LifeStage
  stl: File
  input: InputJson
}

interface Props {
  onSubmit: (submission: ComposeSubmission) => void
}

const inputClass =
  'w-full rounded-md border border-ink/15 bg-white px-3 py-2 text-ink ' +
  'focus:outline-none focus:ring-2 focus:ring-accent/40 focus:border-accent/40'

export function ComposeView({ onSubmit }: Props) {
  const [species, setSpecies] = useState<string>('chinook')
  const [lifeStage, setLifeStage] = useState<LifeStage>('adult')
  const [stl, setStl] = useState<File | null>(null)
  const [dragging, setDragging] = useState(false)
  const [waterDepth, setWaterDepth] = useState<string>('1.0')
  const [discharge, setDischarge] = useState<string>('0.5')
  const [slope, setSlope] = useState<string>('5.0')
  const [poolCount, setPoolCount] = useState<string>('1')
  const [designQuestion, setDesignQuestion] = useState<string>(
    'Will this design pass adult chinook at design discharge?',
  )

  const [demoFixture, setDemoFixture] = useState<FixtureKey>(getMockFixture())
  const [demoCarbon, setDemoCarbon] = useState<CarbonFixtureKey>(
    getMockCarbonFixture(),
  )

  const speciesEntry = useMemo(
    () => SPECIES_CATALOG.species.find((s) => s.name === species),
    [species],
  )
  const lifeStageEntry = useMemo(
    () => speciesEntry?.life_stages.find((ls) => ls.name === lifeStage),
    [speciesEntry, lifeStage],
  )

  const userParameters: UserParameters | null = useMemo(() => {
    const wd = Number(waterDepth)
    const q = Number(discharge)
    const sl = Number(slope)
    const pc = Number(poolCount)
    if (!Number.isFinite(wd) || wd <= 0) return null
    if (!Number.isFinite(q) || q <= 0) return null
    if (!Number.isFinite(sl) || sl < 0) return null
    if (!Number.isInteger(pc) || pc < 1) return null
    return {
      water_depth_m: wd,
      discharge_cms: q,
      slope_pct: sl,
      biological_pool_count: pc,
    }
  }, [waterDepth, discharge, slope, poolCount])

  const formValid =
    !!stl &&
    !!userParameters &&
    !!speciesEntry &&
    !!lifeStageEntry &&
    designQuestion.length > 0 &&
    designQuestion.length <= 1024

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!formValid || !stl || !userParameters) return
    const input: InputJson = {
      user_parameters: userParameters,
      design_question: designQuestion,
      template: 'vertical_slot',
      species,
      life_stage: lifeStage,
    }
    onSubmit({ species, life_stage: lifeStage, stl, input })
  }

  function handleDrop(e: React.DragEvent<HTMLDivElement>) {
    e.preventDefault()
    setDragging(false)
    const f = e.dataTransfer.files?.[0]
    if (f && f.name.toLowerCase().endsWith('.stl')) {
      setStl(f)
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="mx-auto max-w-3xl bg-card rounded-lg border border-ink/10 shadow-sm p-8 space-y-8"
    >
      <div>
        <h2 className="text-xl font-semibold tracking-tight text-ink">
          New eval request
        </h2>
        <p className="text-sm text-quiet mt-1.5">
          Upload a fishway STL and tell us about the fish. We run the CFD
          and biology pipeline, then send back a regulator-grade PDF.
        </p>
      </div>

      <div className="space-y-8">
        {USE_MOCK && (
          <DemoControls
            value={demoFixture}
            onChange={(v) => {
              setDemoFixture(v)
              setMockFixture(v)
            }}
            carbonValue={demoCarbon}
            onCarbonChange={(v) => {
              setDemoCarbon(v)
              setMockCarbonFixture(v)
            }}
          />
        )}

        <Section title="Subject">
          <Field label="Species" htmlFor="species">
            <select
              id="species"
              value={species}
              onChange={(e) => {
                setSpecies(e.target.value)
                const next = SPECIES_CATALOG.species.find(
                  (s) => s.name === e.target.value,
                )
                if (next && !next.life_stages.some((ls) => ls.name === lifeStage)) {
                  setLifeStage(next.life_stages[0].name)
                }
              }}
              className={inputClass}
            >
              {SPECIES_CATALOG.species.map((s) => (
                <option key={s.name} value={s.name}>
                  {s.name}
                </option>
              ))}
            </select>
            {lifeStageEntry?.scaffold_state && (
              <p className="text-xs text-amber-900 bg-amber-50 border border-amber-300 rounded px-2 py-1.5 mt-2">
                ⚠ Screening-only species. Biology thresholds for{' '}
                <code className="bg-amber-100 px-1 rounded">{species}</code>{' '}
                are draft pending peer-reviewed audit. Confidence will be
                capped at 0.5.
              </p>
            )}
          </Field>

          <Field label="Life stage" htmlFor="life_stage">
            <div className="flex gap-5" id="life_stage" role="radiogroup">
              {(['adult', 'juvenile'] as LifeStage[]).map((ls) => {
                const available = speciesEntry?.life_stages.some(
                  (e) => e.name === ls,
                )
                return (
                  <label
                    key={ls}
                    className={
                      'inline-flex items-center gap-2 text-ink ' +
                      (available ? 'cursor-pointer' : 'opacity-40 cursor-not-allowed')
                    }
                  >
                    <input
                      type="radio"
                      name="life_stage"
                      value={ls}
                      checked={lifeStage === ls}
                      disabled={!available}
                      onChange={() => setLifeStage(ls)}
                      className="accent-accent"
                    />
                    <span>{ls}</span>
                  </label>
                )
              })}
            </div>
          </Field>
        </Section>

        <Section title="Geometry">
          <Field
            label="Fishway STL"
            htmlFor="stl"
            hint="Slot width and pool size are measured from the STL. You don't need to enter them."
          >
            <div
              onDragOver={(e) => {
                e.preventDefault()
                setDragging(true)
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={handleDrop}
              className={
                'relative rounded-md border-2 border-dashed transition-colors ' +
                (dragging
                  ? 'border-accent bg-accent/5'
                  : stl
                    ? 'border-emerald-300 bg-emerald-50/40'
                    : 'border-ink/15 bg-white hover:border-accent/40 hover:bg-card/60')
              }
            >
              <input
                id="stl"
                type="file"
                accept=".stl"
                onChange={(e) => setStl(e.target.files?.[0] ?? null)}
                className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
                aria-label="Fishway STL"
              />
              <div className="px-6 py-7 text-center pointer-events-none">
                {stl ? (
                  <>
                    <div className="text-emerald-800 font-medium">
                      {stl.name}
                    </div>
                    <div className="text-xs text-quiet mt-1">
                      {fmtFileSize(stl.size)} · click or drop to replace
                    </div>
                  </>
                ) : (
                  <>
                    <div className="text-ink font-medium">
                      Drop your <code className="bg-ink/5 px-1 rounded">.stl</code> here
                    </div>
                    <div className="text-xs text-quiet mt-1">
                      or click to browse
                    </div>
                  </>
                )}
              </div>
            </div>
            <p className="text-xs text-quiet mt-2">
              Need a file to try?{' '}
              <a
                href="https://drive.google.com/file/d/1TT_ehw9dYrmflT9NkuskMtZ3my5ef6Xe/view?usp=sharing"
                target="_blank"
                rel="noopener noreferrer"
                className="text-accent hover:text-accent-dark underline font-medium"
              >
                Download a demo STL
              </a>
            </p>
          </Field>

          <Field label="Template" htmlFor="template">
            <select
              id="template"
              value="vertical_slot"
              disabled
              className="w-full rounded-md border border-ink/10 bg-card/70 px-3 py-2 text-quiet"
            >
              <option value="vertical_slot">vertical_slot</option>
            </select>
            <p className="text-xs text-quiet mt-1.5">
              Only template available in v1.
            </p>
          </Field>
        </Section>

        <Section title="Operating conditions">
          <fieldset className="grid grid-cols-2 gap-x-5 gap-y-4">
            <Field label="Water depth (m)" htmlFor="water_depth_m">
              <input
                id="water_depth_m"
                type="number"
                step="0.01"
                min="0.01"
                value={waterDepth}
                onChange={(e) => setWaterDepth(e.target.value)}
                className={inputClass}
              />
            </Field>
            <Field label="Discharge (cms)" htmlFor="discharge_cms">
              <input
                id="discharge_cms"
                type="number"
                step="0.01"
                min="0.01"
                value={discharge}
                onChange={(e) => setDischarge(e.target.value)}
                className={inputClass}
              />
            </Field>
            <Field label="Channel slope (%)" htmlFor="slope_pct">
              <input
                id="slope_pct"
                type="number"
                step="0.1"
                min="0"
                value={slope}
                onChange={(e) => setSlope(e.target.value)}
                className={inputClass}
              />
            </Field>
            <Field
              label="Biological pool count"
              htmlFor="biological_pool_count"
              hint="Number of distinct resting zones along the ladder."
            >
              <input
                id="biological_pool_count"
                type="number"
                step="1"
                min="1"
                value={poolCount}
                onChange={(e) => setPoolCount(e.target.value)}
                className={inputClass}
              />
            </Field>
          </fieldset>
        </Section>

        <Section title="Design question">
          <Field
            label="What should we evaluate?"
            htmlFor="design_question"
            hint={`${designQuestion.length} / 1024 characters`}
          >
            <textarea
              id="design_question"
              value={designQuestion}
              maxLength={1024}
              onChange={(e) => setDesignQuestion(e.target.value)}
              rows={3}
              className={`${inputClass} resize-y`}
            />
          </Field>
        </Section>

        <button
          type="submit"
          disabled={!formValid}
          className="w-full rounded-md bg-accent hover:bg-accent-dark disabled:bg-quiet/25 disabled:text-quiet text-white font-medium py-3 tracking-wide transition-colors"
        >
          Run the eval
        </button>
      </div>
    </form>
  )
}

function Section({
  title,
  children,
}: {
  title: string
  children: React.ReactNode
}) {
  return (
    <section className="space-y-4">
      <h3 className="text-[11px] font-semibold text-accent uppercase tracking-[0.18em]">
        {title}
      </h3>
      <div className="space-y-4">{children}</div>
    </section>
  )
}

function Field({
  label,
  htmlFor,
  hint,
  children,
}: {
  label: string
  htmlFor: string
  hint?: string
  children: React.ReactNode
}) {
  return (
    <div>
      <label htmlFor={htmlFor} className="block text-sm font-medium text-ink">
        {label}
      </label>
      <div className="mt-1.5">{children}</div>
      {hint && <p className="text-xs text-quiet mt-1.5">{hint}</p>}
    </div>
  )
}

function DemoControls({
  value,
  onChange,
  carbonValue,
  onCarbonChange,
}: {
  value: FixtureKey
  onChange: (key: FixtureKey) => void
  carbonValue: CarbonFixtureKey
  onCarbonChange: (key: CarbonFixtureKey) => void
}) {
  return (
    <div className="border border-dashed border-accent/40 bg-accent/5 rounded-md p-3 text-sm space-y-2">
      <p className="font-medium text-accent">Demo mode (mock backend)</p>
      <div>
        <p className="text-ink/80">Verdict fixture:</p>
        <div className="flex gap-3 mt-1">
          {(
            ['not_fish_friendly', 'scaffold_state', 'failed'] as FixtureKey[]
          ).map((k) => (
            <label key={k} className="inline-flex items-center gap-1 cursor-pointer">
              <input
                type="radio"
                name="demo_fixture"
                checked={value === k}
                onChange={() => onChange(k)}
                className="accent-accent"
              />
              <span className="text-ink">{k}</span>
            </label>
          ))}
        </div>
      </div>
      <div>
        <p className="text-ink/80">Carbon fixture:</p>
        <div className="flex gap-3 mt-1">
          {(['live', 'stale', 'mixed'] as CarbonFixtureKey[]).map((k) => (
            <label key={k} className="inline-flex items-center gap-1 cursor-pointer">
              <input
                type="radio"
                name="demo_carbon"
                checked={carbonValue === k}
                onChange={() => onCarbonChange(k)}
                className="accent-accent"
              />
              <span className="text-ink">{k}</span>
            </label>
          ))}
        </div>
      </div>
    </div>
  )
}

function fmtFileSize(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}
