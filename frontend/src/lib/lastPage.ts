/** The last page shown before a device page, so the device page can link back to it (any list, with its filters). */
const KEY = "okp.lastPage";
const DEVICE_PAGE = /^\/assets\/[^/]+$/;

/** Only portal-internal paths: one leading slash, no scheme or protocol-relative URL, bounded length. */
export const isInternalPath = (v: string) => v.length <= 4096 && v.startsWith("/") && !v.startsWith("//") && !v.includes("\\");

export function rememberPage(pathname: string, search: string) {
  if (DEVICE_PAGE.test(pathname) || pathname === "/login") return;
  try { window.sessionStorage.setItem(KEY, pathname + search); } catch { /* convenience only */ }
}

export function lastPage(): string {
  try {
    const v = window.sessionStorage.getItem(KEY) ?? "";
    return isInternalPath(v) ? v : "";
  } catch { return ""; }
}
