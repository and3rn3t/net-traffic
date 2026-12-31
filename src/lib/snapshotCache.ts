/**
 * Generic localStorage snapshot cache used to instantly paint the dashboard
 * on reload with last-known data while a fresh fetch runs in the background.
 */
export const SNAPSHOT_KEYS = {
  core: 'netinsight_snapshot_core',
  analytics: 'netinsight_snapshot_analytics',
} as const;

const SNAPSHOT_MAX_AGE_MS = 15 * 60 * 1000;

export function loadSnapshot<T>(key: string): (T & { timestamp: number }) | null {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as T & { timestamp: number };
    if (!parsed.timestamp || Date.now() - parsed.timestamp > SNAPSHOT_MAX_AGE_MS) return null;
    return parsed;
  } catch {
    return null;
  }
}

export function saveSnapshot<T extends object>(key: string, data: T): void {
  try {
    localStorage.setItem(key, JSON.stringify({ ...data, timestamp: Date.now() }));
  } catch {
    // Best-effort only (private browsing / quota exceeded) - never block on this.
  }
}

/** Remove every snapshot: they hold devices and flows, which must not outlive the login. */
export function clearSnapshots(): void {
  try {
    for (const key of Object.values(SNAPSHOT_KEYS)) localStorage.removeItem(key);
  } catch {
    // Storage is unavailable, so there is nothing stored either.
  }
}
