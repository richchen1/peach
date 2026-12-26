/* 动漫下载提交标题格式与自动归类预览/汇总渲染测试。 */
import { QueryClientProvider } from '@tanstack/react-query';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AnimeDetailDialog, buildAnimeDownloadTitle } from '../../src/react/anime/anime-detail-dialog';
import { AnimePageHeader, type AutoClassifyResponse } from '../../src/react/anime/anime-page';
import type { AnimeSubject } from '../../src/react/anime/anime-sections';
import type { DownloadsSnapshot } from '../../src/react/bundle';
import { queryClient } from '../../src/react/query';
import { buttonNamed, click, mount, settle, submit, type } from './render';

afterEach(() => queryClient.clear());

const MAGNET = 'magnet:?xt=urn:btih:' + 'c'.repeat(40);

const snapshot = (): DownloadsSnapshot => ({
  available: true,
  providers: [{ key: '115', label: '115', configured: true, target: '/115/云下载' }],
  tasks: [],
});

describe('buildAnimeDownloadTitle', () => {
  it('Bangumi 条目在原名不同时拼接中/日双语标题', () => {
    expect(buildAnimeDownloadTitle({
      id: 1001,
      source: 'bangumi',
      title: '葬送的芙莉莲',
      original_title: '葬送のフリーレン',
    })).toBe('葬送的芙莉莲 / 葬送のフリーレン');
  });

  it('Bangumi 条目原名相同时不重复拼接', () => {
    expect(buildAnimeDownloadTitle({
      id: 1002,
      source: 'bangumi',
      title: '葬送のフリーレン',
      original_title: '葬送のフリーレン',
    })).toBe('葬送のフリーレン');
  });

  it('AniList 条目只保留日文原生标题，不拼接罗马音 original_title', () => {
    expect(buildAnimeDownloadTitle({
      id: 2001,
      source: 'anilist',
      title: '鬼父',
      original_title: 'Oni Chichi',
    })).toBe('鬼父');
  });
});

describe('AnimeDetailDialog 提交下载标题', () => {
  async function submitSubject(subject: AnimeSubject) {
    const posts: Array<{ title: string; origin: string }> = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === 'POST') {
        const body = JSON.parse(String(init.body));
        posts.push({ title: body.title, origin: body.origin });
        return { ok: true, status: 200, json: async () => ({ ok: true, outcome: 'submitted', task: { id: 1 } }) };
      }
      if (url.startsWith('/api/anime/resources')) {
        return { ok: true, status: 200, json: async () => ({ query: subject.title, sources: [], items: [], warnings: [] }) };
      }
      return { ok: true, status: 200, json: async () => snapshot() };
    }));

    await mount(
      <QueryClientProvider client={queryClient}>
        <AnimeDetailDialog
          subject={subject}
          wanted={false}
          onToggleWant={() => {}}
          onClose={() => {}}
        />
      </QueryClientProvider>,
    );

    await vi.waitFor(async () => {
      await settle();
      if (!document.querySelector('[role=dialog] form[aria-label="提交下载"]')) {
        throw new Error('下载表单尚未渲染');
      }
    });

    const magnetField = [...document.querySelectorAll('label')]
      .find(node => node.textContent?.trim() === '磁力链接')
      ?.closest('[data-input-size]')
      ?.querySelector('input') ?? null;
    await type(magnetField, MAGNET);
    const submitBtn = buttonNamed('提交下载', document.body)!;
    await submit(submitBtn.form!);
    await settle();
    return posts;
  }

  it('Bangumi 下载请求发送双语 title', async () => {
    const posts = await submitSubject({
      id: 400602,
      source: 'bangumi',
      title: '葬送的芙莉莲',
      original_title: '葬送のフリーレン',
    });
    expect(posts).toEqual([{ title: '葬送的芙莉莲 / 葬送のフリーレン', origin: 'anime:400602' }]);
  });

  it('AniList 下载请求只发送 native title', async () => {
    const posts = await submitSubject({
      id: 98765,
      source: 'anilist',
      title: '鬼父',
      original_title: 'Oni Chichi',
    });
    expect(posts).toEqual([{ title: '鬼父', origin: 'hentai:98765' }]);
  });
});

describe('AnimePageHeader 自动归类预览与汇总', () => {
  it('预览区区分标签、双语标题与隔离短片，应用后展示分项汇总计数', async () => {
    const previewRes: AutoClassifyResponse = {
      ok: true,
      count: 3,
      applied: 0,
      tag_count: 1,
      retitle_count: 1,
      junk_count: 1,
      items: [
        {
          asset_id: 11,
          name: 'ep01.mkv',
          tier: 'origin',
          mode: 'anime',
          tag: '动漫',
          matched_title: '葬送的芙莉莲',
          action: 'tag',
        },
        {
          asset_id: 12,
          name: 'Frieren - 01.mkv',
          tier: 'online',
          mode: 'anime',
          tag: '',
          matched_title: '',
          action: 'retitle',
          proposed_series: '葬送的芙莉莲 / 葬送のフリーレン',
          proposed_title: '葬送的芙莉莲 / 葬送のフリーレン - 第01集',
        },
        {
          asset_id: 13,
          name: 'NCOP.mp4',
          tier: '',
          mode: 'anime',
          tag: '',
          matched_title: '',
          action: 'isolate_junk',
          reason: 'anime_extra',
        },
      ],
    };
    const appliedRes: AutoClassifyResponse = {
      ok: true,
      count: 3,
      applied: 3,
      tag_count: 1,
      retitle_count: 1,
      junk_count: 1,
      items: previewRes.items,
    };

    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      if (url === '/api/anime/series') {
        return { ok: true, status: 200, json: async () => ({ configured: true, keywords: ['anime'], items: [] }) };
      }
      if (url === '/api/anime/auto-classify') {
        const body = JSON.parse(String(init?.body ?? '{}'));
        return { ok: true, status: 200, json: async () => (body.apply ? appliedRes : previewRes) };
      }
      return { ok: true, status: 200, json: async () => ({}) };
    }));

    const host = await mount(
      <QueryClientProvider client={queryClient}>
        <AnimePageHeader navigate={() => {}} />
      </QueryClientProvider>,
    );
    await settle();

    await click(buttonNamed('自动识别分类', host));
    await vi.waitFor(async () => {
      await settle();
      if (!host.textContent?.includes('ep01.mkv')) throw new Error('预览列表尚未渲染');
    });

    expect(host.textContent).toContain('补全标签');
    expect(host.textContent).toContain('双语标题');
    expect(host.textContent).toContain('隔离短片');
    expect(host.textContent).toContain('系列：葬送的芙莉莲 / 葬送のフリーレン');
    expect(host.textContent).toContain('葬送的芙莉莲 / 葬送のフリーレン - 第01集');
    expect(host.textContent).toContain('anime_extra');

    await click(buttonNamed('应用分类（3）', host));
    await vi.waitFor(async () => {
      await settle();
      if (!host.textContent?.includes('已应用 3 项整理')) throw new Error('应用汇总尚未渲染');
    });

    expect(host.textContent).toContain('已应用 3 项整理（标签 1 · 双语标题 1 · 隔离短片 1）。');
  });
});
