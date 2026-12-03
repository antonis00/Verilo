"use client";

import { useActionState, useState } from "react";
import { attempt } from "@/lib/attempt";
import { requestSignInLink, type SignInState } from "./actions";

const INITIAL: SignInState = { status: "idle" };

export function SignInForm() {
  // "Use another address" starts the form afresh.
  const [round, setRound] = useState(0);
  return <Form key={round} again={() => setRound(round + 1)} />;
}

async function send(previous: SignInState, form: FormData): Promise<SignInState> {
  const result = await attempt(() => requestSignInLink(previous, form));
  return "status" in result
    ? result
    : { status: "error", message: result.message, email: String(form.get("email") ?? "") };
}

function Form({ again }: { again: () => void }) {
  const [state, action, pending] = useActionState(send, INITIAL);

  if (state.status === "sent") {
    return (
      <div role="status" className="border-t border-rule pt-6">
        <h2 className="text-xl">Check your inbox</h2>
        <p className="mt-3">
          We sent a sign-in link to <strong className="font-semibold">{state.email}</strong>. It
          works once and expires in an hour.
        </p>
        <p className="meta mt-3">Nothing there after a few minutes? Check your spam folder.</p>
        <form action={action} className="mt-5 flex flex-wrap gap-3">
          <input type="hidden" name="email" value={state.email} />
          <button type="submit" className="button button-secondary" disabled={pending}>
            {pending ? "Sending…" : "Send it again"}
          </button>
          <button type="button" className="button button-secondary" onClick={again}>
            Use another address
          </button>
        </form>
      </div>
    );
  }

  const error = state.status === "error" ? state.message : null;

  return (
    <form action={action} noValidate className="space-y-4">
      <div>
        <label htmlFor="email" className="block text-sm font-semibold">
          Email address
        </label>
        <input
          id="email"
          name="email"
          type="email"
          autoComplete="email"
          inputMode="email"
          required
          defaultValue={state.status === "error" ? state.email : ""}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? "email-error" : undefined}
          className="field mt-2"
        />
        <p id="email-error" aria-live="polite" className="mt-2 min-h-5 text-sm text-accent">
          {error}
        </p>
      </div>
      <button type="submit" className="button w-full" disabled={pending}>
        {pending ? "Sending…" : "Email me a sign-in link"}
      </button>
    </form>
  );
}
