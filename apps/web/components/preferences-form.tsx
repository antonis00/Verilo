"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, useTransition } from "react";
import { rememberTimeZone, saveBriefing, savePreferences } from "@/app/preferences/actions";
import { OrderedTopicPicker } from "@/components/ordered-topic-picker";
import { TopicPicker } from "@/components/topic-picker";
import type { Outlet, Topic } from "@/lib/news";
import { attempt } from "@/lib/attempt";
import { type PreferencesInput } from "@/lib/preferences";
import { REGION_LABEL, REGIONS } from "@/lib/regions";
import { COUNTRY_LABEL, LEAN_LABEL, TIER_LABEL } from "@/lib/sources";
import { useReady } from "@/lib/use-ready";

type Props = {
  mode: "wizard" | "preferences";
  topics: Topic[];
  outlets: Outlet[];
  initial: PreferencesInput;
  // The wizard keeps its answers in this browser tab under this name until they are saved.
  draftKey?: string;
};

const SAVE_AFTER_MS = 500;

const STEPS = [
  {
    anchor: "topics",
    title: "What do you want to follow?",
    hint: "Pick five or more for a good start, or search for anything more specific. Drag them into the order you want.",
  },
  {
    anchor: "places",
    title: "Which parts of the world matter to you?",
    hint: "Stories about these parts of the world are lifted on your front page.",
  },
  {
    anchor: "outlets",
    title: "Any outlets you prefer, or want to skip?",
    hint: "Followed outlets lead your stories when they cover them. Hidden ones never appear.",
  },
  {
    anchor: "show",
    title: "What should your front page include?",
    hint: "Whatever you choose, opinion pieces are never used to write summaries.",
  },
];

// The wizard's last question; in Preferences the briefing has its own form.
const BRIEFING_STEP = {
  title: "Would you like a daily briefing?",
  hint: "A short email once a day: your top stories, and one or two everyone should know. Off unless you turn it on; stop any time.",
};

const HOURS = Array.from({ length: 24 }, (_, h) => h);
const hourLabel = (h: number) =>
  new Intl.DateTimeFormat("en-GB", { hour: "numeric", hour12: true, timeZone: "UTC" }).format(
    new Date(Date.UTC(2026, 0, 1, h)),
  );

const toggle = (list: number[], id: number) =>
  list.includes(id) ? list.filter((x) => x !== id) : [...list, id];

function Check() {
  return (
    <svg className="chip-check" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
      <path d="M3 8.5l3 3 7-7" fill="none" stroke="currentColor" strokeWidth="1.8" />
    </svg>
  );
}

export function PreferencesForm(props: Props) {
  return props.mode === "wizard" ? <Wizard {...props} /> : <Settings {...props} />;
}

function Settings({ topics, outlets, initial }: Props) {
  const [prefs, setPrefs] = useState<PreferencesInput>(initial);
  const ready = useReady();
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [problem, setProblem] = useState<string | null>(null);
  // What is saved, and what was before the last change (for Undo).
  const [undo, setUndo] = useState<PreferencesInput | null>(null);
  const saved = useRef(initial);
  const wanted = useRef(initial);
  const working = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  const same = (a: PreferencesInput, b: PreferencesInput) =>
    JSON.stringify(a) === JSON.stringify(b);

  // Saves until what is wanted is saved: one at a time, so the last change is the one kept.
  const save = useCallback(async () => {
    clearTimeout(timer.current);
    if (working.current) return;
    working.current = true;
    setState("saving");
    setProblem(null);
    while (!same(wanted.current, saved.current)) {
      const sent = wanted.current;
      const before = saved.current;
      const result = await attempt(() => savePreferences(sent, before));
      if (!result.ok) {
        working.current = false;
        setState("idle");
        setProblem(result.message);
        return;
      }
      setUndo(before);
      // What another tab saved meanwhile shows here too, unless something changed here since.
      const now = result.value ?? sent;
      saved.current = now;
      if (same(wanted.current, sent)) {
        wanted.current = now;
        if (!same(now, sent)) setPrefs(now);
      }
    }
    working.current = false;
    setState("saved");
  }, []);

  const change: React.Dispatch<React.SetStateAction<PreferencesInput>> = (next) => {
    const value = typeof next === "function" ? next(wanted.current) : next;
    if (same(value, wanted.current)) return;
    wanted.current = value;
    setPrefs(value);
    setState("saving");
    clearTimeout(timer.current);
    timer.current = setTimeout(save, SAVE_AFTER_MS);
  };

  // Leaving the page within that half second saves at once; closing the tab asks first.
  useEffect(() => {
    const unsaved = () => !same(wanted.current, saved.current);
    const warn = (e: BeforeUnloadEvent) => {
      if (unsaved()) e.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => {
      window.removeEventListener("beforeunload", warn);
      if (unsaved()) void save();
    };
  }, [save]);

  // "Saved" goes by itself after a few seconds.
  useEffect(() => {
    if (state !== "saved") return;
    const t = setTimeout(() => setState("idle"), 6000);
    return () => clearTimeout(t);
  }, [state]);

  // The bar mustn't cover the end of the page.
  const barShown = state !== "idle" || problem !== null;
  useEffect(() => {
    if (!barShown) return;
    document.body.style.paddingBottom = "5rem";
    return () => {
      document.body.style.paddingBottom = "";
    };
  }, [barShown]);

  const sections = [
    <TopicsStep key="topics" topics={topics} prefs={prefs} setPrefs={change} mode="preferences" />,
    <PlacesStep key="places" prefs={prefs} setPrefs={change} />,
    <OutletsStep
      key="outlets"
      outlets={outlets}
      prefs={prefs}
      setPrefs={change}
      mode="preferences"
    />,
    <ShowStep key="show" prefs={prefs} setPrefs={change} />,
  ];

  return (
    <form data-ready={ready} onSubmit={(e) => e.preventDefault()}>
      <p className="meta pb-6">Your choices save as you make them.</p>
      {sections.map((section, i) => (
        <section
          key={i}
          id={`settings-${STEPS[i].anchor}`}
          aria-labelledby={`pref-${i}`}
          className="scroll-mt-8 border-t border-rule pt-6 pb-8"
        >
          <h2 id={`pref-${i}`} className="text-xl">
            {STEPS[i].title}
          </h2>
          <p className="meta mt-1">{STEPS[i].hint}</p>
          <div className="mt-4">{section}</div>
        </section>
      ))}
      {/* At the foot of the screen while a change is saved, and for a moment after. */}
      {barShown ? (
        <div className="fixed inset-x-0 bottom-0 z-40 border-t border-ink bg-paper-raised">
          <div className="page flex min-h-16 items-center justify-between gap-x-6 py-3">
            <p
              role={problem ? "alert" : "status"}
              className={problem ? "border-l-2 border-accent pl-4 text-sm" : "text-sm"}
            >
              {problem
                ? `${problem} Your last change isn’t saved yet.`
                : state === "saving"
                  ? "Saving…"
                  : "Saved. Your front page uses these choices now."}
            </p>
            {problem ? (
              <button type="button" className="button" onClick={() => void save()}>
                Try again
              </button>
            ) : state === "saved" && undo ? (
              <button
                type="button"
                className="button button-secondary"
                onClick={() => {
                  change(undo);
                  void save();
                }}
              >
                Undo
              </button>
            ) : null}
          </div>
        </div>
      ) : null}
    </form>
  );
}

function Wizard({ topics, outlets, initial, draftKey }: Props) {
  const router = useRouter();
  const search = useSearchParams();
  const ready = useReady();
  const [prefs, setPrefs] = useState<PreferencesInput>(initial);
  const [briefing, setBriefing] = useState({ enabled: false, sendHour: 7 });
  const [message, setMessage] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const steps = [...STEPS, BRIEFING_STEP];
  // The step is in the address, so the browser's Back goes one step back and a reload stays put.
  const asked = Number(search.get("step") ?? 1);
  const step = Number.isInteger(asked) && asked >= 1 && asked <= steps.length ? asked - 1 : 0;
  const goTo = (n: number) =>
    window.history.pushState(null, "", n ? `/welcome?step=${n + 1}` : "/welcome");

  // Answers given before a reload, or before leaving and coming back, in this tab.
  const restored = useRef(false);
  useEffect(() => {
    if (restored.current) return;
    restored.current = true;
    try {
      const kept = draftKey ? window.sessionStorage.getItem(draftKey) : null;
      if (!kept) return;
      const draft = JSON.parse(kept) as { prefs: PreferencesInput; briefing: typeof briefing };
      // eslint-disable-next-line react-hooks/set-state-in-effect -- only the browser has the draft
      setPrefs({ ...initial, ...draft.prefs });
      setBriefing(draft.briefing);
    } catch {
      // No storage, or an unreadable draft: start from what is saved.
    }
  }, [draftKey, initial]);
  const firstDraft = useRef(true);
  useEffect(() => {
    if (firstDraft.current) {
      firstDraft.current = false;
      return;
    }
    try {
      if (draftKey) window.sessionStorage.setItem(draftKey, JSON.stringify({ prefs, briefing }));
    } catch {
      // Private windows may refuse: the answers still live on the page.
    }
  }, [draftKey, prefs, briefing]);

  // Move focus to the new step's question, so keyboard and screen-reader users start there.
  const firstRender = useRef(true);
  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    headingRef.current?.focus();
  }, [step]);

  const finish = () =>
    startTransition(async () => {
      setMessage(null);
      const result = await attempt(() => savePreferences(prefs));
      if (!result.ok) {
        setMessage(result.message);
        return;
      }
      // The briefing's hour is in the reader's own time zone; the first comes the next morning.
      const timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
      if (briefing.enabled) {
        const sent = await attempt(() => saveBriefing({ ...briefing, length: "short", timeZone }));
        if (!sent.ok) {
          setMessage(sent.message);
          return;
        }
      } else {
        await attempt(() => rememberTimeZone(timeZone));
      }
      try {
        if (draftKey) window.sessionStorage.removeItem(draftKey);
      } catch {
        // Nothing kept, nothing to remove.
      }
      router.push("/");
      router.refresh();
    });

  const sections = [
    <TopicsStep key="topics" topics={topics} prefs={prefs} setPrefs={setPrefs} mode="wizard" />,
    <PlacesStep key="places" prefs={prefs} setPrefs={setPrefs} />,
    <OutletsStep key="outlets" outlets={outlets} prefs={prefs} setPrefs={setPrefs} mode="wizard" />,
    <ShowStep key="show" prefs={prefs} setPrefs={setPrefs} />,
    <BriefingStep key="briefing" value={briefing} onChange={setBriefing} />,
  ];

  const last = step === steps.length - 1;
  return (
    <div data-testid="wizard" data-ready={ready}>
      <div className="flex items-baseline justify-between gap-4">
        <p className="meta">
          Step {step + 1} of {steps.length}
        </p>
        <button
          type="button"
          className="quiet-link meta cursor-pointer underline-offset-4 hover:underline"
          onClick={finish}
          disabled={pending}
        >
          Skip for now
        </button>
      </div>
      <div
        className="progress mt-2"
        role="progressbar"
        aria-label="Setup progress"
        aria-valuemin={1}
        aria-valuemax={steps.length}
        aria-valuenow={step + 1}
      >
        <span style={{ width: `${((step + 1) / steps.length) * 100}%` }} />
      </div>

      <h2 ref={headingRef} tabIndex={-1} className="mt-8 text-2xl outline-none md:text-3xl">
        {steps[step].title}
      </h2>
      <p className="mt-2 text-ink-muted">{steps[step].hint}</p>
      <div className="mt-6">{sections[step]}</div>

      <div className="mt-10 flex flex-wrap items-center gap-3 border-t border-rule pt-6">
        {step > 0 ? (
          <button
            type="button"
            className="button button-secondary"
            onClick={() => goTo(step - 1)}
            disabled={pending}
          >
            Back
          </button>
        ) : null}
        <button
          type="button"
          className="button"
          onClick={() => (last ? finish() : goTo(step + 1))}
          disabled={pending}
        >
          {last ? (pending ? "Saving…" : "Show my front page") : "Next"}
        </button>
      </div>
      {message ? (
        <p role="alert" className="mt-4 border-l-2 border-accent pl-4 text-sm">
          {message}
        </p>
      ) : null}
    </div>
  );
}

type StepProps = {
  prefs: PreferencesInput;
  setPrefs: React.Dispatch<React.SetStateAction<PreferencesInput>>;
};

function TopicsStep({
  topics,
  prefs,
  setPrefs,
  mode,
}: StepProps & { topics: Topic[]; mode: Props["mode"] }) {
  if (!topics.length) return <p className="text-ink-muted">Topics aren’t available yet.</p>;
  return (
    <>
      <OrderedTopicPicker
        topics={topics}
        chosen={prefs.followTopics}
        onChange={(next) =>
          setPrefs((p) => ({
            ...p,
            followTopics: next,
            muteTopics: p.muteTopics.filter((x) => !next.includes(x)),
          }))
        }
      />
      {mode === "preferences" ? (
        <div className="mt-8">
          <h3 className="font-sans text-sm font-semibold">Topics to leave out</h3>
          <p className="meta mt-1 mb-3">
            Stories mainly about these won’t appear on your front page.
          </p>
          <TopicPicker
            topics={topics.filter((t) => !prefs.followTopics.includes(t.id))}
            chosen={prefs.muteTopics}
            label="Topics to leave out"
            small
            onToggle={(id) => setPrefs((p) => ({ ...p, muteTopics: toggle(p.muteTopics, id) }))}
          />
        </div>
      ) : null}
    </>
  );
}

function PlacesStep({ prefs, setPrefs }: StepProps) {
  return (
    <div role="group" aria-label="Places" className="flex flex-wrap gap-2">
      {REGIONS.map((p) => (
        <button
          key={p.code}
          type="button"
          className="chip"
          aria-pressed={prefs.regions.includes(p.code)}
          onClick={() =>
            setPrefs((s) => ({
              ...s,
              regions: s.regions.includes(p.code)
                ? s.regions.filter((c) => c !== p.code)
                : [...s.regions, p.code],
            }))
          }
        >
          <Check />
          {p.label}
        </button>
      ))}
    </div>
  );
}

// Well-known outlets from across the spectrum, offered first in the welcome wizard so the step
// takes seconds; every outlet is in the full list below them, and in settings.
const POPULAR_OUTLETS = [
  "BBC News",
  "The New York Times",
  "The Guardian",
  "Fox News",
  "NPR",
  "The Wall Street Journal",
  "Financial Times",
  "The Economist",
  "The Telegraph",
  "CNN",
  "Al Jazeera English",
  "DW (Deutsche Welle)",
];

// How much Verilo relies on an outlet: three bars for the fact base, two for reputable, one for
// a weaker record. The words go to screen readers and show on hover.
function Reliability({ tier }: { tier: Outlet["tier"] }) {
  const filled = 4 - tier;
  return (
    <span className="inline-flex items-end gap-[2px]" title={TIER_LABEL[tier]}>
      {[1, 2, 3].map((n) => (
        <span
          key={n}
          aria-hidden="true"
          className={`w-[3px] bg-current ${n <= filled ? "" : "opacity-25"}`}
          style={{ height: `${4 + n * 3}px` }}
        />
      ))}
      <span className="sr-only">{TIER_LABEL[tier]}</span>
    </span>
  );
}

const LEANS = ["left", "lean_left", "center", "lean_right", "right"] as const;

// Where an outlet leans, as a dot on a short scale from left to right.
function LeanMark({ lean }: { lean: Outlet["lean"] }) {
  const at = LEANS.indexOf(lean);
  return (
    <span className="inline-flex items-center gap-[3px]" title={LEAN_LABEL[lean]}>
      {LEANS.map((l, i) => (
        <span
          key={l}
          aria-hidden="true"
          className={i === at ? "size-[7px] bg-current" : "h-[3px] w-[5px] bg-current opacity-25"}
        />
      ))}
      <span className="sr-only">{LEAN_LABEL[lean]}</span>
    </span>
  );
}

const TIERS = [1, 2, 3] as const;
const TIER_SHORT: Record<Outlet["tier"], string> = {
  1: "Fact base",
  2: "Reputable",
  3: "Weaker record",
};

// Narrowing the outlets list by how much Verilo relies on an outlet and where it leans. Nothing
// chosen in a row means all of that row; each chip carries its mark, so the chips are the key.
function OutletFilters({
  tiers,
  leans,
  setTiers,
  setLeans,
}: {
  tiers: Outlet["tier"][];
  leans: Outlet["lean"][];
  setTiers: (v: Outlet["tier"][]) => void;
  setLeans: (v: Outlet["lean"][]) => void;
}) {
  const flip = <V,>(list: V[], v: V) =>
    list.includes(v) ? list.filter((x) => x !== v) : [...list, v];
  return (
    <div className="space-y-3">
      <div
        role="group"
        aria-label="Filter by reliability"
        className="flex flex-wrap items-center gap-2"
      >
        <span className="meta w-full shrink-0 sm:w-20">Reliability</span>
        {TIERS.map((t) => (
          <button
            key={t}
            type="button"
            className="chip chip-small"
            aria-pressed={tiers.includes(t)}
            onClick={() => setTiers(flip(tiers, t))}
          >
            <Reliability tier={t} />
            <span aria-hidden="true">{TIER_SHORT[t]}</span>
          </button>
        ))}
      </div>
      <div role="group" aria-label="Filter by lean" className="flex flex-wrap items-center gap-2">
        <span className="meta w-full shrink-0 sm:w-20">Lean</span>
        {LEANS.map((l) => (
          <button
            key={l}
            type="button"
            className="chip chip-small"
            aria-pressed={leans.includes(l)}
            onClick={() => setLeans(flip(leans, l))}
          >
            <LeanMark lean={l} />
            <span aria-hidden="true">{LEAN_LABEL[l]}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

function OutletRow({
  outlet: o,
  prefs,
  set,
}: {
  outlet: Outlet;
  prefs: PreferencesInput;
  set: (id: number, choice: "follow" | "hide") => void;
}) {
  return (
    // The same shape everywhere: the name with its labels under it, the two buttons on the right.
    <li className="flex items-center justify-between gap-4 py-2">
      <span className="min-w-0">
        <span className="block text-sm font-semibold">{o.name}</span>
        <span className="meta flex items-center gap-2.5">
          <span>{COUNTRY_LABEL[o.country] ?? o.country}</span>
          <Reliability tier={o.tier} />
          <LeanMark lean={o.lean} />
        </span>
      </span>
      <span className="flex shrink-0 gap-2">
        <button
          type="button"
          className="chip chip-small"
          aria-pressed={prefs.followSources.includes(o.id)}
          aria-label={`Follow ${o.name}`}
          onClick={() => set(o.id, "follow")}
        >
          <Check />
          Follow
        </button>
        <button
          type="button"
          className="chip chip-small"
          aria-pressed={prefs.hideSources.includes(o.id)}
          aria-label={`Hide ${o.name}`}
          onClick={() => set(o.id, "hide")}
        >
          <Check />
          Hide
        </button>
      </span>
    </li>
  );
}

function OutletsStep({
  outlets,
  prefs,
  setPrefs,
  mode,
}: StepProps & { outlets: Outlet[]; mode: Props["mode"] }) {
  // Grouped by region, in the order regions are offered.
  const byRegion = useMemo(() => {
    const order: string[] = [...REGIONS.map((r) => r.code), "international"];
    const groups = new Map<string, Outlet[]>();
    for (const o of outlets) groups.set(o.region, [...(groups.get(o.region) ?? []), o]);
    return [...groups.entries()].sort(([a], [b]) => order.indexOf(a) - order.indexOf(b));
  }, [outlets]);
  // Which regions are unfolded: the reader's chosen regions to start with, or all of them.
  const [open, setOpen] = useState<Set<string>>(
    () =>
      new Set(
        byRegion
          .map(([region]) => region)
          .filter((r) => prefs.regions.length === 0 || prefs.regions.includes(r)),
      ),
  );
  const [tiers, setTiers] = useState<Outlet["tier"][]>([]);
  const [leans, setLeans] = useState<Outlet["lean"][]>([]);
  const filtering = tiers.length > 0 || leans.length > 0;
  const matches = (o: Outlet) =>
    (!tiers.length || tiers.includes(o.tier)) && (!leans.length || leans.includes(o.lean));
  const shownRegions = byRegion
    .map(([region, list]) => [region, list.filter(matches)] as const)
    .filter(([, list]) => list.length > 0);
  const shownCount = shownRegions.reduce((n, [, list]) => n + list.length, 0);
  const allOpen = byRegion.length > 0 && byRegion.every(([region]) => open.has(region));
  if (!outlets.length) return <p className="text-ink-muted">Outlets aren’t available yet.</p>;
  const set = (id: number, choice: "follow" | "hide") =>
    setPrefs((p) => {
      const follow = p.followSources.filter((x) => x !== id);
      const hide = p.hideSources.filter((x) => x !== id);
      const was = choice === "follow" ? p.followSources : p.hideSources;
      if (!was.includes(id)) (choice === "follow" ? follow : hide).push(id);
      return { ...p, followSources: follow, hideSources: hide };
    });
  const popular = POPULAR_OUTLETS.map((name) => outlets.find((o) => o.name === name)).filter(
    (o): o is Outlet => o !== undefined,
  );
  const full = (
    <>
      <div className="mb-4 flex items-start justify-between gap-4">
        <p className="meta">
          Each outlet shows how much we rely on it and where it leans, the same for every reader.
          Choose below to narrow the list.
        </p>
        <button
          type="button"
          onClick={() => setOpen(allOpen ? new Set() : new Set(byRegion.map(([region]) => region)))}
          className="meta inline-flex min-h-11 shrink-0 cursor-pointer items-center gap-1.5 hover:text-ink"
        >
          <svg
            viewBox="0 0 12 12"
            aria-hidden="true"
            focusable="false"
            className={`size-2.5 transition-transform ${allOpen ? "" : "-rotate-90"}`}
          >
            <path d="M1.5 3.5h9L6 9z" fill="currentColor" />
          </svg>
          {allOpen ? "Collapse all" : "Expand all"}
        </button>
      </div>
      <OutletFilters tiers={tiers} leans={leans} setTiers={setTiers} setLeans={setLeans} />
      <p className="meta mt-3 mb-2" aria-live="polite">
        {filtering ? (
          <>
            {shownCount
              ? `Showing ${shownCount} of ${outlets.length} outlets.`
              : "No outlet matches both. Choose more in either row."}{" "}
            <button
              type="button"
              className="underline hover:text-ink"
              onClick={() => {
                setTiers([]);
                setLeans([]);
              }}
            >
              Show all
            </button>
          </>
        ) : (
          `All ${outlets.length} outlets, by region.`
        )}
      </p>
      {/* While filtering, every region with a match is open, so the matches are in view. */}
      {shownRegions.map(([region, list]) => (
        <details
          key={region}
          open={filtering || open.has(region)}
          onToggle={(e) => {
            const isOpen = e.currentTarget.open;
            setOpen((current) => {
              if (current.has(region) === isOpen) return current;
              const next = new Set(current);
              if (isOpen) next.add(region);
              else next.delete(region);
              return next;
            });
          }}
          className="border-t border-rule py-3"
        >
          <summary className="cursor-pointer font-semibold">
            {REGION_LABEL[region] ?? region}{" "}
            <span className="meta font-normal">({list.length})</span>
          </summary>
          <ul className="mt-2 xl:grid xl:grid-cols-2 xl:gap-x-10">
            {list.map((o) => (
              <OutletRow key={o.id} outlet={o} prefs={prefs} set={set} />
            ))}
          </ul>
        </details>
      ))}
    </>
  );
  if (mode !== "wizard" || !popular.length) return full;
  return (
    <>
      <p className="meta mb-3">
        Optional: every outlet is included unless you hide it. Here are some of the best known.
      </p>
      <ul className="border-t border-rule pt-2">
        {popular.map((o) => (
          <OutletRow key={o.id} outlet={o} prefs={prefs} set={set} />
        ))}
      </ul>
      <details className="mt-4 border-t border-rule pt-3">
        <summary className="cursor-pointer font-semibold">
          All {outlets.length} outlets, by region
        </summary>
        <div className="mt-3">{full}</div>
      </details>
    </>
  );
}

function BriefingStep({
  value,
  onChange,
}: {
  value: { enabled: boolean; sendHour: number };
  onChange: (v: { enabled: boolean; sendHour: number }) => void;
}) {
  return (
    <div className="space-y-5">
      <label className="flex cursor-pointer items-start gap-3">
        <input
          type="checkbox"
          role="switch"
          className="mt-1 size-5 accent-[var(--ink)]"
          checked={value.enabled}
          onChange={(e) => onChange({ ...value, enabled: e.target.checked })}
        />
        <span>
          <span className="font-semibold">Yes, email me a daily briefing</span>
          <span className="meta block">The first one comes tomorrow.</span>
        </span>
      </label>
      {value.enabled ? (
        <div>
          <label htmlFor="wizard-briefing-hour" className="font-semibold">
            Time
          </label>
          <select
            id="wizard-briefing-hour"
            className="field mt-1 block w-full max-w-48"
            value={value.sendHour}
            onChange={(e) => onChange({ ...value, sendHour: Number(e.target.value) })}
          >
            {HOURS.map((h) => (
              <option key={h} value={h}>
                {hourLabel(h)}
              </option>
            ))}
          </select>
          <p className="meta mt-1">
            In your own time zone (
            {Intl.DateTimeFormat().resolvedOptions().timeZone.replace(/_/g, " ")}).
          </p>
        </div>
      ) : null}
    </div>
  );
}

function ShowStep({ prefs, setPrefs }: StepProps) {
  const options = [
    {
      key: "showOpinion" as const,
      label: "Opinion pieces",
      help: "Columns, editorials and reviews, always marked Opinion.",
    },
    {
      key: "showTier3" as const,
      label: "Outlets with a weaker record",
      help: "Outlets with a weaker accuracy record. Always marked, never used for summaries.",
    },
  ];
  return (
    <div className="space-y-4">
      {options.map((o) => (
        <label key={o.key} className="flex cursor-pointer items-start gap-3">
          <input
            type="checkbox"
            role="switch"
            className="mt-1 size-5 accent-[var(--ink)]"
            checked={prefs[o.key]}
            onChange={(e) => setPrefs((p) => ({ ...p, [o.key]: e.target.checked }))}
          />
          <span>
            <span className="font-semibold">{o.label}</span>
            <span className="meta block">{o.help}</span>
          </span>
        </label>
      ))}
    </div>
  );
}
