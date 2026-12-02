// A redirect to a path on this site. The address is left relative, so the browser stays on the
// address the reader opened: behind a proxy the server knows only its own (localhost). Characters
// a header can't carry are encoded; nothing else changes, so the path can't turn into another site's.
export function redirectTo(path: string, status: 303 | 307 = 303): Response {
  const location = path.replace(/[^\x21-\x7e]/gu, (c) => encodeURIComponent(c.toWellFormed()));
  return new Response(null, { status, headers: { Location: location } });
}
