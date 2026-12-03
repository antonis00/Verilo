import Link from "next/link";

// The account bar's clipboard, for editors only: the Desk.
export function DeskLink() {
  return (
    <Link
      href="/desk"
      aria-label="Desk"
      title="Desk"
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
        <path d="M9 4H6v17h12V4h-3" />
        <path d="M9 2.5h6v3.5H9z" />
        <path d="M9 11h6M9 15.5h6" />
      </svg>
    </Link>
  );
}
