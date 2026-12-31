import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LoginGate } from '@/components/LoginGate';
import { AuthProvider, useAuth } from '@/contexts/AuthContext';
import { apiClient } from '@/lib/api';
import { SNAPSHOT_KEYS, saveSnapshot } from '@/lib/snapshotCache';

const USER = { id: '1', username: 'matt', role: 'admin', disabled: false };

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status });
}

function Dashboard() {
  const { logout } = useAuth();
  return <button onClick={logout}>dashboard</button>;
}

function renderGate() {
  return render(
    <AuthProvider>
      <LoginGate>
        <Dashboard />
      </LoginGate>
    </AuthProvider>
  );
}

function signIn(password: string) {
  fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'matt' } });
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: password } });
  fireEvent.click(screen.getByRole('button', { name: 'Sign In' }));
}

describe('LoginGate', () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubEnv('VITE_USE_REAL_API', 'true');
    vi.stubGlobal('fetch', fetchMock);
    fetchMock.mockReset();
    apiClient.setAuthToken(null);
    localStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    apiClient.setAuthToken(null);
  });

  it('shows mock data without a login', () => {
    vi.stubEnv('VITE_USE_REAL_API', 'false');
    renderGate();
    expect(screen.getByText('dashboard')).toBeInTheDocument();
  });

  it('asks for a login, and requests no data before it', () => {
    renderGate();
    expect(screen.queryByText('dashboard')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Password')).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('opens the dashboard after signing in, and forgets the data after signing out', async () => {
    fetchMock.mockImplementation(async url =>
      String(url).endsWith('/login')
        ? json({ access_token: 'a.b.c', token_type: 'bearer' })
        : json(USER)
    );
    renderGate();
    signIn('secret');

    const dashboard = await screen.findByText('dashboard');
    saveSnapshot(SNAPSHOT_KEYS.core, { devices: ['private'] });
    fireEvent.click(dashboard);

    expect(screen.getByLabelText('Password')).toBeInTheDocument();
    expect(localStorage.getItem(SNAPSHOT_KEYS.core)).toBeNull();
    expect(apiClient.getAuthToken()).toBeNull();
  });

  it('says why a login failed', async () => {
    fetchMock.mockResolvedValue(json({ detail: 'Incorrect username or password' }, 401));
    renderGate();
    signIn('wrong');
    expect(await screen.findByText('Incorrect username or password')).toBeInTheDocument();
  });

  it('returns to the login when the session has expired', async () => {
    apiClient.setAuthToken('a.b.c');
    fetchMock.mockResolvedValueOnce(json(USER));
    renderGate();
    await screen.findByText('dashboard');

    fetchMock.mockResolvedValue(json({ detail: 'expired' }, 401));
    await expect(apiClient.getDevices()).rejects.toThrow('401');
    await waitFor(() => expect(screen.getByLabelText('Password')).toBeInTheDocument());
  });
});

describe('the token on other channels', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    apiClient.setAuthToken(null);
  });

  it('goes to the WebSocket as a subprotocol, never in the URL', () => {
    const opened: unknown[][] = [];
    vi.stubGlobal(
      'WebSocket',
      class {
        static OPEN = 1;
        readyState = 0;
        constructor(...args: unknown[]) {
          opened.push(args);
        }
        close() {}
      }
    );
    apiClient.setAuthToken('a.b.c');
    apiClient.connectWebSocket(() => {})();
    expect(opened).toEqual([[expect.stringMatching(/\/ws$/), ['netinsight', 'bearer.a.b.c']]]);
  });

  it('goes with an export', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response('', { status: 500 }));
    vi.stubGlobal('fetch', fetchMock);
    apiClient.setAuthToken('a.b.c');
    await expect(apiClient.exportFlows('csv')).rejects.toThrow('Export failed');
    expect(fetchMock.mock.calls[0][1]?.headers).toMatchObject({ Authorization: 'Bearer a.b.c' });
  });
});
