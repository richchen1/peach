import { createRoot, type Root } from 'react-dom/client';
import { QueryClientProvider } from '@tanstack/react-query';

import { queryClient } from '../query';
import { MoviePageHeader } from './movie-page';

let headerRoot: Root | null = null;

/** 将共享的电影页头挂载到 `#movieLibraryHeader`。 */
export function mountMovieHeader(navigate: (path: string) => void, onRulesSaved?: () => void): void {
  const host = document.getElementById('movieLibraryHeader');
  if (!host || headerRoot) return;
  headerRoot = createRoot(host);
  headerRoot.render(
    <QueryClientProvider client={queryClient}>
      <MoviePageHeader navigate={navigate} onRulesSaved={onRulesSaved} />
    </QueryClientProvider>,
  );
}
