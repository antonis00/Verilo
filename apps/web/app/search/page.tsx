import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { SearchForm } from "@/components/search-form";
import { FollowButton } from "@/components/follow-button";
import { getReader } from "@/lib/auth";
import { cleanQuery, sameQuery } from "@/lib/follows";
import { myFollows } from "@/lib/follows-db";
import { searchStories, type SearchSort } from "@/lib/news";
import { requestTime } from "@/lib/request-time";
import { ago } from "@/lib/sources";

export const metadata: Metadata = { title: "Search", robots: { index: false } };

// Search the stories of the last weeks by the words in their headlines and excerpts.
export default function SearchPage({ searchParams }: PageProps<"/search">) {
  return (
    <div className="py-6 md:py-10">
      <h1 className="text-2xl md:text-3xl">Search</h1>
      <div className="max-w-3xl">
        <SearchForm />
      </div>
      <Suspense fallback={null}>
        <Results searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function Results({ searchParams }: Pick<PageProps<"/search">, "searchParams">) {
  const params = await searchParams;
  const raw = params.q;
  const query = (Array.isArray(raw) ? raw[0] : raw)?.trim().slice(0, 200) ?? "";
  if (!query) {
    return <p className="meta mt-4">Search every story Verilo has grouped, by any word.</p>;
  }
  const sort: SearchSort = params.sort === "newest" ? "newest" : "best";
  const [{ results, instead }, now, reader] = await Promise.all([
    searchStories(query, sort),
    requestTime(),
    getReader(),
  ]);
  // Following a misspelt word would find nothing: the spelling found is offered instead.
  const words = cleanQuery(instead?.how === "spelling" ? instead.query : query);
  const follows = reader ? await myFollows() : [];
  const following = follows.some((f) => f.query && words && sameQuery(f.query, words));
  const link = (to: SearchSort) =>
    `/search?q=${encodeURIComponent(query)}${to === "newest" ? "&sort=newest" : ""}`;
  const many = sort === "newest" ? "The 30 newest" : "The 30 best";
  const count = results.length === 30 ? many : String(results.length);
  return (
    <>
      <p className="meta mt-4" role="status">
        {instead?.how === "spelling"
          ? `Nothing for “${query}”. Showing stories for “${instead.query}”.`
          : instead
            ? "No story has all of these words. Showing stories with any of them."
            : results.length
              ? `${count} ${results.length === 1 ? "story" : "stories"} for “${query}”`
              : `No stories for “${query}”. Try fewer or other words.`}
      </p>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
        {results.length > 1 ? (
          <nav aria-label="Order" className="flex gap-4">
            {(
              [
                ["best", "Best match"],
                ["newest", "Newest"],
              ] as const
            ).map(([to, label]) => (
              <Link
                key={to}
                href={link(to)}
                aria-current={sort === to ? "true" : undefined}
                className={`inline-flex min-h-11 items-center text-sm ${sort === to ? "font-semibold no-underline" : ""}`}
              >
                {label}
              </Link>
            ))}
          </nav>
        ) : (
          <span />
        )}
        {words ? (
          reader ? (
            <FollowButton key={words} query={words} label={`“${words}”`} following={following} />
          ) : (
            <Link
              href={`/sign-in?next=${encodeURIComponent(link(sort))}`}
              className="inline-flex min-h-11 items-center text-sm"
            >
              Sign in to follow “{words}”
            </Link>
          )
        ) : null}
      </div>
      <ol className="mt-6 grid border-b border-rule md:grid-cols-2 md:gap-x-10 xl:grid-cols-3">
        {results.map((r) => (
          <li key={r.id} className="border-t border-rule py-5">
            <h2 className="text-lg leading-snug md:text-xl">
              <Link href={`/story/${r.id}`} className="quiet-link">
                {r.title}
              </Link>
            </h2>
            {r.line ? <p className="mt-2 line-clamp-3 text-sm text-ink-muted">{r.line}</p> : null}
            <p className="meta mt-1">
              {r.outlet_count} {r.outlet_count === 1 ? "outlet" : "outlets"} · updated{" "}
              <time dateTime={r.last_published_at}>{ago(r.last_published_at, now)}</time>
            </p>
          </li>
        ))}
      </ol>
    </>
  );
}
