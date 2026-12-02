import type { EmailOtpType } from "@supabase/supabase-js";
import type { NextRequest } from "next/server";
import { redirectTo } from "@/lib/redirect";
import { createClient } from "@/lib/supabase/server";
import { safeNext } from "@/lib/safe-next";

// The link in the sign-in email lands here. Opening it (GET) only shows a "Continue" page: email
// security scanners open links on their own and would use up the one-time link, and a link
// that signs in on GET lets someone sign a victim into the attacker's account. The button POSTs
// back here, from our own page, and verifying the token hash on the server sets the session
// cookie, so the link works even when it opens in another browser than the one that asked.
const LINK_TYPES: EmailOtpType[] = ["email", "magiclink", "signup"];

function originHost(origin: string): string | null {
  try {
    return new URL(origin).host;
  } catch {
    return null;
  }
}

export function GET(request: NextRequest) {
  return redirectTo(`/auth/continue${request.nextUrl.search}`);
}

export async function POST(request: NextRequest) {
  // Only from our own "Continue" page: the address the browser asked for (Host), which another
  // site's page can't change, and not the server's own, which differs behind a proxy.
  const origin = request.headers.get("origin");
  if (origin && originHost(origin) !== request.headers.get("host")) {
    return redirectTo("/sign-in?error=link");
  }
  const form = await request.formData();
  const tokenHash = String(form.get("token_hash") ?? "") || null;
  const type = (String(form.get("type") ?? "") || null) as EmailOtpType | null;
  const asked = String(form.get("next") ?? "") || null;

  if (tokenHash && type && LINK_TYPES.includes(type)) {
    const supabase = await createClient();
    const { error } = await supabase.auth.verifyOtp({ type, token_hash: tokenHash });
    if (!error) {
      // Where the link asked to go; otherwise new readers set up first, returning readers go
      // straight to their front page. (Row-level security returns only this reader's row.)
      let next = asked ? safeNext(asked) : null;
      if (!next) {
        const { data } = await supabase
          .from("reader_preferences")
          .select("onboarded_at")
          .maybeSingle();
        next = data?.onboarded_at ? "/" : "/welcome";
      }
      return redirectTo(next);
    }
    console.error("sign-in link rejected", { status: error.status, code: error.code });
  }

  return redirectTo("/sign-in?error=link");
}
