import { expect, test } from "vitest";
import { redirectTo } from "@/lib/redirect";

test("redirects stay relative, with characters a header can't carry encoded", () => {
  const at = (path: string) => redirectTo(path).headers.get("location");
  expect(at("/welcome?x=1&y=%20")).toBe("/welcome?x=1&y=%20");
  expect(at("/topic/é ☂")).toBe("/topic/%C3%A9%20%E2%98%82");
  expect(at("/..//evil.example")).toBe("/..//evil.example");
  expect(redirectTo("/a").status).toBe(303);
});
