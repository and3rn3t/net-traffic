import type { ReactNode } from 'react';
import { LoginForm } from '@/components/LoginForm';
import { Card } from '@/components/ui/card';
import { useAuth } from '@/contexts/AuthContext';
import { API_CONFIG } from '@/hooks/useApiConfig';

/** Shows the dashboard only when signed in: the backend answers nothing else. Mock data needs no login. */
export function LoginGate({ children }: { readonly children: ReactNode }) {
  const { isAuthenticated, isLoading } = useAuth();

  if (!API_CONFIG.USE_REAL_API || isAuthenticated) return children;

  if (isLoading) {
    return (
      <main className="flex min-h-screen items-center justify-center">
        <p className="text-muted-foreground" role="status">
          Checking your login...
        </p>
      </main>
    );
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-background p-4 text-foreground">
      <Card className="w-full max-w-sm p-6">
        <div>
          <h1 className="text-xl font-bold tracking-tight">NetInsight</h1>
          <p className="text-sm text-muted-foreground">Sign in to see your network.</p>
        </div>
        <LoginForm />
      </Card>
    </main>
  );
}
