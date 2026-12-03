import Link from "next/link";

// The account bar's bookmark: the reader's saved stories.
export function SavedLink() {
  return (
    <Link
      href="/saved"
      aria-label="Saved stories"
      title="Saved stories"
      className="quiet-link inline-flex size-11 items-center justify-center"
    >
      <svg
        aria-hidden="true"
        focusable="false"
        viewBox="0 0 24 24"
        className="size-[1.15rem]"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M6 3h12v18l-6-4.5L6 21z" />
      </svg>
    </Link>
  );
}
