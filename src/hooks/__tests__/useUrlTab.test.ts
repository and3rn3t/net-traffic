import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useUrlTab } from '../useUrlTab';

const TABS = ['dashboard', 'analytics'] as const;

describe('useUrlTab', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.history.replaceState({}, '', '/');
  });

  it('adds one history entry when the same tab is selected twice in a row', () => {
    const pushState = vi.spyOn(window.history, 'pushState');
    const { result } = renderHook(() => useUrlTab(TABS, 'dashboard'));

    // Radix Tabs reports one click twice: on mousedown, then on focus.
    act(() => {
      result.current[1]('analytics');
      result.current[1]('analytics');
    });

    expect(result.current[0]).toBe('analytics');
    expect(window.location.search).toBe('?tab=analytics');
    expect(pushState).toHaveBeenCalledTimes(1);
  });

  it('follows the URL on popstate', () => {
    const { result } = renderHook(() => useUrlTab(TABS, 'dashboard'));
    act(() => result.current[1]('analytics'));
    act(() => {
      window.history.replaceState({}, '', '/');
      window.dispatchEvent(new PopStateEvent('popstate'));
    });
    expect(result.current[0]).toBe('dashboard');
  });
});
