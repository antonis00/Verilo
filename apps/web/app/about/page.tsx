import Link from "next/link";

import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "How it works",
  description:
    "One story per event, summaries that cite their sources, outlets you can see and choose, and a front page that ends.",
};

// What Verilo is and what it never does. Linked from the footer and the front page invitation.

const PRINCIPLES = [
  {
    kicker: "Sources",
    title: "Outlets you can see and choose",
    body: "Every story shows which outlets cover it and where each one leans. Follow the ones you trust, hide the ones you don't.",
  },
  {
    kicker: "Checked",
    title: "Summaries that cite their sources",
    body: "A summary is written only when several reputable outlets from different leanings report the event, and a second model checks every line against them first.",
  },
  {
    kicker: "Finite",
    title: "A front page that ends",
    body: "Your stories for the day, then “You’re caught up”. No endless scroll, no autoplay, no ads, no distractions: the design is plain and calm on purpose, so the news is what you notice.",
  },
];

export default function AboutPage() {
  return (
    <>
      <section
        aria-labelledby="lead-title"
        className="grid gap-8 border-b border-rule pb-10 md:grid-cols-12 md:gap-10"
      >
        <div className="md:col-span-8">
          <p className="kicker">How it works</p>
          <h1 id="lead-title" className="mt-3 text-3xl md:text-4xl">
            One story per event, not ten copies of the same article
          </h1>
          <p className="mt-5 max-w-prose text-lg text-ink-muted">
            Verilo gathers the news from public broadcasters, major papers and news sites around the
            world, groups the articles that report the same event, and gives you one page for each
            story: the facts so far, and a link to every outlet’s version.
          </p>
          <div className="mt-7 flex flex-wrap gap-3">
            <Link href="/welcome" className="button">
              Make the front page yours
            </Link>
            <Link href="/" className="button button-secondary">
              Read today’s front page
            </Link>
          </div>
        </div>

        <aside
          aria-labelledby="promise-title"
          className="border-t border-rule pt-6 md:col-span-4 md:border-t-0 md:border-l md:pt-0 md:pl-8"
        >
          <h2 id="promise-title" className="text-xl">
            What we never do
          </h2>
          <ul className="mt-4 space-y-3 text-sm">
            <li className="border-b border-rule pb-3">
              Republish articles. You get the headline, a short excerpt and a link to the publisher.
            </li>
            <li className="border-b border-rule pb-3">
              Summarise opinion pieces as if they were facts.
            </li>
            <li>Add a fact that no source reports.</li>
          </ul>
        </aside>
      </section>

      <section aria-label="Principles" className="grid gap-8 pt-8 md:grid-cols-3 md:gap-0">
        {PRINCIPLES.map((p, i) => (
          <article
            key={p.kicker}
            className={
              i === 0
                ? "md:pr-8"
                : "border-t border-rule pt-8 md:border-t-0 md:border-l md:px-8 md:pt-0 last:md:pr-0"
            }
          >
            <p className="kicker">{p.kicker}</p>
            <h2 className="mt-2 text-xl">{p.title}</h2>
            <p className="mt-3 text-ink-muted">{p.body}</p>
          </article>
        ))}
      </section>

      <div className="mt-12 grid gap-10 border-t-[3px] border-double border-ink pt-8 md:grid-cols-2 md:gap-12">
        <section aria-labelledby="ratings">
          <h2 id="ratings" className="scroll-mt-6 text-xl">
            What the labels mean
          </h2>
          <p className="mt-3 text-ink-muted">
            Verilo’s editor sets these labels. They are our judgement, not facts about an outlet.{" "}
            <Link href="/outlets">Every outlet’s labels and the reason for them</Link>.
          </p>
          <dl className="mt-4 space-y-3">
            <div>
              <dt className="font-semibold">Fact base</dt>
              <dd className="text-ink-muted">
                Mostly public broadcasters and news agencies with a duty to be fair. A summary needs
                at least one.
              </dd>
            </div>
            <div>
              <dt className="font-semibold">Reputable</dt>
              <dd className="text-ink-muted">
                Their news reporting is generally reliable. Summaries may use it.
              </dd>
            </div>
            <div>
              <dt className="font-semibold">Lower reliability</dt>
              <dd className="text-ink-muted">
                Shown with this label and never used in a summary. You can hide them all in
                Preferences.
              </dd>
            </div>
            <div>
              <dt className="font-semibold">Left, Lean left, Centre, Lean right, Right</dt>
              <dd className="text-ink-muted">
                Where an outlet’s news reporting leans, on the US and UK scale. For outlets
                elsewhere this is only a rough guide. If an outlet is owned or paid for by a state,
                its reason says so.
              </dd>
            </div>
          </dl>
        </section>

        <section aria-labelledby="order">
          <h2 id="order" className="text-xl">
            How stories are ordered
          </h2>
          <ul className="mt-3 list-disc space-y-2 pl-5 text-ink-muted">
            <li>Stories that more outlets report come first, and newer ones beat older ones.</li>
            <li>Reports from more reliable outlets count a little more.</li>
            <li>
              With an account, the topics, outlets and places you chose move their stories up. Each
              card says why it is there.
            </li>
            <li>
              No more than three stories on one topic are in the first ten, and “Also important
              today” shows big stories outside your choices.
            </li>
            <li>Nobody can pay to be on the page, and what you read doesn’t change the order.</li>
          </ul>
        </section>

        <section aria-labelledby="grouping">
          <h2 id="grouping" className="text-xl">
            How a story is made
          </h2>
          <p className="mt-3 text-ink-muted">
            A computer compares the headlines and excerpts of new articles and puts those on the
            same event together. It is sometimes wrong: an article can land in the wrong story, or
            one event can become two stories. A story stays open for three days; later news starts a
            new one that links back to it. The headline comes from one of the outlets.
          </p>
        </section>

        <section aria-labelledby="summaries">
          <h2 id="summaries" className="text-xl">
            How a summary is made
          </h2>
          <p className="mt-3 text-ink-muted">
            An AI model writes it from the outlets’ headlines and excerpts only. Programs check that
            every number, name, date and quotation is in the reports it cites, and a different AI
            model checks every point. A summary that fails isn’t shown. Mistakes still get through,
            so every point links to its reports, and you can report a mistake under any story. Wrong
            summaries are removed and listed in <Link href="/corrections">Corrections</Link>.
          </p>
          <p className="mt-3 text-ink-muted">
            A story has no summary when too few reliable outlets report it, when they all lean the
            same way, when a summary failed its checks, or when it is still waiting its turn.
          </p>
        </section>
      </div>
    </>
  );
}
