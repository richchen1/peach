import { createRoot, type Root } from 'react-dom/client';
import { QueryClientProvider } from '@tanstack/react-query';

import { queryClient } from '../query';
import { AnimePageHeader } from './anime-page';

let headerRoot: Root | null = null;

/** 将共享的动漫页头（馆藏／系列页签与规则编辑器）挂载到 `#animeLibraryHeader`。 */
export function mountAnimeHeader(navigate: (path: string) => void, onRulesSaved?: () => void): void {
  const host = document.getElementById('animeLibraryHeader');
  if (!host || headerRoot) return;
  headerRoot = createRoot(host);
  headerRoot.render(
    <QueryClientProvider client={queryClient}>
      <AnimePageHeader navigate={navigate} onRulesSaved={onRulesSaved} />
    </QueryClientProvider>,
  );
}
