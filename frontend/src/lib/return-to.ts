// The OAuth consent page (/connect) can be reached signed out: remember it
// across the sign-in, then go back there instead of the dashboard.
const KEY = "returnTo";

export function rememberReturnTo(path: string) {
  try {
    if (path.startsWith("/connect?")) sessionStorage.setItem(KEY, path);
  } catch {
    // Storage blocked: the user lands on the dashboard and starts again from Claude.
  }
}

export function takeReturnTo(fallback: string): string {
  try {
    const path = sessionStorage.getItem(KEY);
    sessionStorage.removeItem(KEY);
    if (path && path.startsWith("/connect?")) return path;
  } catch {
    // ignore, as above
  }
  return fallback;
}
