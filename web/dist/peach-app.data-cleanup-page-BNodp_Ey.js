(function() {
	try {
		var e = typeof globalThis < "u" ? globalThis : typeof window < "u" ? window : typeof global < "u" ? global : typeof self < "u" ? self : {}, t = new e.Error().stack;
		t && (e._sentryDebugIds = e._sentryDebugIds || {}, e._sentryDebugIds[t] = "b28f0463-491c-4998-9de2-c1ebe729d3d4", e._sentryDebugIdIdentifier = "sentry-dbid-b28f0463-491c-4998-9de2-c1ebe729d3d4");
	} catch {}
})();
import { AnimatedNumber as e, BATCH_DELETE_TEXT as t, BC as n, BoardTabs as r, Button as i, ButtonLink as a, CLEANUP_ENTRY as o, CLEANUP_ENTRY_GRID as s, CLEANUP_HASH_REDIRECTS as c, CLEANUP_TOOLS as l, Chip as u, ColumnFilterAvatar as d, CountBadge as f, DIRECTORY_TEMPLATE_ERROR as p, DUPLICATES_KEY as m, DataTable as h, DeleteIcon as g, EmptyState as _, Fieldset as v, FieldsetTitle as y, FolderSearchIcon as b, IDLE_REPAIR as x, IconButton as S, ImageWithFallback as C, IndexSearch as w, Input as T, JUNK_KEY as E, LEGACY_AVATAR_IMG as D, LINKS_KEY as O, LINK_CHECK_KEY as k, LINK_KINDS as ee, LINK_PRUNE_KEY as A, LOC as j, LibraryLabel as M, LibraryProcessingCard as te, M6 as N, MEDIA_REPAIR_KEY as P, MEDIA_REPAIR_URL as F, MEDIA_SOURCES_KEY as ne, MEDIA_SOURCE_ICONS as I, Note as L, ORGANIZE_KEY as re, ORGANIZE_PARAMETER_HINT as ie, ORGANIZE_SCOPE_HINT as R, ORGANIZE_TEXT as ae, ORPHAN_RECORDS_KEY as z, ORPHAN_RECORDS_TEXT as oe, PERFORMER_DELETE_KEY as B, Progress as se, QUALITY_GOALS_KEY as ce, QueryErrorNote as V, RECORD_LABELS as le, REPAIR_CARD_TEXT as ue, REPAIR_LIBRARIES_KEY as de, RESOURCE_APPLY_KEY as fe, RESOURCE_SCAN_KEY as H, RESOURCE_SYNC_TEXT as pe, REVIEW_COUNTS_KEY as U, SOURCE_LABELS as me, STAT_STRIP_FIVE as he, SectionHeading as ge, Select as _e, SelectItem as ve, SiteMark as ye, SourceLabel as be, SourceMark as xe, StatButton as Se, StatusLabel as Ce, TRASH_KEY as we, TaskProgress as Te, Wt as Ee, Yt as De, _8 as Oe, __toESM as ke, activityKind as Ae, apiSend as je, applyConfirmText as Me, applyLeftovers as Ne, applyPlanText as Pe, applyText as Fe, attachOrphan as Ie, baseName as Le, busyProps as W, candidateText as Re, cardClass as ze, checkLine as Be, cleanupToolSkeletonHtml as Ve, codedText as He, confirmModal as Ue, cx as We, dZ as Ge, deletePerformerVideos as Ke, entityDisplayName as qe, entityFaceImg as Je, entityPath as Ye, errorMessage as G, esc as Xe, fetchDeletePerformers as Ze, fetchDeletePlan as Qe, fetchDuplicates as $e, fetchJunkSummary as et, fetchLinkCheck as tt, fetchLinkPrune as nt, fetchLinkStats as rt, fetchMediaRepair as it, fetchMediaSources as at, fetchOrganize as ot, fetchOrganizeExample as st, fetchOrphanRecords as ct, fetchQualityGoals as lt, fetchRepairLibraries as ut, fetchResourceApply as dt, fetchResourceScan as ft, fetchReviewCounts as pt, fetchTrashSummary as mt, firstGrapheme as ht, fmtSize as gt, hasChanges as _t, hasResourceRoots as vt, hs as yt, jobText as K, junkBreakdown as bt, ks as xt, linkLabel as St, m7 as Ct, missingToolText as wt, organizeOutcome as Tt, peachHistory$1 as Et, pickOrganizeFolder as Dt, planSummary as Ot, previewOrganize as kt, pruneText as At, purgeCount as jt, purgeOrphan as Mt, queryClient as q, recordsText as Nt, rememberTemplates as Pt, require_jsx_runtime as Ft, require_react as It, reviewSummary as Lt, runBulkAction as Rt, scanLine as zt, serverLabel as Bt, sourceMeta as Vt, spriteGlyph as J, stageText as Ht, startLinkCheck as Ut, startLinkPrune as Wt, startOrganize as Gt, startResourceApply as Kt, startResourceScan as qt, statusLine as Jt, t as Y, useAction as Yt, useBackgroundJob as Xt, useEntityNames as Zt, useMutation as Qt, useOrderedLibraries as $t, useQuery as X, withOrganizeJob as en, writeClipboardText as tn, xm as nn } from "./peach-app.js";
import { Page as rn } from "./peach-app.page-QAncjzM1.js";
import { SnapshotStat as Z } from "./peach-app.snapshot-stat-DUcHhH00.js";
import { ErrorExcerpt as an } from "./peach-app.error-excerpt-B9W5QtRH.js";
import { ConnectionStatus as on } from "./peach-app.connection-status-C8hVIgjG.js";
// src/react/data-cleanup/cleanup-entry-card.tsx
var Q = /* @__PURE__ */ ke(It(), 1), $ = Ft(), sn = J("chevron-right");
function cn({ label: e, icon: t, summary: n, detail: r, state: i, attributes: a, onOpen: s }) {
	return /* @__PURE__ */ (0, $.jsxs)("button", {
		type: "button",
		...a,
		className: o.face,
		onClick: s,
		"data-entry-state": i,
		"aria-busy": i === "loading" || void 0,
		children: [
			/* @__PURE__ */ (0, $.jsx)("span", {
				"aria-hidden": !0,
				className: o.icon,
				children: /* @__PURE__ */ (0, $.jsx)(t, {
					"aria-hidden": !0,
					className: "size-5"
				})
			}),
			/* @__PURE__ */ (0, $.jsxs)("span", {
				className: o.body,
				children: [
					/* @__PURE__ */ (0, $.jsx)("span", {
						className: o.title,
						children: e
					}),
					i === "error" ? /* @__PURE__ */ (0, $.jsx)(Ce, {
						tone: "error",
						className: "self-start",
						children: n
					}) : /* @__PURE__ */ (0, $.jsx)("span", {
						className: o.summary,
						children: n
					}),
					r ? /* @__PURE__ */ (0, $.jsx)("span", {
						className: o.detail,
						children: r
					}) : null
				]
			}),
			/* @__PURE__ */ (0, $.jsx)(sn, {
				"aria-hidden": !0,
				className: o.arrow
			})
		]
	});
}
// src/react/media-repair/media-repair-card.tsx
var ln = (e) => I[e] || e, un = (e) => q.setQueryData(P, e);
function dn({ toast: e = () => {} }) {
	let t = Xt({
		queryKey: P,
		queryFn: ({ signal: e }) => it(e),
		start: (e) => je(F, {
			library: e,
			restart: !0
		}),
		onFinish: (t) => {
			t.status === "complete" && !t.failed && !t.missing_tool && e(t.repaired ? Y("cleanup:mediaRepair.repaired", { count: t.repaired }) : Y("cleanup:mediaRepair.nothingToRepair"));
		}
	}), n = X({
		queryKey: de,
		queryFn: ({ signal: e }) => ut(e)
	}), [r, a] = (0, Q.useState)(""), o = Yt(), s = t.job ?? x, c = $t(n.data ?? [], (e) => e.id), l = s.status === "running", u = c.find((e) => e.id === (l ? s.library : r)) ?? c.find((e) => e.id === s.library) ?? c[0], d = () => {
		u && Ue({
			title: Y("cleanup:mediaRepair.confirmTitle", { name: u.name }),
			body: [Y("cleanup:mediaRepair.body"), ...u.metered ? [Y("cleanup:mediaRepair.meteredWarning")] : []].join(Y("cleanup:shared.sentenceGap")),
			confirmLabel: Y("cleanup:mediaRepair.confirm"),
			onConfirm: async () => {
				await t.start.mutateAsync(u.id);
			}
		});
	}, f = () => void o.run("stop", (e) => je(F, { stop: !0 }, "POST", e), un), p = t.outcome, m = Jt(l ? s : p ?? x), h = o.error || K(p, "error") || (t.query.error ? Y("cleanup:mediaRepair.statusUnavailable") : "");
	return /* @__PURE__ */ (0, $.jsxs)("div", {
		className: "flex flex-col gap-4",
		children: [/* @__PURE__ */ (0, $.jsx)(v, {
			layout: "split",
			label: Y("cleanup:tools.mediaRepair"),
			footer: /* @__PURE__ */ (0, $.jsxs)($.Fragment, { children: [/* @__PURE__ */ (0, $.jsx)(_e, {
				"aria-label": Y("cleanup:mediaRepair.library"),
				prefix: Y("cleanup:mediaRepair.library"),
				className: "w-48",
				selectedKey: u?.id ?? null,
				isDisabled: l || !c.length,
				"aria-busy": n.isPending || void 0,
				onSelectionChange: (e) => {
					e !== null && a(String(e));
				},
				children: c.map((e) => /* @__PURE__ */ (0, $.jsx)(ve, {
					id: e.id,
					textValue: e.name,
					children: /* @__PURE__ */ (0, $.jsx)(M, { library: {
						id: e.id,
						name: e.name,
						icon: ln(e.icon)
					} })
				}, e.id))
			}), l ? /* @__PURE__ */ (0, $.jsx)(i, {
				onClick: f,
				...W(o.busy === "stop"),
				children: Y("cleanup:shared.stop")
			}) : /* @__PURE__ */ (0, $.jsx)(i, {
				onClick: d,
				disabled: !u,
				children: Y("cleanup:mediaRepair.start")
			})] }),
			children: /* @__PURE__ */ (0, $.jsxs)("div", {
				className: "flex flex-col gap-2",
				children: [
					/* @__PURE__ */ (0, $.jsx)(y, { children: Y("cleanup:tools.mediaRepair") }),
					/* @__PURE__ */ (0, $.jsx)("p", {
						className: "text-body-2-regular text-text-secondary",
						children: ue
					}),
					l && s.total ? /* @__PURE__ */ (0, $.jsx)(se, {
						label: Y("cleanup:mediaRepair.progress"),
						value: s.checked,
						max: s.total
					}) : null,
					m ? /* @__PURE__ */ (0, $.jsx)("p", {
						role: "status",
						className: "text-caption-1-regular text-text-secondary",
						children: m
					}) : null
				]
			})
		}), /* @__PURE__ */ (0, $.jsxs)("div", {
			"aria-live": "polite",
			className: "flex flex-col gap-4 empty:hidden",
			children: [
				p?.status === "complete" && p.missing_tool ? /* @__PURE__ */ (0, $.jsx)(L, {
					tone: "warning",
					title: Y("cleanup:mediaRepair.missingTool"),
					action: /* @__PURE__ */ (0, $.jsx)(i, {
						variant: "ghost",
						size: "small",
						onClick: t.dismiss,
						children: Y("cleanup:mediaRepair.dismiss")
					}),
					children: wt(p)
				}) : null,
				n.isError ? /* @__PURE__ */ (0, $.jsx)(V, {
					titleKey: "cleanup:mediaRepair.librariesUnavailable",
					query: n
				}) : null,
				h ? /* @__PURE__ */ (0, $.jsx)(L, {
					tone: "error",
					children: h
				}) : null
			]
		})]
	});
}
// src/react/data-cleanup/link-check-icon.tsx
function fn({ className: e }) {
	return /* @__PURE__ */ (0, $.jsxs)("svg", {
		"aria-hidden": !0,
		viewBox: "0 0 24 24",
		fill: "none",
		stroke: "currentColor",
		strokeWidth: 2,
		strokeLinecap: "round",
		strokeLinejoin: "round",
		className: e,
		"data-link-check-icon": "",
		children: [
			/* @__PURE__ */ (0, $.jsx)("path", { d: "m18.84 12.25 1.72-1.71h-.02a5.004 5.004 0 0 0-.12-7.07 5.006 5.006 0 0 0-6.95 0l-1.72 1.71" }),
			/* @__PURE__ */ (0, $.jsx)("path", { d: "m5.17 11.75-1.71 1.71a5.004 5.004 0 0 0 .12 7.07 5.006 5.006 0 0 0 6.95 0l1.71-1.71" }),
			/* @__PURE__ */ (0, $.jsxs)("g", {
				"data-link-check-rays": "",
				children: [
					/* @__PURE__ */ (0, $.jsx)("path", { d: "M8 2v3" }),
					/* @__PURE__ */ (0, $.jsx)("path", { d: "M2 8h3" }),
					/* @__PURE__ */ (0, $.jsx)("path", { d: "M16 19v3" }),
					/* @__PURE__ */ (0, $.jsx)("path", { d: "M19 16h3" })
				]
			})
		]
	});
}
// src/react/data-cleanup/link-manager.tsx
var pn = J("rotate-cw"), mn = Y("cleanup:links.goneHint"), hn = Y("cleanup:links.unclearHint"), gn = Y("cleanup:links.pruneHint"), _n = (e) => Number(e || 0).toLocaleString();
function vn({ title: e, items: t, hint: r, picked: i, onPick: a, actions: o, controls: s, retry: c, retrying: l, footer: u, confirmed: f = !1 }) {
	if (!t.length) return null;
	let p = [
		{
			id: "entity",
			label: Y("cleanup:links.columnEntry"),
			width: 180,
			min: 128,
			value: (e) => e.entity,
			filter: {
				values: (e) => e.entity,
				option: (e, t) => ({ leading: t && /* @__PURE__ */ (0, $.jsx)(d, {
					person: {
						...t.face,
						id: t.entity_id,
						name: e
					},
					kind: t.entity_kind,
					markId: t.entity_kind === "studio" || t.entity_kind === "agency" ? t.id : null
				}) })
			},
			render: (e) => /* @__PURE__ */ (0, $.jsxs)("a", {
				className: "flex min-w-24 items-center gap-2 text-text-secondary hover:text-text-primary",
				"data-inline-action": e.entity_id && e.entity_kind ? "" : void 0,
				href: e.entity_id && e.entity_kind ? Ye(e.entity_kind, e.entity, e.entity_id) : void 0,
				"data-link-identity": "",
				children: [/* @__PURE__ */ (0, $.jsx)("span", {
					"data-link-avatar": "",
					className: We("relative flex size-6 shrink-0 items-center justify-center overflow-hidden rounded-full bg-media-placeholder text-caption-1-medium text-text-primary", D),
					"aria-hidden": !0,
					dangerouslySetInnerHTML: { __html: `<span>${Xe(ht(e.entity))}</span>` + Je({
						kind: e.entity_kind,
						id: e.entity_id,
						hasImage: e.face?.has_image,
						version: e.face?.image_version,
						focus: e.face?.avatar_focus,
						thumb: !0,
						mark: e.entity_kind === "studio" || e.entity_kind === "agency" ? e.id : null
					}) }
				}), /* @__PURE__ */ (0, $.jsx)("span", {
					className: "min-w-0 wrap-anywhere",
					children: e.entity
				})]
			})
		},
		{
			id: "kind",
			label: Y("cleanup:shared.type"),
			width: 128,
			value: (e) => ee[e.link_kind] || e.link_kind,
			filter: {
				values: (e) => e.link_kind,
				option: (e) => ({ label: ee[e] || e })
			},
			render: (e) => ee[e.link_kind] || e.link_kind
		},
		{
			id: "label",
			label: Y("cleanup:links.columnName"),
			min: 128,
			value: (e) => St(e.label),
			filter: {
				values: (e) => St(e.label) || new URL(e.url).hostname,
				option: (e, t) => ({ leading: t && /* @__PURE__ */ (0, $.jsx)(ye, { linkId: t.id }) })
			},
			render: (e) => /* @__PURE__ */ (0, $.jsx)("span", {
				className: "flex min-w-24 items-center gap-2",
				"data-link-name": "",
				children: /* @__PURE__ */ (0, $.jsx)("span", {
					className: "min-w-0 wrap-anywhere",
					children: St(e.label) || new URL(e.url).hostname
				})
			})
		},
		{
			id: "note",
			label: Y("cleanup:links.columnResult"),
			width: 320,
			min: 192,
			value: (e) => e.note,
			filter: { values: (e) => Bt(e.note_code ?? "", e.note, e.note_params) },
			render: (e) => /* @__PURE__ */ (0, $.jsxs)("div", {
				className: "min-w-0 w-full",
				"data-link-result": f ? "gone" : "unclear",
				children: [/^(?:HTTP\s+)?[1-5]\d{2}$/.test(e.note.trim()) ? /* @__PURE__ */ (0, $.jsx)(Ce, {
					tone: f || /^(?:HTTP\s+)?5\d{2}$/.test(e.note.trim()) ? "error" : "warning",
					"data-link-code": "",
					children: e.note.trim()
				}) : /* @__PURE__ */ (0, $.jsxs)("div", {
					className: "flex flex-col items-start gap-1",
					children: [/* @__PURE__ */ (0, $.jsx)(Ce, {
						tone: f ? "error" : "warning",
						children: Y(f ? "cleanup:links.dead" : "cleanup:links.inconclusive")
					}), /* @__PURE__ */ (0, $.jsx)(an, {
						text: Bt(e.note_code ?? "", e.note, e.note_params),
						className: "tabular-nums text-text-secondary"
					})]
				}), !f && e.temporary && e.attempts ? /* @__PURE__ */ (0, $.jsx)("span", {
					"data-link-rechecked": "",
					className: "mt-1 block text-body-2-regular text-text-secondary",
					children: Y("cleanup:links.rechecked", { count: e.attempts })
				}) : null]
			})
		},
		{
			id: "url",
			label: Y("cleanup:links.columnUrl"),
			width: 360,
			min: 180,
			value: (e) => e.url,
			filter: {
				values: (e) => new URL(e.url).hostname,
				option: (e, t) => ({ leading: t && /* @__PURE__ */ (0, $.jsx)(ye, { linkId: t.id }) })
			},
			render: (e) => /* @__PURE__ */ (0, $.jsxs)("a", {
				href: e.url,
				target: "_blank",
				rel: "noopener noreferrer",
				title: e.url,
				"data-link-address": "",
				className: "flex min-w-0 items-center gap-1 text-text-secondary hover:text-text-primary",
				children: [
					/* @__PURE__ */ (0, $.jsx)(ye, { linkId: e.id }),
					/* @__PURE__ */ (0, $.jsx)("span", {
						"data-middle-truncate": !0,
						"data-external-link-label": "",
						className: "min-w-0 truncate",
						children: e.url
					}),
					/* @__PURE__ */ (0, $.jsx)(Ee, {
						"aria-hidden": !0,
						className: "size-(--icon-inline) shrink-0"
					})
				]
			})
		}
	];
	return /* @__PURE__ */ (0, $.jsx)("div", {
		className: "min-w-0",
		"data-link-results": f ? "gone" : "unclear",
		children: /* @__PURE__ */ (0, $.jsx)(h, {
			preferenceId: f ? "links-dead" : "links-unreached",
			label: e,
			items: t,
			columns: p,
			rowId: (e) => String(e.id),
			searchText: (e) => [
				e.entity,
				St(e.label),
				e.url
			].join(" "),
			description: r,
			unit: Y("cleanup:links.unit"),
			footerActions: u,
			rowLabel: (e) => Y("cleanup:links.rowLabel", {
				entity: e.entity,
				link: St(e.label) || e.url
			}),
			selected: i.map(String),
			onSelected: (e) => a(e.map(Number)),
			contextOperations: (e) => [{
				id: "copy",
				label: Y("cleanup:links.copyLink"),
				icon: n,
				run: () => tn(e.url)
			}, ...c ? [{
				id: "retry",
				label: Y("manage:shared.retryNow"),
				icon: Ge,
				disabled: l,
				run: () => c(e.id)
			}] : []],
			actions: (e) => o?.(e) ?? [],
			controls: () => s
		})
	});
}
function yn() {
	let t = X({
		queryKey: O,
		queryFn: ({ signal: e }) => rt(e)
	}), [n, o] = (0, Q.useState)(null), [s, c] = (0, Q.useState)([]), [l, d] = (0, Q.useState)([]), p = Xt({
		queryKey: A,
		queryFn: ({ signal: e }) => nt(e),
		start: Wt,
		onFinish: () => {
			q.invalidateQueries({
				queryKey: O,
				exact: !0
			}), q.invalidateQueries({
				queryKey: k,
				exact: !0
			});
		}
	}), m = Xt({
		queryKey: k,
		queryFn: ({ signal: e }) => tt(e),
		start: Ut,
		onStarted: () => {
			p.dismiss(), c([]), d([]);
		}
	}), h = m.job, v = h?.check_id ?? "";
	(0, Q.useEffect)(() => {
		c([]), d([]), o(null);
	}, [v]);
	let y = m.running || m.start.isPending, b = p.running || p.start.isPending, x = p.running ? p.job : void 0, S = !!m.job && !!p.job, C = h?.status === "complete", w = h?.gone ?? [], T = h?.unclear ?? [], E = n ?? (w.length ? "gone" : "unclear"), D = C ? T : [], j = D.filter((e) => s.includes(e.id)).map((e) => e.id), M = t.data, te = (M?.top_hosts ?? []).slice(0, 3), N = (e) => {
		!S || y || b || e && !e.length || m.start.mutate(e ? {
			retry: e,
			checkId: v
		} : {});
	}, P = (e, t = !1) => ({
		key: t ? "prune-all" : "prune",
		label: e,
		reversal: "irreversible",
		danger: !0,
		holdToConfirm: !0,
		confirm: (e) => ({
			title: Y("cleanup:links.deleteDead"),
			danger: !0,
			body: Y("cleanup:links.deleteDeadBody", { count: e.length })
		}),
		run: async (e) => {
			await p.start.mutateAsync({
				checkId: v,
				ids: t ? void 0 : e.map((e) => e.id)
			});
		},
		receipt: () => ""
	}), F = { receipt: () => {} }, ne = () => {
		S && !y && !b && w.length && Rt(P(Y("cleanup:links.deleteDead"), !0), w, F);
	}, I = b || p.start.isError ? null : p.outcome, re = m.start.error ?? p.start.error, ie = null, R = null;
	if (I?.status === "failed") R = /* @__PURE__ */ (0, $.jsx)(L, {
		tone: "error",
		title: Y("cleanup:links.pruneIncomplete"),
		action: /* @__PURE__ */ (0, $.jsx)(a, {
			href: "/tasks",
			size: "small",
			variant: "secondary",
			children: /* @__PURE__ */ (0, $.jsx)("span", {
				"data-copy-key": "shell.routeTitle.tasks",
				children: Y("shell:routeTitle.tasks")
			})
		}),
		children: K(I, "error") || Y("cleanup:links.checkTaskLog")
	});
	else if (I && !w.length && !T.length) R = /* @__PURE__ */ (0, $.jsx)(L, {
		tone: "success",
		title: Y("cleanup:links.pruneDone"),
		children: At(I)
	});
	else if (re) R = /* @__PURE__ */ (0, $.jsx)(L, {
		tone: "error",
		title: Y("cleanup:links.checkFailed"),
		children: G(re)
	});
	else if (m.query.isError) R = /* @__PURE__ */ (0, $.jsx)(V, {
		titleKey: "cleanup:links.checkStatusFailed",
		query: m.query
	});
	else if (h?.status === "failed") R = /* @__PURE__ */ (0, $.jsx)(L, {
		tone: "error",
		title: Y("cleanup:links.checkFailed"),
		action: /* @__PURE__ */ (0, $.jsx)(a, {
			href: "/tasks",
			size: "small",
			variant: "secondary",
			children: /* @__PURE__ */ (0, $.jsx)("span", {
				"data-copy-key": "shell.routeTitle.tasks",
				children: Y("shell:routeTitle.tasks")
			})
		}),
		children: K(h, "error") || Y("cleanup:links.checkTaskLog")
	});
	else if (h && h.status !== "idle") {
		let t = Be(h);
		ie = /* @__PURE__ */ (0, $.jsxs)($.Fragment, { children: [h.status === "running" ? /* @__PURE__ */ (0, $.jsx)(Te, {
			embedded: !0,
			kind: Ae("link-check"),
			label: t,
			labelContent: h.total ? /* @__PURE__ */ (0, $.jsx)(e, { value: t }) : t,
			value: Math.min(h.checked || 0, h.total || 0),
			total: h.total
		}) : null, b ? /* @__PURE__ */ (0, $.jsx)(Te, {
			embedded: !0,
			kind: Ae("link-prune"),
			label: K(x) || Y("cleanup:links.pruning"),
			value: x?.checked,
			total: x?.total
		}) : null] });
		let n = Y("cleanup:links.retrySelected", { count: j.length });
		R = C || w.length || T.length ? /* @__PURE__ */ (0, $.jsxs)("div", {
			className: "flex min-w-0 flex-col gap-3",
			children: [I?.status === "complete" ? /* @__PURE__ */ (0, $.jsx)(L, {
				tone: "success",
				title: Y("cleanup:links.pruneDone"),
				children: At(I)
			}) : null, w.length || T.length ? /* @__PURE__ */ (0, $.jsxs)($.Fragment, { children: [
				/* @__PURE__ */ (0, $.jsx)(r, {
					label: Y("cleanup:links.columnResult"),
					panelPrefix: "link-results",
					className: "self-start max-w-full",
					value: E,
					onChange: o,
					tabs: [{
						value: "gone",
						label: Y("cleanup:links.dead"),
						badge: /* @__PURE__ */ (0, $.jsx)(f, {
							className: "ml-1.5",
							value: w.length
						})
					}, {
						value: "unclear",
						label: Y("cleanup:links.unreached"),
						badge: /* @__PURE__ */ (0, $.jsx)(f, {
							className: "ml-1.5",
							value: T.length
						})
					}]
				}),
				/* @__PURE__ */ (0, $.jsx)("div", {
					role: "tabpanel",
					id: "link-results-panel-gone",
					"aria-labelledby": "link-results-tab-gone",
					hidden: E !== "gone",
					children: E === "gone" && (w.length ? /* @__PURE__ */ (0, $.jsx)(vn, {
						title: Y("cleanup:links.dead"),
						items: w,
						hint: mn,
						picked: l,
						onPick: d,
						confirmed: !0,
						footer: C && /* @__PURE__ */ (0, $.jsxs)($.Fragment, { children: [/* @__PURE__ */ (0, $.jsx)("p", {
							className: "mr-auto min-w-0 text-caption-1-regular text-text-secondary",
							children: gn
						}), /* @__PURE__ */ (0, $.jsx)(i, {
							variant: "secondary",
							disabled: !S || y,
							...W(b),
							onClick: ne,
							children: Y("cleanup:links.deleteDeadCount", { count: w.length })
						})] }),
						actions: (e) => [{
							action: P(Y("cleanup:links.deleteSelected", { count: e.length })),
							items: e,
							host: F,
							disabled: !S || !C || y || b,
							rowAction: {
								label: Y("cleanup:links.deleteDead"),
								icon: g
							}
						}]
					}) : /* @__PURE__ */ (0, $.jsx)(_, {
						size: "compact",
						icon: Ct,
						title: Y("cleanup:links.noDead"),
						children: null
					}))
				}),
				/* @__PURE__ */ (0, $.jsx)("div", {
					role: "tabpanel",
					id: "link-results-panel-unclear",
					"aria-labelledby": "link-results-tab-unclear",
					hidden: E !== "unclear",
					children: E === "unclear" && (T.length ? /* @__PURE__ */ (0, $.jsx)(vn, {
						title: Y("cleanup:links.unreached"),
						items: T,
						hint: hn,
						picked: s,
						onPick: c,
						retry: C ? (e) => N([e]) : void 0,
						retrying: !S || y || b,
						footer: D.length > 0 && /* @__PURE__ */ (0, $.jsx)(i, {
							variant: "primary",
							leadingIcon: pn,
							disabled: !S || b,
							...W(y),
							onClick: () => N(D.map((e) => e.id)),
							children: Y("cleanup:links.retryAll", { count: D.length })
						}),
						controls: D.length > 0 && /* @__PURE__ */ (0, $.jsx)(i, {
							variant: "secondary",
							leadingIcon: pn,
							disabled: !S || b || !j.length,
							...W(y),
							onClick: () => N(j),
							children: n
						})
					}) : /* @__PURE__ */ (0, $.jsx)(_, {
						size: "compact",
						icon: Ct,
						title: Y("cleanup:links.noRetry"),
						children: null
					}))
				})
			] }) : C && !I ? /* @__PURE__ */ (0, $.jsx)(_, {
				size: "compact",
				icon: h.total ? Ct : nn,
				title: h.total ? Y("cleanup:links.checkClear") : Y("cleanup:links.nothingChecked"),
				children: h.total ? Be(h) : null
			}) : null]
		}) : null;
	}
	return !R && h?.status === "idle" && M && (R = /* @__PURE__ */ (0, $.jsx)(_, {
		size: "compact",
		icon: nn,
		title: M.total ? Y("cleanup:links.notChecked") : Y("cleanup:links.noLinks"),
		children: M.total ? Y("cleanup:links.notCheckedHint") : null
	})), /* @__PURE__ */ (0, $.jsxs)("section", {
		id: "link-manager",
		"aria-labelledby": "link-manager-title",
		className: "flex min-w-0 scroll-mt-20 flex-col gap-4",
		children: [
			/* @__PURE__ */ (0, $.jsxs)("header", {
				className: "flex flex-wrap items-center justify-between gap-3",
				children: [/* @__PURE__ */ (0, $.jsx)("h2", {
					id: "link-manager-title",
					"data-copy-key": "cleanup.tools.links",
					"data-link-page-heading": "",
					children: Y("cleanup:tools.links")
				}), /* @__PURE__ */ (0, $.jsx)(i, {
					"data-link-check": "",
					leadingIcon: fn,
					disabled: !S || b || M?.total === 0,
					...W(y),
					onClick: () => N(),
					children: Y(y ? "cleanup:links.checking" : C ? "cleanup:links.checkAgain" : "cleanup:links.checkLinks")
				})]
			}),
			p.query.isError && /* @__PURE__ */ (0, $.jsx)(V, {
				titleKey: "cleanup:links.pruneStatusFailed",
				query: p.query
			}),
			t.isError ? /* @__PURE__ */ (0, $.jsx)(V, {
				titleKey: "cleanup:links.statsLoadFailed",
				query: t
			}) : M && /* @__PURE__ */ (0, $.jsxs)("div", {
				className: "flex min-w-0 flex-col gap-3 md:flex-row",
				children: [/* @__PURE__ */ (0, $.jsx)("div", {
					className: "min-w-0 md:w-1/4 md:min-w-46 md:shrink-0",
					children: /* @__PURE__ */ (0, $.jsx)(Z, {
						icon: nn,
						label: Y("cleanup:links.totalLinks"),
						figure: _n(M.total),
						meta: Y("cleanup:links.entitySpread", { count: M.entities })
					})
				}), (Object.keys(M.by_kind).length > 0 || te.length > 0) && /* @__PURE__ */ (0, $.jsxs)("div", {
					className: ze({ className: "flex min-w-0 flex-1 flex-col justify-center gap-3" }),
					children: [Object.keys(M.by_kind).length > 0 && /* @__PURE__ */ (0, $.jsxs)("section", { children: [/* @__PURE__ */ (0, $.jsx)("h3", {
						"data-copy-key": "cleanup.links.types",
						className: "mb-2 text-body-2-medium text-text-secondary",
						children: Y("cleanup:links.types")
					}), /* @__PURE__ */ (0, $.jsx)("ul", {
						"aria-label": Y("cleanup:links.types"),
						className: "flex flex-wrap gap-x-5 gap-y-2",
						children: Object.entries(M.by_kind).map(([e, t]) => /* @__PURE__ */ (0, $.jsxs)("li", {
							className: "inline-flex items-center gap-1.5 text-body-2-medium",
							children: [ee[e] || e, /* @__PURE__ */ (0, $.jsx)(u, {
								variant: "caption",
								color: "neutral",
								children: _n(t)
							})]
						}, e))
					})] }), te.length > 0 && /* @__PURE__ */ (0, $.jsxs)("section", { children: [/* @__PURE__ */ (0, $.jsx)("h3", {
						"data-copy-key": "cleanup.links.topSites",
						className: "mb-2 text-body-2-medium text-text-secondary",
						children: Y("cleanup:links.topSites")
					}), /* @__PURE__ */ (0, $.jsx)("ul", {
						className: "flex min-w-0 flex-wrap gap-x-5 gap-y-2",
						children: te.map(([e, t]) => /* @__PURE__ */ (0, $.jsxs)("li", {
							"data-top-host": "",
							className: "inline-flex min-w-0 max-w-full items-center gap-1.5",
							children: [/* @__PURE__ */ (0, $.jsxs)("a", {
								href: `https://${e}`,
								target: "_blank",
								rel: "noopener noreferrer",
								className: "inline-flex min-w-0 items-center gap-1.5 text-body-2-medium text-text-primary",
								children: [
									/* @__PURE__ */ (0, $.jsx)(ye, { linkId: M.top_host_link_ids?.[e] }),
									/* @__PURE__ */ (0, $.jsx)("span", {
										className: "min-w-0 wrap-anywhere",
										children: e
									}),
									/* @__PURE__ */ (0, $.jsx)(Ee, {
										"aria-hidden": !0,
										className: "size-(--icon-inline) shrink-0"
									})
								]
							}), /* @__PURE__ */ (0, $.jsx)(u, {
								variant: "caption",
								color: "neutral",
								children: /* @__PURE__ */ (0, $.jsx)("span", {
									className: "tabular-nums",
									children: _n(t)
								})
							})]
						}, e))
					})] })]
				})]
			}),
			/* @__PURE__ */ (0, $.jsx)("div", {
				"aria-live": "polite",
				className: "flex flex-col gap-3 empty:hidden",
				children: ie
			}),
			/* @__PURE__ */ (0, $.jsx)("div", {
				className: "min-w-0 empty:hidden",
				children: R
			})
		]
	});
}
// src/react/data-cleanup/organize-card.tsx
var bn = (e, t) => t ? Y("cleanup:organize.applyBodyPath", {
	name: e,
	path: t
}) : Y("cleanup:organize.applyBodyAll", { name: e }), xn = Y("cleanup:organize.rollbackBody"), Sn = 8;
function Cn({ plan: e }) {
	return /* @__PURE__ */ (0, $.jsxs)($.Fragment, { children: [/* @__PURE__ */ (0, $.jsx)("ol", {
		className: "mt-2 flex min-w-0 flex-col gap-1",
		children: e.rows.slice(0, Sn).map((e) => /* @__PURE__ */ (0, $.jsxs)("li", {
			className: "flex min-w-0 items-center gap-2 text-caption-1-regular text-text-secondary",
			children: [
				/* @__PURE__ */ (0, $.jsx)("span", {
					"data-middle-truncate": !0,
					title: e.current_path,
					className: "min-w-0 truncate",
					children: Le(e.current_path)
				}),
				/* @__PURE__ */ (0, $.jsx)("span", {
					"aria-hidden": !0,
					children: "→"
				}),
				/* @__PURE__ */ (0, $.jsx)("span", {
					"data-middle-truncate": !0,
					title: e.target_path,
					className: "min-w-0 truncate text-text-primary",
					children: Le(e.target_path)
				})
			]
		}, e.current_path))
	}), e.truncated || e.rows.length > Sn ? /* @__PURE__ */ (0, $.jsx)("p", {
		className: "text-caption-1-regular text-text-secondary",
		children: Y("cleanup:organize.planTruncated")
	}) : null] });
}
function wn({ toast: e, failure: t }) {
	let n = X({
		queryKey: re,
		queryFn: ({ signal: e }) => ot(e)
	}).data, r = n?.locations ?? [], [a, o] = (0, Q.useState)(""), s = r.some((e) => e.location === a) ? a : r[0]?.location ?? "", c = n?.templates?.[s], [l, u] = (0, Q.useState)(null), d = l?.location === s ? l : {
		location: s,
		file: c?.file ?? "",
		dir: c?.dir ?? ""
	}, f = (e) => {
		u({
			...d,
			...e
		}), N.reset();
	}, [m, h] = (0, Q.useState)({
		location: "",
		path: ""
	}), g = m.location === s ? m.path : "", _ = (0, Q.useRef)({
		location: s,
		path: g
	});
	_.current = {
		location: s,
		path: g
	};
	let [x, C] = (0, Q.useState)(null), w = (0, Q.useRef)(null), E = (0, Q.useRef)(null), D = (0, Q.useRef)(null), O = X({
		queryKey: [
			"organize-example",
			d.file,
			d.dir
		],
		queryFn: ({ signal: e }) => st(d.file, d.dir, e),
		enabled: !!n
	}), [k, ee] = (0, Q.useState)("file"), A = (0, Q.useRef)(!1), M = (0, Q.useRef)(null);
	(0, Q.useLayoutEffect)(() => {
		let e = M.current;
		if (!e) return;
		M.current = null;
		let t = (e.field === "file" ? w : E).current;
		t?.focus(), t?.setSelectionRange(e.caret, e.caret);
	});
	let te = () => ({
		location: s,
		path: g.trim(),
		file_template: d.file.trim(),
		dir_template: d.dir.trim()
	}), N = Qt({
		mutationFn: kt,
		onError: (e) => {
			let t = /整理路径/.test(G(e)) ? "path" : p.test(G(e)) ? "dir" : "file";
			C(t), (t === "path" ? D : t === "dir" ? E : w).current?.focus();
		}
	}), P = Qt({
		mutationFn: ({ initial: e }) => Dt(e),
		onSuccess: (e, t) => {
			e.path && t.location === _.current.location && t.path === _.current.path && (h({
				location: t.location,
				path: e.path
			}), C(null), N.reset(), D.current?.focus());
		}
	}), F = Xt({
		queryKey: re,
		queryFn: ({ signal: e }) => ot(e),
		start: Gt,
		jobOf: (e) => e,
		withJob: en,
		onStarted: () => N.reset(),
		onFinish: (n) => {
			if (q.invalidateQueries({
				queryKey: re,
				exact: !0
			}), n.status !== "complete") return;
			let { text: r, failed: i } = Tt(n);
			i ? t(Y("cleanup:tools.organize"), Error(Y("cleanup:organize.rowsFailed", { count: i }))) : e(r.replace(/。$/, ""));
		}
	}), ne = F.running || F.start.isPending, z = F.query.error, oe = JSON.stringify(N.variables) === JSON.stringify(te()), B = oe ? N.data : void 0, se = Number(B?.counts?.change || 0), ce = j[s] || s, V = (e) => {
		f(e), C(null), N.reset();
	}, le = (e) => {
		let t = (k === "file" ? w : E).current, n = d[k], r = A.current ? t?.selectionStart ?? n.length : n.length, i = A.current ? t?.selectionEnd ?? r : r, a = `{${e}}`;
		M.current = {
			field: k,
			caret: r + a.length
		}, V({ [k]: n.slice(0, r) + a + n.slice(i) });
	}, ue = () => {
		N.isPending || ne || !s || (F.dismiss(), F.start.reset(), C(null), N.mutate(te()));
	}, de = () => {
		let e = N.variables;
		e && B && se && Ue({
			title: Y("cleanup:tools.organize"),
			body: bn(ce, e.path),
			confirmLabel: Y("cleanup:tools.organize"),
			onConfirm: async () => {
				await F.start.mutateAsync({
					kind: "apply",
					request: e
				}), Pt({
					...n?.templates ?? {},
					[e.location]: {
						file: e.file_template,
						dir: e.dir_template
					}
				});
			}
		});
	}, fe = () => void Ue({
		title: Y("cleanup:organize.rollbackTitle"),
		body: xn,
		confirmLabel: Y("cleanup:organize.rollbackConfirm"),
		onConfirm: () => F.start.mutateAsync({ kind: "rollback" })
	}), H = null, pe = !!se && !ne && !F.outcome && !z, U = F.job, me = F.outcome;
	if (z) H = /* @__PURE__ */ (0, $.jsx)(L, {
		tone: "error",
		title: /* @__PURE__ */ (0, $.jsx)("span", {
			"data-copy-key": "cleanup.organize.statusUnavailable",
			children: Y("cleanup:organize.statusUnavailable")
		}),
		action: /* @__PURE__ */ (0, $.jsx)(i, {
			size: "small",
			variant: "secondary",
			disabled: F.query.isFetching,
			onClick: () => void F.query.refetch(),
			children: Y("cleanup:shared.retry")
		}),
		children: G(z)
	});
	else if (U?.status === "running") {
		let e = K(U) || Ht(U) || Y("cleanup:organize.running");
		H = /* @__PURE__ */ (0, $.jsx)(Te, {
			embedded: !0,
			kind: Ae("organize", U.stage_code),
			label: e,
			value: Math.min(U.checked || 0, U.total || 0),
			total: U.total
		});
	} else if (me?.status === "failed") H = /* @__PURE__ */ (0, $.jsx)(L, {
		tone: "error",
		title: Y("cleanup:organize.incomplete"),
		children: K(me, "error") || Y("cleanup:shared.checkTaskLogFiles")
	});
	else if (me) {
		let { text: e, failed: t } = Tt(me);
		H = /* @__PURE__ */ (0, $.jsx)(L, {
			tone: t ? "warning" : "success",
			title: Y(t ? "cleanup:shared.partiallyCompleted" : "cleanup:organize.result"),
			children: e
		});
	} else F.start.isError ? H = /* @__PURE__ */ (0, $.jsx)(L, {
		tone: "error",
		title: Y("cleanup:organize.failed"),
		children: G(F.start.error)
	}) : N.isPending ? H = /* @__PURE__ */ (0, $.jsx)(Te, {
		embedded: !0,
		kind: Ae("organize", "organize.checkingPlan"),
		label: Y("cleanup:organize.checkingPlan")
	}) : N.isError && oe ? H = /* @__PURE__ */ (0, $.jsx)(L, {
		tone: "error",
		title: Y("cleanup:organize.previewFailed"),
		children: G(N.error)
	}) : B && (H = /* @__PURE__ */ (0, $.jsxs)($.Fragment, { children: [/* @__PURE__ */ (0, $.jsx)(L, {
		tone: "neutral",
		title: Y("cleanup:organize.previewResult"),
		children: Ot(B)
	}), se ? /* @__PURE__ */ (0, $.jsx)(Cn, { plan: B }) : null] }));
	return /* @__PURE__ */ (0, $.jsxs)(v, {
		layout: "stack",
		id: "organize",
		labelledBy: "cleanup-organize-title",
		attributes: { "data-cleanup-organize": "" },
		footer: /* @__PURE__ */ (0, $.jsxs)($.Fragment, { children: [
			n?.last_batch ? /* @__PURE__ */ (0, $.jsx)(i, {
				variant: "secondary",
				disabled: !!z,
				...W(ne),
				onClick: fe,
				children: Y("cleanup:organize.rollbackLastBatch")
			}) : null,
			/* @__PURE__ */ (0, $.jsx)(i, {
				variant: pe ? "secondary" : "primary",
				disabled: !r.length || ne || !!z,
				...W(N.isPending),
				onClick: ue,
				children: Y("cleanup:organize.preview")
			}),
			pe ? /* @__PURE__ */ (0, $.jsx)(i, {
				variant: "primary",
				onClick: de,
				children: Y("cleanup:organize.apply")
			}) : null
		] }),
		children: [
			/* @__PURE__ */ (0, $.jsx)(y, {
				id: "cleanup-organize-title",
				gap: "medium",
				children: Y("cleanup:organize.title")
			}),
			/* @__PURE__ */ (0, $.jsx)("p", {
				className: "text-body-regular text-text-secondary",
				children: ae
			}),
			/* @__PURE__ */ (0, $.jsxs)("div", {
				className: "mt-3 flex flex-col gap-3",
				children: [
					/* @__PURE__ */ (0, $.jsxs)("div", {
						"data-organize-scope": !0,
						className: "flex min-w-0 flex-wrap items-start gap-2",
						children: [r.length ? /* @__PURE__ */ (0, $.jsx)(_e, {
							"aria-label": Y("cleanup:organize.storageLabel"),
							prefix: Y("cleanup:organize.storagePrefix"),
							className: "w-fit min-w-25",
							selectedKey: s || null,
							onSelectionChange: (e) => {
								e !== null && (o(String(e)), h({
									location: String(e),
									path: ""
								}), C(null), N.reset(), P.reset(), A.current = !1);
							},
							children: r.map((e) => /* @__PURE__ */ (0, $.jsxs)(ve, {
								id: e.location,
								textValue: j[e.location] || e.location,
								children: [/* @__PURE__ */ (0, $.jsx)(xe, { mark: I[e.location] || "database" }), j[e.location] || e.location]
							}, e.location))
						}) : null, /* @__PURE__ */ (0, $.jsxs)("div", {
							className: "flex min-w-0 basis-64 flex-1 items-start gap-2",
							children: [/* @__PURE__ */ (0, $.jsx)(T, {
								"aria-label": Y("cleanup:organize.pathLabel"),
								className: "min-w-0 flex-1",
								placeholder: Y("cleanup:organize.pathPlaceholder"),
								name: "organize-path",
								autoComplete: "off",
								spellCheck: "false",
								value: g,
								ref: D,
								isInvalid: x === "path",
								onChange: (e) => {
									h({
										location: s,
										path: e
									}), C(null), N.reset(), P.reset();
								}
							}), /* @__PURE__ */ (0, $.jsx)(S, {
								icon: b,
								"aria-label": Y("cleanup:organize.choosePath"),
								...W(P.isPending),
								onClick: () => P.mutate({
									initial: g || r.find((e) => e.location === s)?.roots[0] || "",
									location: s,
									path: g
								})
							})]
						})]
					}),
					/* @__PURE__ */ (0, $.jsx)("p", {
						className: "text-caption-1-regular text-text-secondary",
						children: R
					}),
					P.isError ? /* @__PURE__ */ (0, $.jsxs)(L, {
						tone: "error",
						title: Y("cleanup:organize.pickerFailed"),
						children: [G(P.error), Y("cleanup:organize.pickerFallback")]
					}) : null,
					/* @__PURE__ */ (0, $.jsx)(T, {
						label: Y("cleanup:organize.fileTemplate"),
						placeholder: "{code}[ {title}]",
						value: d.file,
						ref: w,
						spellCheck: "false",
						isInvalid: x === "file",
						onFocus: () => {
							ee("file"), A.current = !0;
						},
						onChange: (e) => V({ file: e })
					}),
					/* @__PURE__ */ (0, $.jsx)(T, {
						label: Y("cleanup:organize.dirTemplate"),
						placeholder: Y("cleanup:organize.dirTemplatePlaceholder"),
						value: d.dir,
						ref: E,
						spellCheck: "false",
						isInvalid: x === "dir",
						onFocus: () => {
							ee("dir"), A.current = !0;
						},
						onChange: (e) => V({ dir: e })
					}),
					n?.presets?.length ? /* @__PURE__ */ (0, $.jsxs)("div", {
						className: "flex flex-col gap-2",
						role: "group",
						"aria-label": Y("cleanup:organize.applyPreset"),
						children: [/* @__PURE__ */ (0, $.jsx)("p", {
							className: "text-caption-1-medium text-text-secondary",
							children: Y("cleanup:organize.applyPreset")
						}), /* @__PURE__ */ (0, $.jsx)("div", {
							className: "flex flex-wrap gap-2",
							children: n.presets.map((e) => {
								let t = He(e, "label");
								return /* @__PURE__ */ (0, $.jsx)(i, {
									variant: "secondary",
									size: "small",
									title: e.example || t,
									className: "max-w-full [&>span]:min-w-0 [&>span]:shrink",
									onClick: () => {
										V({
											file: e.file,
											dir: e.dir
										}), A.current = !1;
									},
									children: /* @__PURE__ */ (0, $.jsx)("span", {
										className: "truncate",
										children: t
									})
								}, e.id || e.label);
							})
						})]
					}) : null,
					/* @__PURE__ */ (0, $.jsxs)("p", {
						"aria-live": "polite",
						"aria-busy": O.isFetching,
						"data-organize-example": "",
						className: "text-caption-1-regular text-text-secondary",
						children: [Y("cleanup:organize.examplePath"), /* @__PURE__ */ (0, $.jsx)("code", {
							className: "wrap-anywhere",
							children: O.data?.example || O.data?.error || (O.isError ? G(O.error) : Y("cleanup:organize.previewLoading"))
						})]
					}),
					n?.placeholders?.length ? /* @__PURE__ */ (0, $.jsxs)("div", {
						className: "flex flex-col gap-2",
						role: "group",
						"aria-label": Y("cleanup:organize.insertParameter"),
						children: [/* @__PURE__ */ (0, $.jsxs)("p", {
							className: "text-caption-1-regular text-text-secondary",
							"aria-live": "polite",
							children: [/* @__PURE__ */ (0, $.jsx)("strong", {
								className: "text-caption-1-semibold text-text-primary",
								children: Y("cleanup:organize.insertParameter")
							}), Y("cleanup:organize.insertTarget", { target: Y(k === "file" ? "cleanup:organize.fileTemplate" : "cleanup:organize.dirTemplate") })]
						}), /* @__PURE__ */ (0, $.jsx)("div", {
							className: "flex flex-wrap gap-1",
							children: n.placeholders.map((e) => {
								let t = Bt(`labels.organizeTemplates.placeholder.${e.key}`, e.label);
								return /* @__PURE__ */ (0, $.jsx)(i, {
									variant: "ghost",
									size: "small",
									"aria-label": `${t} {${e.key}}`,
									onClick: () => le(e.key),
									children: /* @__PURE__ */ (0, $.jsxs)("span", {
										className: "inline-flex flex-wrap items-center gap-x-1.5",
										children: [/* @__PURE__ */ (0, $.jsx)("code", { children: `{${e.key}}` }), /* @__PURE__ */ (0, $.jsx)("span", {
											className: "text-text-secondary",
											children: t
										})]
									})
								}, e.key);
							})
						})]
					}) : null,
					/* @__PURE__ */ (0, $.jsx)("p", {
						className: "text-caption-1-regular text-text-secondary",
						children: ie
					})
				]
			}),
			/* @__PURE__ */ (0, $.jsx)("div", {
				"aria-live": "polite",
				className: "mt-3 flex flex-col gap-2 empty:hidden",
				children: H
			})
		]
	});
}
// src/react/data-cleanup/orphan-records-card.tsx
var Tn = J("play"), En = Object.fromEntries([
	...le,
	["rating", Y("catalog:shared.rating")],
	["play_count", Y("catalog:catalogList.plays")],
	["last_played", Y("catalog:catalogList.lastWatched")],
	["o_count", Y("catalog:catalogList.climaxCount")]
]), Dn = () => q.invalidateQueries({
	queryKey: z,
	exact: !0
});
function On(e, t) {
	return Ue({
		title: Y("cleanup:orphans.deleteRecord"),
		holdToConfirm: !0,
		body: Nt(e.records) ? Y("cleanup:orphans.deleteBodyWithActivity", {
			name: e.name,
			records: Nt(e.records)
		}) : Y("cleanup:orphans.deleteBody", { name: e.name }),
		confirmLabel: Y("cleanup:orphans.deleteRecord"),
		danger: !0,
		onConfirm: t
	});
}
async function kn(e, t) {
	t((await Mt(e.id)).blocked.length ? Y("cleanup:orphans.fileRestored", { name: e.name }) : Y("cleanup:orphans.recordDeleted", { name: e.name })), Dn();
}
function An({ item: e, toast: t }) {
	let [n, r] = (0, Q.useState)(e.candidates[0]?.id ?? null), a = Qt({
		mutationFn: () => Ie(e.id, Number(n)),
		onSuccess: () => {
			let r = e.candidates.find((e) => e.id === n);
			t(Y("cleanup:orphans.attached", {
				name: e.name,
				target: r?.name ?? Y("cleanup:orphans.selectedFile")
			})), Dn();
		},
		onError: (e) => t(G(e))
	}), o = Qt({ mutationFn: () => kn(e, t) }), s = () => {
		On(e, () => o.mutateAsync());
	}, c = a.isPending || o.isPending;
	return /* @__PURE__ */ (0, $.jsxs)("span", {
		className: "flex min-w-0 flex-wrap items-center gap-2",
		children: [
			/* @__PURE__ */ (0, $.jsx)(i, {
				variant: "secondary",
				size: "small",
				...W(c),
				onClick: s,
				children: Y("cleanup:orphans.deleteRecord")
			}),
			e.candidates.length ? /* @__PURE__ */ (0, $.jsx)(_e, {
				"data-orphan-target": "",
				"aria-label": Y("cleanup:orphans.targetLabel", { name: e.name }),
				prefix: Y("cleanup:orphans.targetPrefix"),
				className: "w-52",
				selectedKey: n,
				onSelectionChange: (e) => {
					e !== null && r(Number(e));
				},
				children: e.candidates.map((e) => /* @__PURE__ */ (0, $.jsx)(ve, {
					id: e.id,
					textValue: Re(e),
					children: Re(e)
				}, e.id))
			}) : null,
			e.candidates.length ? /* @__PURE__ */ (0, $.jsx)(i, {
				variant: "primary",
				size: "small",
				disabled: n === null,
				...W(c),
				onClick: () => a.mutate(),
				children: Y("cleanup:orphans.moveActivity")
			}) : null
		]
	});
}
function jn({ item: e }) {
	return /* @__PURE__ */ (0, $.jsxs)("span", {
		className: "flex min-w-0 items-center gap-3",
		children: [/* @__PURE__ */ (0, $.jsxs)("span", {
			className: "relative inline-grid aspect-16/10 w-24 flex-none place-items-center max-cleanup-tight:hidden overflow-hidden rounded-lg border border-separator-border bg-media-placeholder text-text-tertiary",
			children: [/* @__PURE__ */ (0, $.jsx)(Tn, {
				"aria-hidden": !0,
				className: "size-5"
			}), e.has_thumb ? /* @__PURE__ */ (0, $.jsx)(C, {
				src: `/thumb?id=${e.id}&c=4`,
				alt: "",
				loading: "lazy",
				className: "absolute inset-0 size-full object-contain"
			}) : null]
		}), /* @__PURE__ */ (0, $.jsxs)("span", {
			className: "flex min-w-0 flex-1 flex-col gap-0.5",
			children: [/* @__PURE__ */ (0, $.jsx)("span", {
				title: e.name,
				className: "truncate text-body-regular text-text-primary",
				children: e.name
			}), /* @__PURE__ */ (0, $.jsxs)("small", {
				className: "flex min-w-0 items-center gap-1.5 text-caption-1-regular text-text-secondary",
				children: [
					e.code ? /* @__PURE__ */ (0, $.jsx)("span", {
						className: "shrink-0",
						children: e.code
					}) : null,
					e.code && e.location ? /* @__PURE__ */ (0, $.jsx)("span", {
						"aria-hidden": "true",
						children: "·"
					}) : null,
					e.location ? /* @__PURE__ */ (0, $.jsx)(be, {
						source: e.location,
						label: j[e.location] || e.location
					}) : null
				]
			})]
		})]
	});
}
function Mn({ toast: e }) {
	let [t, n] = (0, Q.useState)([]), r = X({
		queryKey: z,
		queryFn: ({ signal: e }) => ct(e)
	}), i = r.data?.items ?? [], a = { receipt: e }, o = (t) => {
		let n = [{
			id: "delete",
			label: Y("cleanup:orphans.deleteRecord"),
			icon: g,
			danger: !0,
			run: () => {
				On(t, () => kn(t, e));
			}
		}];
		return t.candidates.length && n.unshift({
			id: "target",
			label: Y("cleanup:orphans.targetLabel", { name: t.name }),
			icon: xt,
			run: (e) => {
				e.querySelector("[data-orphan-target] button")?.click();
			}
		}), n;
	}, s = (e) => {
		let t = null;
		return {
			key: "purge",
			label: Y("cleanup:orphans.deleteSelectedCount", { count: e }),
			reversal: "irreversible",
			danger: !0,
			holdToConfirm: !0,
			confirm: (e) => ({
				title: Y("cleanup:orphans.deleteSelectedTitle"),
				danger: !0,
				body: Y("cleanup:orphans.deleteSelectedBody", { count: e.length }),
				items: e.map((e) => e.name)
			}),
			run: async (e) => {
				t = await Mt(e.map((e) => e.id));
			},
			receipt: () => t ? Y("cleanup:orphans.purged", { count: t.purged }) + (t.blocked.length ? Y("cleanup:orphans.purgedBlocked", { count: t.blocked.length }) : "") : ""
		};
	}, c = [
		{
			id: "item",
			label: Y("cleanup:shared.video"),
			width: 480,
			min: 320,
			value: (e) => e.name,
			render: (e) => /* @__PURE__ */ (0, $.jsx)(jn, { item: e })
		},
		{
			id: "records",
			label: Y("cleanup:orphans.columnActivity"),
			width: 176,
			min: 144,
			value: (e) => Nt(e.records),
			filter: {
				values: (e) => Object.keys(e.records).filter((t) => e.records[t]),
				option: (e) => ({ label: En[e] || e })
			},
			render: (e) => /* @__PURE__ */ (0, $.jsx)("span", {
				className: "block min-w-0 whitespace-normal wrap-anywhere",
				children: Nt(e.records) || Y("cleanup:shared.none")
			})
		},
		{
			id: "target",
			label: Y("cleanup:shared.actions"),
			width: i.some((e) => e.candidates.length) ? 360 : 128,
			min: 128,
			value: (e) => e.candidates.length,
			render: (t) => /* @__PURE__ */ (0, $.jsx)(An, {
				item: t,
				toast: e
			})
		}
	];
	return /* @__PURE__ */ (0, $.jsx)("section", {
		id: "orphan-records",
		"aria-labelledby": "orphan-records-title",
		className: "flex scroll-mt-20 flex-col gap-4",
		children: r.isError ? /* @__PURE__ */ (0, $.jsxs)(v, {
			layout: "stack",
			labelledBy: "orphan-records-title",
			children: [/* @__PURE__ */ (0, $.jsx)(y, {
				id: "orphan-records-title",
				children: Y("cleanup:tools.orphanRecords")
			}), /* @__PURE__ */ (0, $.jsx)(V, {
				titleKey: "cleanup:orphans.loadFailed",
				query: r
			})]
		}) : /* @__PURE__ */ (0, $.jsx)(h, {
			preferenceId: "orphan-records",
			label: Y("cleanup:orphans.tableLabel"),
			items: i,
			columns: c,
			contextOperations: o,
			title: Y("cleanup:tools.orphanRecords"),
			titleId: "orphan-records-title",
			unit: Y("cleanup:orphans.unit"),
			description: oe,
			rowId: (e) => String(e.id),
			rowLabel: (e) => e.name,
			searchText: (e) => [
				e.name,
				e.code,
				...e.candidates.map((e) => e.name)
			].join(" "),
			selected: t,
			onSelected: n,
			actions: (e) => [{
				items: e,
				host: a,
				action: s(e.length),
				done: () => {
					n([]), Dn();
				}
			}]
		})
	});
}
// src/react/data-cleanup/performer-delete-card.tsx
function Nn({ person: e }) {
	let t = qe("performer", e.k, e.entity_id);
	return /* @__PURE__ */ (0, $.jsxs)("a", {
		href: Ye("performer", e.k, e.entity_id),
		title: t,
		className: "flex min-w-0 items-center gap-3 text-text-primary",
		children: [/* @__PURE__ */ (0, $.jsx)("span", {
			"aria-hidden": !0,
			className: We("relative flex size-8 shrink-0 items-center justify-center overflow-hidden rounded-full bg-media-placeholder text-caption-1-medium", D),
			dangerouslySetInnerHTML: { __html: `<span>${Xe(ht(t))}</span>` + Je({
				kind: "performer",
				id: e.entity_id,
				hasImage: e.has_image,
				version: e.image_version,
				focus: e.avatar_focus,
				thumb: !0
			}) }
		}), /* @__PURE__ */ (0, $.jsx)("span", {
			className: "min-w-0 wrap-anywhere",
			children: t
		})]
	});
}
function Pn(e, t, n) {
	let r = (e) => e.slice(0, 5).join(Y("cleanup:shared.listSeparator")), i = e.length > 5 ? Y("cleanup:performerDelete.moreNames", {
		names: r(e),
		total: e.length
	}) : r(e), a = t.length > 5 ? Y("cleanup:performerDelete.moreExamples", {
		examples: r(t),
		total: t.length
	}) : r(t);
	return [
		Y("cleanup:performerDelete.bodyScope", {
			names: i,
			count: n.total,
			size: gt(n.bytes)
		}),
		Y("cleanup:performerDelete.bodyWarning"),
		...n.shared ? [Y("cleanup:performerDelete.sharedFiles", { count: n.shared })] : [],
		Y("cleanup:performerDelete.bodyExamples", { examples: a })
	].join(Y("cleanup:shared.sentenceGap"));
}
function Fn({ toast: e }) {
	Zt();
	let n = X({
		queryKey: B,
		queryFn: ({ signal: e }) => Ze(e)
	}), [r, a] = (0, Q.useState)([]), [o, s] = (0, Q.useState)(""), [c, l] = (0, Q.useState)(null), [u, f] = (0, Q.useState)(""), p = {
		receipt: e,
		failure: (e) => f(G(e))
	}, m = (0, Q.useMemo)(() => [
		{
			id: "name",
			label: Y("cleanup:shared.actress"),
			width: 280,
			min: 160,
			value: (e) => e.k,
			filter: {
				values: (e) => e.k,
				option: (e, t) => ({
					label: qe("performer", e, t?.entity_id),
					searchTerms: t?.aliases,
					leading: t && /* @__PURE__ */ (0, $.jsx)(d, { person: {
						...t,
						id: t.entity_id,
						name: e
					} })
				})
			},
			render: (e) => /* @__PURE__ */ (0, $.jsx)(Nn, { person: e })
		},
		{
			id: "works",
			label: Y("cleanup:shared.videos"),
			width: 104,
			min: 80,
			value: (e) => e.n,
			filter: {
				range: "count",
				value: (e) => e.n
			},
			render: (e) => Y("cleanup:performerDelete.videoCount", { count: e.n })
		},
		{
			id: "files",
			label: Y("cleanup:shared.files"),
			width: 104,
			min: 80,
			value: (e) => e.file_count,
			filter: {
				range: "count",
				value: (e) => e.file_count
			},
			render: (e) => Y("cleanup:performerDelete.fileCount", { count: e.file_count })
		},
		{
			id: "bytes",
			label: Y("cleanup:performerDelete.columnSize"),
			width: 136,
			min: 104,
			value: (e) => e.bytes,
			filter: {
				range: "size",
				value: (e) => e.bytes
			},
			render: (e) => gt(e.bytes)
		}
	], []), _ = o.toLocaleLowerCase(), b = (n.data?.items || []).filter((e) => !_ || [
		e.k,
		qe("performer", e.k, e.entity_id),
		...e.aliases
	].some((e) => e.toLocaleLowerCase().includes(_))), x = () => {
		let e = null, t = null;
		return {
			key: "performer-delete",
			label: Y("cleanup:performerDelete.deleteSelected"),
			reversal: "irreversible",
			danger: !0,
			holdToConfirm: !0,
			confirm: async (t) => {
				f("");
				let n = await Qe(t.map((e) => e.entity_id));
				if (!n.total) throw Error(Y("cleanup:performerDelete.nothingToDelete"));
				e = n;
				let r = n.performers.map((e) => qe("performer", e.name, e.id)), i = [...new Set(n.items.map((e) => e.code || e.name || `#${e.id}`))];
				return {
					title: Y("cleanup:performerDelete.confirmTitle"),
					confirmLabel: Y("cleanup:performerDelete.confirm"),
					danger: !0,
					body: Pn(r, i, n)
				};
			},
			run: async () => {
				t = await Ke(e), l(t), await Promise.all([q.invalidateQueries({
					queryKey: B,
					exact: !0
				}), q.invalidateQueries({
					queryKey: we,
					exact: !0
				})]);
			},
			receipt: () => t ? Y("cleanup:performerDelete.purged", { count: t.purged }) + (t.blocked.length ? Y("cleanup:performerDelete.doneBlocked", { count: t.blocked.length }) : "") : ""
		};
	}, S = c ? [
		...c.blocked.map((e) => ({
			path: e.path,
			reason: Bt(e.reason_code ?? "", e.reason, e.reason_params)
		})),
		...c.cleanup_pending,
		...c.cache_blocked.map((e) => ({
			path: e.name,
			reason: e.reason
		}))
	] : [];
	return /* @__PURE__ */ (0, $.jsxs)("section", {
		id: "batch-delete",
		className: "flex min-w-0 scroll-mt-20 flex-col gap-3",
		"aria-label": Y("cleanup:tools.bulkDelete"),
		children: [
			n.isPending ? /* @__PURE__ */ (0, $.jsx)("div", { dangerouslySetInnerHTML: { __html: Ve("batch-delete") } }) : n.isError ? /* @__PURE__ */ (0, $.jsxs)(v, {
				layout: "stack",
				labelledBy: "batch-delete-title",
				children: [/* @__PURE__ */ (0, $.jsx)(y, {
					id: "batch-delete-title",
					children: Y("cleanup:tools.bulkDelete")
				}), /* @__PURE__ */ (0, $.jsx)(L, {
					tone: "error",
					title: Y("cleanup:performerDelete.loadFailed"),
					action: /* @__PURE__ */ (0, $.jsx)(i, {
						variant: "secondary",
						size: "small",
						onClick: () => void n.refetch(),
						children: Y("cleanup:shared.retry")
					}),
					children: G(n.error)
				})]
			}) : /* @__PURE__ */ (0, $.jsx)(h, {
				preferenceId: "performer-delete",
				label: Y("cleanup:performerDelete.tableLabel"),
				title: Y("cleanup:tools.bulkDelete"),
				titleId: "batch-delete-title",
				unit: Y("cleanup:performerDelete.unit"),
				description: t,
				items: b,
				columns: m,
				rowId: (e) => String(e.entity_id),
				rowLabel: (e) => qe("performer", e.k, e.entity_id),
				selected: r,
				onSelected: a,
				toolbarActions: /* @__PURE__ */ (0, $.jsx)(w, {
					label: Y("cleanup:performerDelete.search"),
					value: o,
					onQuery: (e) => {
						s(e), a([]);
					}
				}),
				actions: (e, t) => [{
					action: x(),
					items: e,
					host: p,
					done: t,
					rowAction: {
						label: Y("cleanup:performerDelete.deleteVideosForRow"),
						icon: g
					}
				}]
			}),
			u ? /* @__PURE__ */ (0, $.jsx)(L, {
				tone: "error",
				title: Y("cleanup:performerDelete.planFailed"),
				children: u
			}) : null,
			c ? /* @__PURE__ */ (0, $.jsx)(L, {
				tone: S.length ? "warning" : "info",
				title: Y("cleanup:performerDelete.purged", { count: c.purged }),
				extra: S.length ? /* @__PURE__ */ (0, $.jsx)("div", {
					className: "flex flex-col gap-2 text-body-2-regular wrap-anywhere",
					children: S.slice(0, 5).map((e, t) => /* @__PURE__ */ (0, $.jsx)("p", { children: Y("shell:format.withNote", {
						text: e.path,
						note: e.reason
					}) }, t))
				}) : null,
				children: S.length ? Y("cleanup:performerDelete.partialFailure", {
					count: c.blocked.length,
					quarantined: c.cleanup_pending.length,
					cacheFiles: c.cache_blocked.length
				}) : Y("cleanup:performerDelete.done")
			}) : null
		]
	});
}
// src/react/data-cleanup/resource-sync-card.tsx
var In = J("git-compare"), Ln = J("rotate-cw"), Rn = Y("cleanup:resourceSync.cleanUpDead"), zn = "px-6 py-3", Bn = "inline-grid w-full grid-flow-col auto-cols-fr gap-4 max-plain-stat-pair:grid-flow-row max-plain-stat-pair:grid-cols-2 max-plain-stat-single:grid-cols-1", Vn = (e) => Number(e || 0).toLocaleString();
function Hn({ scan: e, partial: t = !1 }) {
	let n = e.cache ?? {
		files: 0,
		bytes: 0
	};
	return /* @__PURE__ */ (0, $.jsxs)($.Fragment, { children: [/* @__PURE__ */ (0, $.jsx)("div", {
		className: Bn,
		children: (e.sources ?? []).map((e) => {
			let t = e.online ? "cleanup:resourceSync.online" : "cleanup:resourceSync.offline";
			return /* @__PURE__ */ (0, $.jsxs)(Z, {
				label: me[e.location] || Y("cleanup:resourceSync.storageFallback"),
				icon: () => /* @__PURE__ */ (0, $.jsx)(xe, { mark: I[e.location] ?? "database" }),
				figure: e.online ? Y("cleanup:resourceSync.missingCount", { count: Number(e.missing || 0) }) : "—",
				meta: e.online ? Vt(e) : Y("cleanup:resourceSync.skipped", { summary: Vt(e) }),
				children: [/* @__PURE__ */ (0, $.jsx)("div", {
					className: "absolute end-4 top-4",
					children: /* @__PURE__ */ (0, $.jsx)(on, {
						online: e.online,
						children: /* @__PURE__ */ (0, $.jsx)("span", {
							"data-copy-key": t.replace(":", "."),
							children: Y(t)
						})
					})
				}), e.online && e.unreadable > 0 && /* @__PURE__ */ (0, $.jsx)("div", {
					"data-snapshot-status": "",
					children: /* @__PURE__ */ (0, $.jsxs)(Ce, {
						tone: "warning",
						children: [
							Vn(e.unreadable),
							" ",
							Y("cleanup:resourceSync.unreadableDirs")
						]
					})
				})]
			}, e.location);
		})
	}), !t && /* @__PURE__ */ (0, $.jsxs)("div", {
		className: Bn,
		children: [
			/* @__PURE__ */ (0, $.jsx)(Z, {
				icon: N,
				accent: 0,
				label: Y("cleanup:resourceSync.toPurge"),
				figure: Y("cleanup:resourceSync.purgeCount", { count: Number(jt(e) || 0) }),
				meta: Y("cleanup:resourceSync.purgeHint")
			}),
			/* @__PURE__ */ (0, $.jsx)(Z, {
				icon: De,
				accent: 1,
				label: Y("cleanup:resourceSync.toVanish"),
				figure: Y("cleanup:resourceSync.vanishCount", { count: Number(e.vanish || 0) }),
				meta: Y("cleanup:resourceSync.vanishHint")
			}),
			/* @__PURE__ */ (0, $.jsx)(Z, {
				icon: yt,
				accent: 2,
				label: Y("cleanup:resourceSync.emptyDirs"),
				figure: Y("cleanup:resourceSync.emptyDirCount", { count: Number(e.empty || 0) }),
				meta: Y("cleanup:resourceSync.emptyDirsHint")
			}),
			/* @__PURE__ */ (0, $.jsx)(Z, {
				icon: Oe,
				accent: 3,
				label: Y("cleanup:resourceSync.cache"),
				figure: Y("cleanup:resourceSync.cacheCount", { count: Number(n.files || 0) }),
				meta: n.files ? gt(n.bytes) : ""
			})
		]
	})] });
}
function Un({ toast: t, writeAccess: n }) {
	let r = Xt({
		queryKey: fe,
		queryFn: ({ signal: e }) => dt(e),
		start: Kt,
		onFinish: (e) => {
			if (q.invalidateQueries({
				queryKey: we,
				exact: !0
			}), q.invalidateQueries({
				queryKey: H,
				exact: !0
			}), e.status !== "complete") return;
			let { done: n, left: r } = Ne(e);
			r ? t(Y("cleanup:resourceSync.applyLeftovers", {
				done: Vn(n),
				count: Number(r || 0)
			}), { warning: !0 }) : t(Y("cleanup:resourceSync.cleaned"));
		}
	}), o = Xt({
		queryKey: H,
		queryFn: ({ signal: e }) => ft(e),
		start: qt,
		onStarted: () => r.dismiss()
	}), s = o.start.isPending ? void 0 : o.job, c = o.running || o.start.isPending, l = r.running || r.start.isPending, u = !!o.job && !!r.job, d = u && n?.readOnly === !1, f = s?.status === "complete" || s?.status === "failed", p = Y(c ? "cleanup:resourceSync.scanning" : f ? "cleanup:resourceSync.scanAgain" : "cleanup:resourceSync.checkFiles"), m = (e) => void Ue({
		holdToConfirm: !0,
		title: Rn,
		body: Me(e),
		confirmLabel: Rn,
		danger: !0,
		onConfirm: () => r.start.mutateAsync(e.scan_id || "")
	}), h = o.start.isPending || o.start.isError ? null : r.outcome, g = (e) => {
		let t = Ne(e).left > 0;
		return /* @__PURE__ */ (0, $.jsx)(L, {
			tone: t ? "warning" : "success",
			title: Y(t ? "cleanup:shared.partiallyCompleted" : "cleanup:resourceSync.cleanupResult"),
			children: Fe(e, gt)
		});
	}, _ = null, b = null;
	if (h?.status === "failed") b = /* @__PURE__ */ (0, $.jsx)(L, {
		tone: "error",
		title: Y("cleanup:resourceSync.cleanupIncomplete"),
		action: /* @__PURE__ */ (0, $.jsx)(a, {
			href: "/tasks",
			size: "small",
			variant: "secondary",
			children: /* @__PURE__ */ (0, $.jsx)("span", {
				"data-copy-key": "shell.routeTitle.tasks",
				children: Y("shell:routeTitle.tasks")
			})
		}),
		children: K(h, "error") || Y("cleanup:shared.checkTaskLogFiles")
	});
	else if (h) b = g(h);
	else if (r.running) _ = /* @__PURE__ */ (0, $.jsx)(Te, {
		embedded: !0,
		kind: Ae("resource-apply"),
		label: K(r.job) || Y("cleanup:resourceSync.applying")
	});
	else if (o.start.isError) b = /* @__PURE__ */ (0, $.jsx)(L, {
		tone: "error",
		title: Y("cleanup:resourceSync.scanFailed"),
		children: G(o.start.error)
	});
	else if (o.query.isError && s) b = /* @__PURE__ */ (0, $.jsx)(V, {
		titleKey: "cleanup:resourceSync.scanStatusUnavailable",
		query: o.query,
		className: zn
	});
	else if (s?.status === "running") {
		let t = zt(s);
		_ = /* @__PURE__ */ (0, $.jsx)(Te, {
			embedded: !0,
			kind: Ae("resource-scan"),
			label: t,
			labelContent: s.total_sources ? /* @__PURE__ */ (0, $.jsx)(e, { value: t }) : t,
			value: s.completed_sources,
			total: s.total_sources
		}), s.sources?.length && (b = /* @__PURE__ */ (0, $.jsx)(Hn, {
			scan: s,
			partial: !0
		}));
	} else if (s?.status === "failed") b = /* @__PURE__ */ (0, $.jsxs)($.Fragment, { children: [s.sources?.length ? /* @__PURE__ */ (0, $.jsx)(Hn, {
		scan: s,
		partial: !0
	}) : null, /* @__PURE__ */ (0, $.jsx)(L, {
		tone: "error",
		title: Y("cleanup:resourceSync.scanFailed"),
		children: K(s, "error") || Y("cleanup:resourceSync.backgroundScanFailed")
	})] });
	else if (s?.status === "complete" && s.applied) b = r.job?.status === "complete" ? g(r.job) : /* @__PURE__ */ (0, $.jsx)(L, {
		tone: "neutral",
		title: Y("cleanup:resourceSync.cleanupResult"),
		children: Y("cleanup:resourceSync.alreadyCleaned")
	});
	else if (s?.status === "complete") {
		let e = _t(s);
		b = /* @__PURE__ */ (0, $.jsxs)($.Fragment, { children: [/* @__PURE__ */ (0, $.jsx)(Hn, { scan: s }), e ? /* @__PURE__ */ (0, $.jsx)(L, {
			tone: "neutral",
			title: Y("cleanup:resourceSync.toClean"),
			action: /* @__PURE__ */ (0, $.jsx)(i, {
				variant: "secondary",
				disabled: !d,
				...W(l),
				onClick: () => {
					d && m(s);
				},
				children: l ? Y("cleanup:resourceSync.applyingButton") : Rn
			}),
			children: Pe(s)
		}) : /* @__PURE__ */ (0, $.jsx)("p", {
			className: "mr-auto text-body-regular text-notification-success-foreground",
			children: Y("cleanup:resourceSync.nothingToClean")
		})] });
	}
	return r.start.isError && !h && (b = /* @__PURE__ */ (0, $.jsxs)($.Fragment, { children: [b, /* @__PURE__ */ (0, $.jsx)(L, {
		tone: "error",
		title: Y("cleanup:resourceSync.cleanupFailed"),
		children: G(r.start.error)
	})] })), /* @__PURE__ */ (0, $.jsxs)("section", {
		id: "resource-sync",
		"aria-labelledby": "resource-sync-title",
		className: "flex scroll-mt-20 flex-col gap-4",
		children: [
			n?.readOnly ? /* @__PURE__ */ (0, $.jsx)(L, {
				tone: "warning",
				action: n.writerUrl ? /* @__PURE__ */ (0, $.jsx)(a, {
					variant: "secondary",
					size: "small",
					href: n.writerUrl,
					children: /* @__PURE__ */ (0, $.jsx)("span", {
						"data-copy-key": "cleanup.resourceSync.goToPrimary",
						children: Y("cleanup:resourceSync.goToPrimary")
					})
				}) : void 0,
				children: n.readOnlyMessage
			}) : null,
			/* @__PURE__ */ (0, $.jsxs)(v, {
				layout: "split",
				labelledBy: "resource-sync-title",
				footer: /* @__PURE__ */ (0, $.jsx)(i, {
					"data-resource-scan": !0,
					leadingIcon: f && !c ? Ln : In,
					disabled: !u,
					...W(c),
					onClick: () => {
						u && !c && o.start.mutate();
					},
					children: p
				}),
				children: [
					/* @__PURE__ */ (0, $.jsx)(y, {
						id: "resource-sync-title",
						gap: "small",
						children: Y("cleanup:tools.resourceSync")
					}),
					/* @__PURE__ */ (0, $.jsx)("p", {
						className: "max-w-190 text-body-2-regular text-text-secondary",
						children: pe
					}),
					/* @__PURE__ */ (0, $.jsxs)("div", {
						"aria-live": "polite",
						className: "mt-4 flex flex-col gap-2 empty:hidden",
						children: [o.query.isPending || r.query.isPending ? /* @__PURE__ */ (0, $.jsx)("div", {
							role: "status",
							"aria-label": Y("cleanup:resourceSync.statusLoading"),
							"data-skeleton": "",
							className: "skeleton-sheen h-6 rounded-md"
						}) : null, _]
					})
				]
			}),
			/* @__PURE__ */ (0, $.jsxs)("div", {
				"aria-live": "polite",
				className: "flex flex-col gap-4 empty:hidden",
				children: [
					!o.job && o.query.isError ? /* @__PURE__ */ (0, $.jsx)(V, {
						titleKey: "cleanup:resourceSync.scanStatusUnavailable",
						query: o.query,
						className: zn
					}) : null,
					r.query.isError ? /* @__PURE__ */ (0, $.jsx)(V, {
						titleKey: "cleanup:resourceSync.applyStatusUnavailable",
						query: r.query,
						className: zn
					}) : null,
					b
				]
			})
		]
	});
}
// src/react/data-cleanup/data-cleanup-tool-page.tsx
function Wn({ toast: e, writeAccess: t }) {
	let n = X({
		queryKey: ne,
		queryFn: ({ signal: e }) => at(e)
	});
	return n.isError ? /* @__PURE__ */ (0, $.jsx)(V, {
		titleKey: "cleanup:resourceSync.storageLoadFailed",
		query: n
	}) : n.isPending ? /* @__PURE__ */ (0, $.jsx)("p", {
		role: "status",
		children: Y("cleanup:resourceSync.storageLoading")
	}) : vt(n.data) ? /* @__PURE__ */ (0, $.jsx)(Un, {
		toast: e,
		writeAccess: t
	}) : /* @__PURE__ */ (0, $.jsxs)(v, {
		layout: "stack",
		label: Y("cleanup:tools.resourceSync"),
		children: [
			/* @__PURE__ */ (0, $.jsx)(y, { children: Y("cleanup:tools.resourceSync") }),
			/* @__PURE__ */ (0, $.jsx)("p", {
				className: "text-body-regular text-text-secondary",
				children: Y("cleanup:resourceSync.noDirectories")
			}),
			/* @__PURE__ */ (0, $.jsx)("a", {
				href: "/settings/library",
				className: "text-body-medium text-accent-600 underline",
				children: Y("cleanup:resourceSync.setUpLibrary")
			})
		]
	});
}
function Gn({ tool: e, toast: t, failure: n, writeAccess: r }) {
	let i = (e) => t(e), a;
	switch (e) {
		case "organize":
			a = /* @__PURE__ */ (0, $.jsx)(wn, {
				toast: i,
				failure: n
			});
			break;
		case "resource-sync":
			a = /* @__PURE__ */ (0, $.jsx)(Wn, {
				toast: t,
				writeAccess: r
			});
			break;
		case "orphan-records":
			a = /* @__PURE__ */ (0, $.jsx)(Mn, { toast: i });
			break;
		case "media-repair":
			a = /* @__PURE__ */ (0, $.jsx)(dn, { toast: i });
			break;
		case "links":
			a = /* @__PURE__ */ (0, $.jsx)(yn, {});
			break;
		case "batch-delete": a = /* @__PURE__ */ (0, $.jsx)(Fn, { toast: i });
	}
	return /* @__PURE__ */ (0, $.jsx)(rn, { children: a });
}
// src/react/data-cleanup/data-cleanup-page.tsx
function Kn(e, t) {
	return e.data === void 0 ? e.isError ? {
		figure: Y("cleanup:overview.loadFailed"),
		state: "error"
	} : {
		figure: Y("cleanup:overview.loading"),
		state: "loading"
	} : t(e.data);
}
function qn({ section: e, label: t, icon: n, accent: r, value: i, open: a }) {
	return /* @__PURE__ */ (0, $.jsx)(Se, {
		onPress: () => a(e),
		busy: i.state === "loading",
		attrs: {
			"data-cleanup-go": e,
			"data-entry-state": i.state
		},
		children: /* @__PURE__ */ (0, $.jsx)(Z, {
			label: t,
			icon: n,
			accent: r,
			figure: i.figure,
			meta: i.meta
		})
	});
}
function Jn({ tool: e, navigate: t }) {
	let n = J(e.icon);
	return /* @__PURE__ */ (0, $.jsx)(cn, {
		label: e.title,
		icon: n,
		summary: e.description,
		attributes: { "data-cleanup-tool": e.key },
		onOpen: () => t(e.path + location.search)
	});
}
var Yn = J("square-check-big"), Xn = J("sparkles"), Zn = J("file-stack"), Qn = J("file-archive"), $n = J("trash"), er = () => {
	for (let e of [
		U,
		ce,
		m,
		E
	]) q.invalidateQueries({
		queryKey: e,
		exact: !0
	});
};
function tr({ toast: e, open: t, navigate: n }) {
	let r = X({
		queryKey: U,
		queryFn: ({ signal: e }) => pt(e)
	}), i = X({
		queryKey: ce,
		queryFn: ({ signal: e }) => lt(e)
	}), a = X({
		queryKey: m,
		queryFn: ({ signal: e }) => $e(e)
	}), o = X({
		queryKey: E,
		queryFn: ({ signal: e }) => et(e)
	}), u = X({
		queryKey: we,
		queryFn: ({ signal: e }) => mt(e)
	});
	return (0, Q.useEffect)(() => {
		let e = c[location.hash];
		e && Et.replace(e + location.search);
	}, []), /* @__PURE__ */ (0, $.jsxs)(rn, { children: [
		/* @__PURE__ */ (0, $.jsxs)("section", {
			"aria-labelledby": "cleanup-pending",
			className: "flex flex-col gap-4",
			children: [/* @__PURE__ */ (0, $.jsx)(ge, {
				id: "cleanup-pending",
				children: Y("cleanup:overview.needsAttention")
			}), /* @__PURE__ */ (0, $.jsxs)("div", {
				className: he,
				children: [
					/* @__PURE__ */ (0, $.jsx)(qn, {
						section: "review",
						label: Y("cleanup:overview.review"),
						icon: Yn,
						accent: 0,
						open: t,
						value: Kn(r, Lt)
					}),
					/* @__PURE__ */ (0, $.jsx)(qn, {
						section: "duplicates",
						label: Y("cleanup:overview.duplicates"),
						icon: Zn,
						accent: 1,
						open: t,
						value: Kn(a, (e) => Number(e.total || 0) ? {
							figure: Y("cleanup:overview.duplicateGroups", { count: Number(e.total) }),
							meta: [Y("cleanup:overview.duplicateFiles", { files: Number(e.files || 0).toLocaleString() }), Y("cleanup:overview.reclaimable", { size: gt(e.reclaimable || 0) })].join(" · ")
						} : {
							figure: Y("cleanup:overview.duplicateGroups", { count: 0 }),
							meta: Y("cleanup:overview.noDuplicates")
						})
					}),
					/* @__PURE__ */ (0, $.jsx)(qn, {
						section: "ads",
						label: Y("cleanup:overview.junkFiles"),
						icon: Qn,
						accent: 2,
						open: t,
						value: Kn(o, (e) => ({
							figure: Y("cleanup:overview.junkUndecided", { count: Number(e.pending_total || 0) }),
							meta: bt(e)
						}))
					}),
					/* @__PURE__ */ (0, $.jsx)(qn, {
						section: "quality",
						label: Y("cleanup:overview.hdUpgrades"),
						icon: Xn,
						accent: 3,
						open: t,
						value: Kn(i, (e) => ({ figure: Y("cleanup:overview.upgradesPending", { count: Number(e.total || 0) }) }))
					}),
					/* @__PURE__ */ (0, $.jsx)(qn, {
						section: "trash",
						label: Y("cleanup:overview.trash"),
						icon: $n,
						accent: 4,
						open: t,
						value: Kn(u, (e) => ({
							figure: Y("cleanup:overview.trashCount", { count: Number(e.total || 0) }),
							meta: e.total ? Y("cleanup:overview.trashSize", { size: gt(e.bytes || 0) }) : Y("cleanup:overview.trashEmptyHint")
						}))
					})
				]
			})]
		}),
		/* @__PURE__ */ (0, $.jsx)("div", {
			id: "libraryProcessing",
			className: "scroll-mt-20",
			children: /* @__PURE__ */ (0, $.jsx)(te, {
				toast: (t) => e(t),
				onComplete: er
			})
		}),
		/* @__PURE__ */ (0, $.jsxs)("section", {
			"aria-labelledby": "cleanup-maintenance",
			className: "flex flex-col gap-4",
			children: [/* @__PURE__ */ (0, $.jsx)(ge, {
				id: "cleanup-maintenance",
				children: Y("cleanup:overview.maintenanceSection")
			}), /* @__PURE__ */ (0, $.jsx)("div", {
				className: s,
				children: l.filter((e) => e.key !== "batch-delete").map((e) => /* @__PURE__ */ (0, $.jsx)(Jn, {
					tool: e,
					navigate: n
				}, e.key))
			})]
		}),
		/* @__PURE__ */ (0, $.jsxs)("section", {
			"aria-labelledby": "cleanup-deletion",
			className: "flex flex-col gap-4",
			children: [/* @__PURE__ */ (0, $.jsx)(ge, {
				id: "cleanup-deletion",
				children: Y("cleanup:overview.deletionSection")
			}), /* @__PURE__ */ (0, $.jsx)("div", {
				className: s,
				children: l.filter((e) => e.key === "batch-delete").map((e) => /* @__PURE__ */ (0, $.jsx)(Jn, {
					tool: e,
					navigate: n
				}, e.key))
			})]
		})
	] });
}
export { tr as DataCleanupPage, Gn as DataCleanupToolPage };

//# debugId=b28f0463-491c-4998-9de2-c1ebe729d3d4