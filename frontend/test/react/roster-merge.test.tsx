import { act } from 'react';
import { QueryClientProvider } from '@tanstack/react-query';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { apiGet, apiSend } from '../../src/api';
import { t } from '../../src/i18n';
import type { IndexPerson } from '../../src/react/index/index-data';
import { RosterDock } from '../../src/react/index/roster-selection';
import { toastHost } from '../../src/react/index/tag-operations';
import { queryClient } from '../../src/react/query';

vi.mock('../../src/api', () => ({
  apiGet: vi.fn(),
  apiSend: vi.fn(),
  errorMessage: (cause: unknown) => (cause instanceof Error ? cause.message : String(cause)),
}));

let root: Root | null = null;
const host = document.createElement('div');
document.body.appendChild(host);

afterEach(async () => {
  if (root) {
    await act(async () => { root?.unmount() });
    root = null;
  }
  queryClient.clear();
  vi.clearAllMocks();
  vi.restoreAllMocks();
});

const seriesA: IndexPerson = { entity_id: 1, entity_kind: 'series', k: '系列甲', n: 5 };
const seriesB: IndexPerson = { entity_id: 2, entity_kind: 'series', k: '系列乙', n: 2 };
const seriesC: IndexPerson = { entity_id: 3, entity_kind: 'series', k: '系列丙', n: 1 };

async function renderDock(props: {
  kind: 'series' | 'performers';
  hiddenView?: boolean;
  chosen: IndexPerson[];
  clear?: () => void;
}) {
  const clear = props.clear ?? vi.fn();
  const selection = {
    picks: undefined,
    chosen: props.chosen,
    rectangle: vi.fn(),
    clear,
    setAll: vi.fn(),
  };
  root = createRoot(host);
  await act(async () => {
    root?.render(
      <QueryClientProvider client={queryClient}>
        <RosterDock
          kind={props.kind}
          hiddenView={props.hiddenView ?? false}
          selection={selection}
          total={3}
          visible
          membershipKind={props.kind === 'series' ? 'series' : 'performer'}
        />
      </QueryClientProvider>,
    );
  });
  return { clear };
}

function findButton(label: string) {
  return [...document.querySelectorAll<HTMLButtonElement>('button')].find(
    button => button.textContent?.trim() === label,
  );
}

describe('系列名册多选合并', () => {
  it('仅在系列名册的普通视图显示合并按钮，且仅选中两项时可点', async () => {
    const mergeLabel = t('shell:entityMerge.confirm');

    await renderDock({ kind: 'series', chosen: [seriesA] });
    expect(findButton(mergeLabel)?.disabled).toBe(true);

    await act(async () => { root?.unmount() });
    await renderDock({ kind: 'series', chosen: [seriesA, seriesB, seriesC] });
    expect(findButton(mergeLabel)?.disabled).toBe(true);

    await act(async () => { root?.unmount() });
    await renderDock({ kind: 'series', chosen: [seriesA, seriesB] });
    expect(findButton(mergeLabel)?.disabled).toBe(false);

    await act(async () => { root?.unmount() });
    await renderDock({ kind: 'series', hiddenView: true, chosen: [seriesA, seriesB] });
    expect(findButton(mergeLabel)).toBeUndefined();

    await act(async () => { root?.unmount() });
    await renderDock({ kind: 'performers', chosen: [
      { entity_id: 1, entity_kind: 'performer', k: '艺人甲', n: 5 },
      { entity_id: 2, entity_kind: 'performer', k: '艺人乙', n: 2 },
    ] });
    expect(findButton(mergeLabel)).toBeUndefined();
  });

  it('选中两项确认合并时读取数量、调用合并接口并刷新与清空选择', async () => {
    vi.mocked(apiGet).mockResolvedValue({
      kind: 'series',
      alias: '',
      current: { id: 1, canonical_name: '系列甲', works: 2 },
      other: { id: 2, canonical_name: '系列乙', works: 5 },
    });
    vi.mocked(apiSend).mockResolvedValue({
      ok: true,
      target: { id: 2, canonical_name: '系列乙' },
      source: { id: 1, canonical_name: '系列甲' },
    });
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries').mockResolvedValue(undefined);
    const receipt = vi.spyOn(toastHost, 'receipt').mockImplementation(() => {});

    const { clear } = await renderDock({ kind: 'series', chosen: [seriesA, seriesB] });
    const mergeButton = findButton(t('shell:entityMerge.confirm'));
    expect(mergeButton).toBeDefined();

    await act(async () => { mergeButton?.click() });
    await act(async () => { await Promise.resolve() });

    expect(apiGet).toHaveBeenCalledWith(
      '/api/entity-merge?kind=series&id=1&other=2',
      expect.any(AbortSignal),
    );
    expect(document.querySelector('[data-entity-merge-summary]')?.textContent).toContain('系列乙');

    const confirmButton = document.querySelector<HTMLButtonElement>('[data-modal-confirm]');
    expect(confirmButton?.disabled).toBe(false);
    await act(async () => { confirmButton?.click() });
    await act(async () => { await Promise.resolve() });

    expect(apiSend).toHaveBeenCalledWith('/api/entity-merge', {
      kind: 'series',
      target_id: 2,
      source_id: 1,
    });
    expect(invalidate).toHaveBeenCalled();
    expect(receipt).toHaveBeenCalledWith(
      t('shell:entityMerge.done', { source: '系列甲', target: '系列乙' }),
    );
    expect(clear).toHaveBeenCalled();
  });
});
