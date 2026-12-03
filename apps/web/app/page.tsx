import Link from "next/link";
import { Suspense, type ReactNode } from "react";
import { FrontPage } from "@/components/front-page";
import { OwnItems } from "@/components/own-items";
import { getReader } from "@/lib/auth";
import { FollowBlocks } from "@/components/follow-blocks";
import { isPersonal, NO_PREFERENCES, rank, rankTopic } from "@/lib/feed";
import { arrange, TOPIC_BLOCKS, type Block } from "@/lib/follows";
import { followBlocks, myFollows } from "@/lib/follows-db";
import { cacheStories, candidateCards, topicNames, topics } from "@/lib/news";
import { ownItems, ownSources } from "@/lib/own-sources-db";
import { toRanking } from "@/lib/preferences";
import { loadPreferences } from "@/lib/reader-preferences";
import { shouldRemind, trialLine } from "@/lib/trial";
import { cachedTime, requestTime } from "@/lib/request-time";

// The front page. Everyone first gets the general page, ranked without preferences and cached,
// so it arrives in the static shell at once. A reader who has set up their preferences then gets
// their own ranking streamed in its place.
export default function Home() {
  return (
    <>
      <h1 className="sr-only">Today’s front page</h1>
      <Suspense fallback={<GeneralFront />}>
        <ReaderFront />
      </Suspense>
    </>
  );
}

async function GeneralFront() {
  "use cache";
  cacheStories();
  const [cards, names] = await Promise.all([candidateCards(), topicNames()]);
  const now = cachedTime();
  return (
    <>
      <Invite />
      <FrontPage
        page={rank(cards, NO_PREFERENCES, now, { topicNames: names })}
        topicNames={names}
        now={now}
        personal={false}
        since
      />
    </>
  );
}

async function ReaderFront() {
  const reader = await getReader();
  if (!reader) return <GeneralFront />;
  const saved = await loadPreferences(reader.id);
  const mine = await myFollows();
  if (!saved.onboarded && !mine.length) return <GeneralFront />;

  const [cards, names, now, own, items, named, topicList] = await Promise.all([
    candidateCards(),
    topicNames(),
    requestTime(),
    ownSources(),
    ownItems(FROM_YOURS),
    followBlocks(mine),
    topics(),
  ]);
  const prefs = toRanking(saved.input);
  const personal = isPersonal(prefs) || mine.length > 0;
  const ranked = rank(cards, prefs, now, { topicNames: names });
  // After the lead and its three: a block for each thing followed, then for the first topics.
  const ofTopics: Block[] = prefs.followTopics.slice(0, TOPIC_BLOCKS).flatMap((id) => {
    const topic = topicList.find((t) => t.id === id);
    if (!topic) return [];
    const stories = rankTopic(cards, id, prefs, now, names).top.map((r) => ({
      id: r.card.id,
      headline: r.headline,
      outlets: r.outlets,
      updated: r.card.last_published_at,
    }));
    return [{ key: `t${id}`, label: topic.name, href: `/topic/${topic.slug}`, stories }];
  });
  const first = ranked.top.slice(0, 4);
  const follows = arrange([...named, ...ofTopics], new Set(first.map((r) => r.card.id)));
  const rest = ranked.top.slice(4).filter((r) => !follows.used.has(r.card.id));
  const page = follows.blocks.length
    ? {
        top: [...first, ...rest].slice(0, WITH_BLOCKS),
        alsoImportant: ranked.alsoImportant.filter((r) => !follows.used.has(r.card.id)),
      }
    : ranked;
  return (
    <>
      {shouldRemind(reader.trial) ? <TrialNotice line={trialLine(reader.trial)!} /> : null}
      <FrontPage
        page={page}
        topicNames={names}
        now={now}
        personal={personal}
        since
        follows={<FollowBlocks blocks={follows.blocks} quiet={follows.quiet} now={now} />}
        extra={
          own.sources.length && items.length ? (
            <FromYourSources>
              <OwnItems items={items} sources={own.sources} now={now} />
            </FromYourSources>
          ) : null
        }
      />
    </>
  );
}

const FROM_YOURS = 5;
// Stories in the main list when blocks of what the reader follows are on the page too.
const WITH_BLOCKS = 16;

// The reader's own sources, apart from Verilo's stories and said to be unchecked.
function FromYourSources({ children }: { children: ReactNode }) {
  return (
    <section aria-labelledby="yours-title" className="border-b border-rule py-8">
      <h2 id="yours-title" className="kicker">
        From your sources
      </h2>
      <p className="meta mt-1">Feeds and channels you added. Verilo doesn’t check them.</p>
      <div className="mt-4">{children}</div>
      <p className="mt-2 text-sm">
        <Link href="/your-sources">Everything from your sources</Link>
      </p>
    </section>
  );
}

// Near the end of the free trial, and after it: one quiet line, never a wall.
function TrialNotice({ line }: { line: string }) {
  return (
    <aside aria-label="Your free trial" className="mb-8 border-y border-rule py-4 text-sm">
      {line} <Link href="/preferences">Your account</Link>
    </aside>
  );
}

// The same for visitors and for readers who haven't set up yet, so swapping one page for the
// other never moves the layout.
function Invite() {
  return (
    <aside
      aria-label="Make this front page yours"
      className="mb-8 flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-y border-rule py-4"
    >
      <p className="text-sm">
        <span className="font-semibold">Make this front page yours.</span>{" "}
        <span className="text-ink-muted">
          Choose topics, places and outlets in under a minute.{" "}
          <Link href="/about">How it works</Link>
        </span>
      </p>
      <Link href="/welcome" className="button">
        Get started
      </Link>
    </aside>
  );
}
