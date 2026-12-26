(function() {
	try {
		var e = typeof globalThis < "u" ? globalThis : typeof window < "u" ? window : typeof global < "u" ? global : typeof self < "u" ? self : {}, t = new e.Error().stack;
		t && (e._sentryDebugIds = e._sentryDebugIds || {}, e._sentryDebugIds[t] = "a02810aa-6516-40ea-918d-e0d1c591eb53", e._sentryDebugIdIdentifier = "sentry-dbid-a02810aa-6516-40ea-918d-e0d1c591eb53");
	} catch {}
})();
import { ActionMenu as e, ActionMenuItem as t, Button as n, EmptyFocusButton as r, EmptyState as i, IndexSearch as a, Input as o, MixCard as s, ModalFrame as c, ModalHeader as l, ObjectOrderDialog as u, PLAYLISTS_KEY as d, RetryNote as f, __toESM as p, busyProps as m, confirmModal as h, createPlaylist as g, deletePlaylist as _, errorMessage as v, fetchPlaylist as y, fetchPlaylists as b, fillPlaylistCovers as ee, keepPlaylist as x, playlistFlipImages as S, playlistPoster as C, queryClient as w, recreatePlaylist as T, refreshPlaylists as E, renamePlaylist as D, reorderPlaylist as O, require_jsx_runtime as k, require_react as A, resumeAssetId as j, spriteGlyph as M, t as N, useMutation as P, useQuery as F } from "./peach-app.js";
// src/react/playlists/playlists-page.tsx
var I = /* @__PURE__ */ p(A(), 1), L = k(), R = M("ellipsis"), z = M("pencil"), B = M("trash"), V = M("playlist"), H = M("image"), U = N("catalog:playlistsPage.nameRequired"), W = (e) => async () => {
	try {
		await e();
	} finally {
		E();
	}
};
function G({ toast: e }) {
	let [t, r] = (0, I.useState)(""), [i, a] = (0, I.useState)(""), s = P({
		mutationFn: (e) => g(e),
		onSuccess: (t) => {
			r(""), a(""), E(), e(N("catalog:playlistsPage.created"), { undo: W(() => _(t.playlist.id)) });
		},
		onError: (e) => a(v(e) || N("catalog:playlistsPage.createFailed"))
	});
	return /* @__PURE__ */ (0, L.jsxs)("form", {
		"data-playlist-create": "",
		"aria-label": N("catalog:playlistsPage.create"),
		onSubmit: (e) => {
			e.preventDefault(), s.isPending || (t.trim() ? s.mutate(t) : a(U));
		},
		className: "flex flex-wrap items-end gap-2",
		children: [/* @__PURE__ */ (0, L.jsx)("div", {
			className: "min-w-50 max-w-80 flex-1 basis-50 max-board-narrow:min-w-0 max-board-narrow:max-w-none",
			children: /* @__PURE__ */ (0, L.jsx)(o, {
				label: N("catalog:playlistsPage.newPlaylistLabel"),
				placeholder: N("catalog:playlistsPage.enterName"),
				maxLength: 80,
				value: t,
				onChange: (e) => {
					r(e), a("");
				},
				validationBehavior: "aria",
				isInvalid: !!i,
				hint: i || void 0
			})
		}), /* @__PURE__ */ (0, L.jsx)(n, {
			type: "submit",
			...m(s.isPending),
			children: N("catalog:playlistsPage.createButton")
		})]
	});
}
function K({ target: e, close: t, toast: r }) {
	let [i, a] = (0, I.useState)(""), [s, u] = (0, I.useState)(""), d = (0, I.useRef)(null);
	(0, I.useEffect)(() => {
		if (!e) return;
		a(e.name), u("");
		let t = requestAnimationFrame(() => {
			d.current?.focus(), d.current?.select();
		});
		return () => cancelAnimationFrame(t);
	}, [e]);
	let f = P({
		mutationFn: ({ row: e, value: t }) => D(e.id, t),
		onSuccess: (e, { row: n }) => {
			t(), E(), r(N("catalog:playlistsPage.renamed"), { undo: W(() => D(n.id, n.name)) });
		},
		onError: (e) => u(v(e))
	});
	return /* @__PURE__ */ (0, L.jsx)(c, {
		isOpen: !!e,
		onOpenChange: (e) => {
			e || t();
		},
		width: "form",
		children: /* @__PURE__ */ (0, L.jsxs)("form", {
			"data-playlist-rename": "",
			onSubmit: (t) => {
				if (t.preventDefault(), !e || f.isPending) return;
				let n = i.trim();
				n ? f.mutate({
					row: e,
					value: n
				}) : u(U);
			},
			className: "flex min-h-0 flex-col",
			children: [
				/* @__PURE__ */ (0, L.jsx)(l, {
					title: N("catalog:playlistsPage.editName"),
					onClose: t
				}),
				/* @__PURE__ */ (0, L.jsx)("div", {
					"data-modal-body": "footer",
					"data-modal-content": "",
					className: "overflow-y-auto",
					children: /* @__PURE__ */ (0, L.jsx)(o, {
						ref: d,
						label: N("catalog:catalogList.sortName"),
						placeholder: N("catalog:playlistsPage.enterName"),
						maxLength: 80,
						value: i,
						onChange: (e) => {
							a(e), u("");
						},
						validationBehavior: "aria",
						isInvalid: !!s,
						hint: s || void 0
					})
				}),
				/* @__PURE__ */ (0, L.jsxs)("footer", {
					"data-modal-footer": "actions",
					children: [/* @__PURE__ */ (0, L.jsx)(n, {
						variant: "secondary",
						onClick: t,
						children: N("catalog:shared.cancel")
					}), /* @__PURE__ */ (0, L.jsx)(n, {
						type: "submit",
						...m(f.isPending),
						children: N("catalog:playlistsPage.saveName")
					})]
				})
			]
		})
	});
}
function q({ name: n, onRename: r, onDelete: i, onSort: a, onFillCovers: o }) {
	let s = "size-(--icon-inline) shrink-0";
	return /* @__PURE__ */ (0, L.jsxs)(e, {
		label: N("catalog:playlistsPage.menuLabel", { name: n }),
		className: "w-37.5 gap-0.5",
		trigger: /* @__PURE__ */ (0, L.jsx)("button", {
			type: "button",
			title: N("catalog:playlistsPage.moreActions"),
			"aria-label": N("catalog:playlistsPage.menuLabel", { name: n }),
			"data-playlist-menu": "",
			className: "flex size-7.5 flex-none cursor-pointer items-center justify-center rounded-2lg text-foreground-icon-secondary outline-none transition-colors hover:bg-background-primary-hover hover:text-foreground-icon-primary aria-expanded:bg-background-primary-hover aria-expanded:text-foreground-icon-primary focus-visible:ring-2 focus-visible:ring-border-focus-ring",
			children: /* @__PURE__ */ (0, L.jsx)(R, {
				"aria-hidden": !0,
				className: "size-4.5"
			})
		}),
		children: [
			/* @__PURE__ */ (0, L.jsx)(t, {
				id: "fill-covers",
				icon: /* @__PURE__ */ (0, L.jsx)(H, {
					"aria-hidden": !0,
					className: s
				}),
				onAction: o,
				children: N("catalog:playlistsPage.fillCovers")
			}),
			/* @__PURE__ */ (0, L.jsx)(t, {
				id: "rename",
				icon: /* @__PURE__ */ (0, L.jsx)(z, {
					"aria-hidden": !0,
					className: s
				}),
				onAction: r,
				children: N("catalog:playlistsPage.editName")
			}),
			/* @__PURE__ */ (0, L.jsx)(t, {
				id: "sort",
				icon: /* @__PURE__ */ (0, L.jsx)(V, {
					"aria-hidden": !0,
					className: s
				}),
				onAction: a,
				children: N("catalog:playlistOrder.reorder")
			}),
			/* @__PURE__ */ (0, L.jsx)(t, {
				id: "delete",
				icon: /* @__PURE__ */ (0, L.jsx)(B, {
					"aria-hidden": !0,
					className: s
				}),
				onAction: i,
				children: N("catalog:playlistsPage.delete")
			})
		]
	});
}
function J({ openPlaylist: e, openEntity: t, canFlip: o, toast: c, revision: l }) {
	let u = F({
		queryKey: d,
		queryFn: ({ signal: e }) => b(e)
	}), [p, m] = (0, I.useState)(null), [g, y] = (0, I.useState)(null), D = (0, I.useRef)(l);
	(0, I.useEffect)(() => {
		D.current !== l && (D.current = l, E());
	}, [l]);
	let O = u.data, k = O?.items ?? [], [A, R] = (0, I.useState)(""), [U, J] = (0, I.useState)(""), X = A ? k.filter((e) => e.name.toLocaleLowerCase().includes(A.toLocaleLowerCase())) : k, Z = k.some((e) => e.item_count > 0 && !e.has_cover), Q = U && k.some((e) => String(e.id) === U) ? Number(U) : k[0]?.id ?? void 0, $ = P({
		mutationFn: (e) => ee(e === void 0 ? {} : { id: e }),
		onSuccess: (e) => {
			E(), w.invalidateQueries({ queryKey: ["catalog-grid"] });
			let t = e.renamed?.length ?? 0;
			e.filled > 0 && t > 0 ? c(N("catalog:playlistsPage.coversFilledAndRenamed", {
				count: e.filled,
				renamed: t
			})) : e.filled > 0 ? c(N("catalog:playlistsPage.coversFilled", { count: e.filled })) : c(t > 0 ? N("catalog:playlistsPage.renamedToChinese", { count: t }) : N("catalog:playlistsPage.coversNoneFound"));
		},
		onError: (e) => c(v(e) || N("catalog:shared.actionFailed"))
	}), te = (e) => {
		h({
			title: N("catalog:playlistsPage.delete"),
			body: N("catalog:playlistsPage.deleteConfirmBody"),
			confirmLabel: N("catalog:playlistsPage.delete"),
			danger: !0,
			holdToConfirm: !0,
			onConfirm: async () => {
				let t = await x(e.id);
				await _(e.id), E(), c(N("catalog:playlistsPage.deleted"), t ? { undo: W(() => T(t)) } : void 0);
			}
		});
	};
	return /* @__PURE__ */ (0, L.jsxs)("div", {
		className: "w-full pt-1 pb-10.5",
		children: [
			/* @__PURE__ */ (0, L.jsxs)("header", {
				className: "mb-4 flex items-start justify-between gap-4.5 max-board-narrow:flex-col max-board-narrow:items-stretch",
				children: [/* @__PURE__ */ (0, L.jsxs)("div", { children: [/* @__PURE__ */ (0, L.jsx)("h2", {
					className: "mb-1 text-display-4-medium! text-text-primary",
					children: N("catalog:shared.playlists")
				}), /* @__PURE__ */ (0, L.jsx)("p", {
					className: "text-body-2-regular text-text-secondary",
					children: N("catalog:playlistsPage.description")
				})] }), /* @__PURE__ */ (0, L.jsx)(G, { toast: c })]
			}),
			/* @__PURE__ */ (0, L.jsx)("div", {
				className: "mx-auto w-full max-w-board",
				children: O ? k.length ? /* @__PURE__ */ (0, L.jsxs)(L.Fragment, { children: [
					/* @__PURE__ */ (0, L.jsxs)("div", {
						className: "mb-4 flex flex-wrap items-center gap-2",
						children: [
							/* @__PURE__ */ (0, L.jsx)(a, {
								label: N("catalog:playlistsPage.search"),
								value: A,
								onQuery: R
							}),
							k.length > 0 ? /* @__PURE__ */ (0, L.jsxs)("div", {
								className: "flex flex-wrap items-center gap-1.5",
								children: [/* @__PURE__ */ (0, L.jsx)("select", {
									"aria-label": N("catalog:playlistsPage.selectTargetPlaylist"),
									value: Q ?? "",
									onChange: (e) => J(e.target.value),
									className: "h-8 max-w-56 rounded-2lg border border-border-button-default bg-background-primary-default px-2 text-caption-1-regular text-text-primary outline-none focus:border-border-focus-ring",
									children: k.map((e) => /* @__PURE__ */ (0, L.jsx)("option", {
										value: e.id,
										children: e.name.trim() || N("catalog:playlistsPage.untitled")
									}, e.id))
								}), /* @__PURE__ */ (0, L.jsx)(n, {
									size: "small",
									variant: "secondary",
									disabled: $.isPending || Q === void 0,
									onClick: () => Q !== void 0 && $.mutate(Q),
									children: $.isPending ? N("catalog:playlistsPage.fillingCovers") : N("catalog:playlistsPage.completeSelectedPlaylist")
								})]
							}) : null,
							Z ? /* @__PURE__ */ (0, L.jsx)(n, {
								size: "small",
								variant: "secondary",
								disabled: $.isPending,
								onClick: () => $.mutate(void 0),
								children: $.isPending ? N("catalog:playlistsPage.fillingCovers") : N("catalog:playlistsPage.fillAllCovers")
							}) : null
						]
					}),
					X.length ? null : /* @__PURE__ */ (0, L.jsx)(i, {
						size: "compact",
						icon: V,
						title: N("catalog:playlistsPage.noMatches"),
						actions: /* @__PURE__ */ (0, L.jsx)(n, {
							size: "small",
							onClick: () => R(""),
							children: N("catalog:shared.clearFilters")
						}),
						children: null
					}),
					/* @__PURE__ */ (0, L.jsx)("div", {
						"data-playlist-grid": "",
						className: "card-grid-cover gap-4.5",
						children: X.map((n) => {
							let r = j(n), i = n.name.trim() || N("catalog:playlistsPage.untitled"), a = () => m(n), c = () => y(n), l = () => te(n), u = () => $.mutate(n.id), d = [
								{
									id: "fill-covers",
									label: N("catalog:playlistsPage.fillCovers"),
									icon: H,
									run: u
								},
								{
									id: "rename",
									label: N("catalog:playlistsPage.editName"),
									icon: z,
									run: a
								},
								{
									id: "sort",
									label: N("catalog:playlistOrder.reorder"),
									icon: V,
									run: c
								},
								{
									id: "delete",
									label: N("catalog:playlistsPage.delete"),
									icon: B,
									danger: !0,
									run: l
								}
							];
							return r && d.unshift({
								id: "open",
								label: N("catalog:playlistsPage.open", { name: i }),
								icon: M("play"),
								run: () => e(n.id, r)
							}), /* @__PURE__ */ (0, L.jsx)(s, {
								"data-playlist-card": String(n.id),
								name: i,
								caption: n.source_kind === "mix" ? N("catalog:playlistsPage.savedFromMix") : N("catalog:playlistsPage.manual"),
								count: n.item_count,
								poster: C(n),
								flipImages: async () => S(n),
								canFlip: o,
								faces: n.faces || [],
								onOpenEntity: t,
								...r ? { onOpen: () => e(n.id, r) } : {},
								openLabel: N("catalog:playlistsPage.open", { name: i }),
								contextOperations: d,
								menu: /* @__PURE__ */ (0, L.jsx)(q, {
									name: i,
									onRename: a,
									onDelete: l,
									onSort: c,
									onFillCovers: u
								})
							}, n.id);
						})
					})
				] }) : /* @__PURE__ */ (0, L.jsx)(i, {
					icon: V,
					title: N("catalog:playlistsPage.emptyTitle"),
					actions: /* @__PURE__ */ (0, L.jsx)(r, {
						target: "[data-playlist-create] input",
						children: N("catalog:playlistsPage.create")
					}),
					children: N("catalog:playlistsPage.emptyHint")
				}) : u.isError ? /* @__PURE__ */ (0, L.jsx)(f, {
					message: v(u.error) || N("catalog:playlistsPage.loadFailed"),
					onRetry: () => void u.refetch()
				}) : null
			}),
			/* @__PURE__ */ (0, L.jsx)(K, {
				target: p,
				close: () => m(null),
				toast: c
			}),
			g ? /* @__PURE__ */ (0, L.jsx)(Y, {
				row: g,
				close: () => y(null),
				toast: c
			}, g.id) : null
		]
	});
}
function Y({ row: e, close: t, toast: n }) {
	let r = F({
		queryKey: ["playlist-order", e.id],
		queryFn: ({ signal: t }) => y(e.id, t),
		staleTime: 0,
		refetchOnWindowFocus: !1,
		refetchOnReconnect: !1
	}), i = r.data;
	return /* @__PURE__ */ (0, L.jsx)(u, {
		dropOnRow: !0,
		title: N("catalog:playlistOrder.dialogTitle", { name: e.name }),
		close: t,
		sortByNameLabel: N("catalog:playlistOrder.sortByName"),
		pending: r.isFetching || r.isPending,
		loadFailure: r.isError ? /* @__PURE__ */ (0, L.jsx)(f, {
			message: v(r.error),
			onRetry: () => void r.refetch()
		}) : null,
		items: (i?.items || []).map((e) => ({
			id: String(e.id),
			name: e.title || e.name || N("catalog:playlistOrder.fallbackName", { id: e.id })
		})),
		save: async (t, r) => {
			i && (await O(e.id, t.map(Number), !!r), E(), n(N("catalog:playlistOrder.saved"), { undo: W(() => O(e.id, i.items.map((e) => e.id))) }));
		}
	});
}
export { J as PlaylistsPage };

//# debugId=a02810aa-6516-40ea-918d-e0d1c591eb53