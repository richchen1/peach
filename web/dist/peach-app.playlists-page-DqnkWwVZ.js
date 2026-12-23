(function() {
	try {
		var e = typeof globalThis < "u" ? globalThis : typeof window < "u" ? window : typeof global < "u" ? global : typeof self < "u" ? self : {}, t = new e.Error().stack;
		t && (e._sentryDebugIds = e._sentryDebugIds || {}, e._sentryDebugIds[t] = "49988b4e-81c0-470a-970a-7399eca53dc0", e._sentryDebugIdIdentifier = "sentry-dbid-49988b4e-81c0-470a-970a-7399eca53dc0");
	} catch {}
})();
import { ActionMenu as e, ActionMenuItem as t, Button as n, EmptyFocusButton as r, EmptyState as i, IndexSearch as a, Input as o, MixCard as s, ModalFrame as c, ModalHeader as l, ObjectOrderDialog as u, PLAYLISTS_KEY as d, RetryNote as f, __toESM as p, busyProps as m, confirmModal as h, createPlaylist as g, deletePlaylist as _, errorMessage as v, fetchPlaylist as y, fetchPlaylists as b, fillPlaylistCovers as x, keepPlaylist as S, playlistFlipImages as C, playlistPoster as w, queryClient as T, recreatePlaylist as E, refreshPlaylists as D, renamePlaylist as O, reorderPlaylist as k, require_jsx_runtime as A, require_react as j, resumeAssetId as M, spriteGlyph as N, t as P, useMutation as F, useQuery as I } from "./peach-app.js";
// src/react/playlists/playlists-page.tsx
var L = /* @__PURE__ */ p(j(), 1), R = A(), z = N("ellipsis"), B = N("pencil"), V = N("trash"), H = N("playlist"), U = N("image"), W = P("catalog:playlistsPage.nameRequired"), G = (e) => async () => {
	try {
		await e();
	} finally {
		D();
	}
};
function K({ toast: e }) {
	let [t, r] = (0, L.useState)(""), [i, a] = (0, L.useState)(""), s = F({
		mutationFn: (e) => g(e),
		onSuccess: (t) => {
			r(""), a(""), D(), e(P("catalog:playlistsPage.created"), { undo: G(() => _(t.playlist.id)) });
		},
		onError: (e) => a(v(e) || P("catalog:playlistsPage.createFailed"))
	});
	return /* @__PURE__ */ (0, R.jsxs)("form", {
		"data-playlist-create": "",
		"aria-label": P("catalog:playlistsPage.create"),
		onSubmit: (e) => {
			e.preventDefault(), s.isPending || (t.trim() ? s.mutate(t) : a(W));
		},
		className: "flex flex-wrap items-end gap-2",
		children: [/* @__PURE__ */ (0, R.jsx)("div", {
			className: "min-w-50 max-w-80 flex-1 basis-50 max-board-narrow:min-w-0 max-board-narrow:max-w-none",
			children: /* @__PURE__ */ (0, R.jsx)(o, {
				label: P("catalog:playlistsPage.newPlaylistLabel"),
				placeholder: P("catalog:playlistsPage.enterName"),
				maxLength: 80,
				value: t,
				onChange: (e) => {
					r(e), a("");
				},
				validationBehavior: "aria",
				isInvalid: !!i,
				hint: i || void 0
			})
		}), /* @__PURE__ */ (0, R.jsx)(n, {
			type: "submit",
			...m(s.isPending),
			children: P("catalog:playlistsPage.createButton")
		})]
	});
}
function q({ target: e, close: t, toast: r }) {
	let [i, a] = (0, L.useState)(""), [s, u] = (0, L.useState)(""), d = (0, L.useRef)(null);
	(0, L.useEffect)(() => {
		if (!e) return;
		a(e.name), u("");
		let t = requestAnimationFrame(() => {
			d.current?.focus(), d.current?.select();
		});
		return () => cancelAnimationFrame(t);
	}, [e]);
	let f = F({
		mutationFn: ({ row: e, value: t }) => O(e.id, t),
		onSuccess: (e, { row: n }) => {
			t(), D(), r(P("catalog:playlistsPage.renamed"), { undo: G(() => O(n.id, n.name)) });
		},
		onError: (e) => u(v(e))
	});
	return /* @__PURE__ */ (0, R.jsx)(c, {
		isOpen: !!e,
		onOpenChange: (e) => {
			e || t();
		},
		width: "form",
		children: /* @__PURE__ */ (0, R.jsxs)("form", {
			"data-playlist-rename": "",
			onSubmit: (t) => {
				if (t.preventDefault(), !e || f.isPending) return;
				let n = i.trim();
				n ? f.mutate({
					row: e,
					value: n
				}) : u(W);
			},
			className: "flex min-h-0 flex-col",
			children: [
				/* @__PURE__ */ (0, R.jsx)(l, {
					title: P("catalog:playlistsPage.editName"),
					onClose: t
				}),
				/* @__PURE__ */ (0, R.jsx)("div", {
					"data-modal-body": "footer",
					"data-modal-content": "",
					className: "overflow-y-auto",
					children: /* @__PURE__ */ (0, R.jsx)(o, {
						ref: d,
						label: P("catalog:catalogList.sortName"),
						placeholder: P("catalog:playlistsPage.enterName"),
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
				/* @__PURE__ */ (0, R.jsxs)("footer", {
					"data-modal-footer": "actions",
					children: [/* @__PURE__ */ (0, R.jsx)(n, {
						variant: "secondary",
						onClick: t,
						children: P("catalog:shared.cancel")
					}), /* @__PURE__ */ (0, R.jsx)(n, {
						type: "submit",
						...m(f.isPending),
						children: P("catalog:playlistsPage.saveName")
					})]
				})
			]
		})
	});
}
function J({ name: n, onRename: r, onDelete: i, onSort: a, onFillCovers: o }) {
	let s = "size-(--icon-inline) shrink-0";
	return /* @__PURE__ */ (0, R.jsxs)(e, {
		label: P("catalog:playlistsPage.menuLabel", { name: n }),
		className: "w-37.5 gap-0.5",
		trigger: /* @__PURE__ */ (0, R.jsx)("button", {
			type: "button",
			title: P("catalog:playlistsPage.moreActions"),
			"aria-label": P("catalog:playlistsPage.menuLabel", { name: n }),
			"data-playlist-menu": "",
			className: "flex size-7.5 flex-none cursor-pointer items-center justify-center rounded-2lg text-foreground-icon-secondary outline-none transition-colors hover:bg-background-primary-hover hover:text-foreground-icon-primary aria-expanded:bg-background-primary-hover aria-expanded:text-foreground-icon-primary focus-visible:ring-2 focus-visible:ring-border-focus-ring",
			children: /* @__PURE__ */ (0, R.jsx)(z, {
				"aria-hidden": !0,
				className: "size-4.5"
			})
		}),
		children: [
			/* @__PURE__ */ (0, R.jsx)(t, {
				id: "fill-covers",
				icon: /* @__PURE__ */ (0, R.jsx)(U, {
					"aria-hidden": !0,
					className: s
				}),
				onAction: o,
				children: P("catalog:playlistsPage.fillCovers")
			}),
			/* @__PURE__ */ (0, R.jsx)(t, {
				id: "rename",
				icon: /* @__PURE__ */ (0, R.jsx)(B, {
					"aria-hidden": !0,
					className: s
				}),
				onAction: r,
				children: P("catalog:playlistsPage.editName")
			}),
			/* @__PURE__ */ (0, R.jsx)(t, {
				id: "sort",
				icon: /* @__PURE__ */ (0, R.jsx)(H, {
					"aria-hidden": !0,
					className: s
				}),
				onAction: a,
				children: P("catalog:playlistOrder.reorder")
			}),
			/* @__PURE__ */ (0, R.jsx)(t, {
				id: "delete",
				icon: /* @__PURE__ */ (0, R.jsx)(V, {
					"aria-hidden": !0,
					className: s
				}),
				onAction: i,
				children: P("catalog:playlistsPage.delete")
			})
		]
	});
}
function Y({ openPlaylist: e, openEntity: t, canFlip: o, toast: c, revision: l }) {
	let u = I({
		queryKey: d,
		queryFn: ({ signal: e }) => b(e)
	}), [p, m] = (0, L.useState)(null), [g, y] = (0, L.useState)(null), O = (0, L.useRef)(l);
	(0, L.useEffect)(() => {
		O.current !== l && (O.current = l, D());
	}, [l]);
	let k = u.data, A = k?.items ?? [], [j, z] = (0, L.useState)(""), W = j ? A.filter((e) => e.name.toLocaleLowerCase().includes(j.toLocaleLowerCase())) : A, Y = A.some((e) => e.item_count > 0 && !e.has_cover), Z = F({
		mutationFn: (e) => x(e === void 0 ? {} : { id: e }),
		onSuccess: (e) => {
			D(), T.invalidateQueries({ queryKey: ["catalog-grid"] }), c(e.filled > 0 ? P("catalog:playlistsPage.coversFilled", { count: e.filled }) : P("catalog:playlistsPage.coversNoneFound"));
		},
		onError: (e) => c(v(e) || P("catalog:shared.actionFailed"))
	}), Q = (e) => {
		h({
			title: P("catalog:playlistsPage.delete"),
			body: P("catalog:playlistsPage.deleteConfirmBody"),
			confirmLabel: P("catalog:playlistsPage.delete"),
			danger: !0,
			holdToConfirm: !0,
			onConfirm: async () => {
				let t = await S(e.id);
				await _(e.id), D(), c(P("catalog:playlistsPage.deleted"), t ? { undo: G(() => E(t)) } : void 0);
			}
		});
	};
	return /* @__PURE__ */ (0, R.jsxs)("div", {
		className: "w-full pt-1 pb-10.5",
		children: [
			/* @__PURE__ */ (0, R.jsxs)("header", {
				className: "mb-4 flex items-start justify-between gap-4.5 max-board-narrow:flex-col max-board-narrow:items-stretch",
				children: [/* @__PURE__ */ (0, R.jsxs)("div", { children: [/* @__PURE__ */ (0, R.jsx)("h2", {
					className: "mb-1 text-display-4-medium! text-text-primary",
					children: P("catalog:shared.playlists")
				}), /* @__PURE__ */ (0, R.jsx)("p", {
					className: "text-body-2-regular text-text-secondary",
					children: P("catalog:playlistsPage.description")
				})] }), /* @__PURE__ */ (0, R.jsx)(K, { toast: c })]
			}),
			/* @__PURE__ */ (0, R.jsx)("div", {
				className: "mx-auto w-full max-w-board",
				children: k ? A.length ? /* @__PURE__ */ (0, R.jsxs)(R.Fragment, { children: [
					/* @__PURE__ */ (0, R.jsxs)("div", {
						className: "mb-4 flex flex-wrap items-center gap-2",
						children: [/* @__PURE__ */ (0, R.jsx)(a, {
							label: P("catalog:playlistsPage.search"),
							value: j,
							onQuery: z
						}), Y ? /* @__PURE__ */ (0, R.jsx)(n, {
							size: "small",
							variant: "secondary",
							disabled: Z.isPending,
							onClick: () => Z.mutate(void 0),
							children: Z.isPending ? P("catalog:playlistsPage.fillingCovers") : P("catalog:playlistsPage.fillAllCovers")
						}) : null]
					}),
					W.length ? null : /* @__PURE__ */ (0, R.jsx)(i, {
						size: "compact",
						icon: H,
						title: P("catalog:playlistsPage.noMatches"),
						actions: /* @__PURE__ */ (0, R.jsx)(n, {
							size: "small",
							onClick: () => z(""),
							children: P("catalog:shared.clearFilters")
						}),
						children: null
					}),
					/* @__PURE__ */ (0, R.jsx)("div", {
						"data-playlist-grid": "",
						className: "card-grid-cover gap-4.5",
						children: W.map((n) => {
							let r = M(n), i = n.name.trim() || P("catalog:playlistsPage.untitled"), a = () => m(n), c = () => y(n), l = () => Q(n), u = () => Z.mutate(n.id), d = [
								{
									id: "fill-covers",
									label: P("catalog:playlistsPage.fillCovers"),
									icon: U,
									run: u
								},
								{
									id: "rename",
									label: P("catalog:playlistsPage.editName"),
									icon: B,
									run: a
								},
								{
									id: "sort",
									label: P("catalog:playlistOrder.reorder"),
									icon: H,
									run: c
								},
								{
									id: "delete",
									label: P("catalog:playlistsPage.delete"),
									icon: V,
									danger: !0,
									run: l
								}
							];
							return r && d.unshift({
								id: "open",
								label: P("catalog:playlistsPage.open", { name: i }),
								icon: N("play"),
								run: () => e(n.id, r)
							}), /* @__PURE__ */ (0, R.jsx)(s, {
								"data-playlist-card": String(n.id),
								name: i,
								caption: n.source_kind === "mix" ? P("catalog:playlistsPage.savedFromMix") : P("catalog:playlistsPage.manual"),
								count: n.item_count,
								poster: w(n),
								flipImages: async () => C(n),
								canFlip: o,
								faces: n.faces || [],
								onOpenEntity: t,
								...r ? { onOpen: () => e(n.id, r) } : {},
								openLabel: P("catalog:playlistsPage.open", { name: i }),
								contextOperations: d,
								menu: /* @__PURE__ */ (0, R.jsx)(J, {
									name: i,
									onRename: a,
									onDelete: l,
									onSort: c,
									onFillCovers: u
								})
							}, n.id);
						})
					})
				] }) : /* @__PURE__ */ (0, R.jsx)(i, {
					icon: H,
					title: P("catalog:playlistsPage.emptyTitle"),
					actions: /* @__PURE__ */ (0, R.jsx)(r, {
						target: "[data-playlist-create] input",
						children: P("catalog:playlistsPage.create")
					}),
					children: P("catalog:playlistsPage.emptyHint")
				}) : u.isError ? /* @__PURE__ */ (0, R.jsx)(f, {
					message: v(u.error) || P("catalog:playlistsPage.loadFailed"),
					onRetry: () => void u.refetch()
				}) : null
			}),
			/* @__PURE__ */ (0, R.jsx)(q, {
				target: p,
				close: () => m(null),
				toast: c
			}),
			g ? /* @__PURE__ */ (0, R.jsx)(X, {
				row: g,
				close: () => y(null),
				toast: c
			}, g.id) : null
		]
	});
}
function X({ row: e, close: t, toast: n }) {
	let r = I({
		queryKey: ["playlist-order", e.id],
		queryFn: ({ signal: t }) => y(e.id, t),
		staleTime: 0,
		refetchOnWindowFocus: !1,
		refetchOnReconnect: !1
	}), i = r.data;
	return /* @__PURE__ */ (0, R.jsx)(u, {
		dropOnRow: !0,
		title: P("catalog:playlistOrder.dialogTitle", { name: e.name }),
		close: t,
		sortByNameLabel: P("catalog:playlistOrder.sortByName"),
		pending: r.isFetching || r.isPending,
		loadFailure: r.isError ? /* @__PURE__ */ (0, R.jsx)(f, {
			message: v(r.error),
			onRetry: () => void r.refetch()
		}) : null,
		items: (i?.items || []).map((e) => ({
			id: String(e.id),
			name: e.title || e.name || P("catalog:playlistOrder.fallbackName", { id: e.id })
		})),
		save: async (t, r) => {
			i && (await k(e.id, t.map(Number), !!r), D(), n(P("catalog:playlistOrder.saved"), { undo: G(() => k(e.id, i.items.map((e) => e.id))) }));
		}
	});
}
export { Y as PlaylistsPage };

//# debugId=49988b4e-81c0-470a-970a-7399eca53dc0