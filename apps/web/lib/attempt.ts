// Runs a server action so that a lost connection is a message in place, not a crash of the page.
// Errors Next.js throws on purpose (a redirect) pass through.
export const NO_CONNECTION = "No connection just now. Check it and try again.";

export async function attempt<T>(
  action: () => Promise<T>,
): Promise<T | { ok: false; message: string }> {
  try {
    return await action();
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) {
      if (String(error.digest).startsWith("NEXT_")) throw error;
    }
    return { ok: false, message: NO_CONNECTION };
  }
}
