import { Component, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  componentDidCatch(): void {
    // Error details intentionally suppressed from user-visible DOM and verbose console leaks.
  }

  render() {
    if (this.state.hasError) {
      return (
        <main className="flex min-h-screen items-center justify-center bg-background px-4 text-foreground">
          <Card className="w-full max-w-md border-danger/30">
            <CardContent className="space-y-4 pt-6 text-center">
              <h1 className="text-lg font-semibold">Something went wrong</h1>
              <p className="text-sm text-muted-foreground">
                An unexpected rendering error occurred. Reload the page or return to the home view.
              </p>
              <div className="flex items-center justify-center gap-3">
                <Button
                  type="button"
                  onClick={() => window.location.reload()}
                >
                  Reload page
                </Button>
                <Button asChild variant="outline">
                  <a href="/">Go home</a>
                </Button>
              </div>
            </CardContent>
          </Card>
        </main>
      );
    }

    return this.props.children;
  }
}
