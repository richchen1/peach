(function() {
	try {
		var e = typeof globalThis < "u" ? globalThis : typeof window < "u" ? window : typeof global < "u" ? global : typeof self < "u" ? self : {}, t = new e.Error().stack;
		t && (e._sentryDebugIds = e._sentryDebugIds || {}, e._sentryDebugIds[t] = "546dbfa5-adcc-494b-ac93-4bd82e6ee744", e._sentryDebugIdIdentifier = "sentry-dbid-546dbfa5-adcc-494b-ac93-4bd82e6ee744");
	} catch {}
})();
import { ActionSpinner as e, AnimatedNumber as t, BackgroundIssues as n, Button as r, Chip as i, CodeBlock as a, DEMOSAIC_JOBS_KEY as o, DEMOSAIC_QUEUE_URL as s, DataTableFooter as c, Disclosure as l, DownloadsPanel as u, EmptyState as d, ErrorText as f, Gg as p, HN as m, IndexSearch as h, IssueRow as g, LinkButton as _, NameLink as v, Note as y, OV as b, ProcessingMode as x, QueryErrorNote as S, RUNNING_POLL_MS as C, SETTLED_POLL_MS as w, TASKS_KEY as T, TRIGGER_LABELS as E, TaskIcon as D, TaskProgress as O, TaskStage as k, __toESM as A, activityKind as j, apiGet as M, apiSend as N, busyProps as P, cardClass as F, codedText as ee, confirmModal as te, controlTask as ne, cx as re, elapsedText as ie, errorMessage as ae, fetchDemosaicJobs as oe, fetchTasks as se, fmtSize as I, foldByKind as ce, foldRoutine as le, followupDetail as ue, followupTally as L, groupFollowups as de, hasResultProblems as R, i2 as fe, interfaceLanguage as z, isActive as B, isRoutine as pe, latestOfKind as me, momentText as V, pollInterval as he, problemDestination as ge, progressLabel as _e, progressText as ve, readableErrorHeadline as ye, require_jsx_runtime as be, require_react as xe, runError as H, setTaskSpeed as Se, stageText as Ce, statusLabel as we, summaryItems as Te, t as U, taskIssues as Ee, taskName as W, taskRunSectionsSkeleton as De, taskSubject as Oe, uo as ke, useAction as Ae, useMutation as G, useMutationState as je, useQuery as K, useQueryClient as Me, withBackoff as q } from "./peach-app.js";
import { Page as Ne } from "./peach-app.page-QAncjzM1.js";
import { StatusCount as Pe } from "./peach-app.status-count-yvlPnLnE.js";
import { ErrorDetails as Fe, ErrorExcerpt as Ie } from "./peach-app.error-excerpt-B9W5QtRH.js";
// src/react/activity/resource-chip.tsx
var J = /* @__PURE__ */ A(xe(), 1), Y = be(), Le = {
	blue: "bg-status-blue-text text-background-primary-default",
	purple: "bg-status-purple-text text-background-primary-default",
	cyan: "bg-status-cyan-text text-background-primary-default",
	yellow: "bg-status-yellow-text text-background-primary-default",
	lime: "bg-status-lime-text text-background-primary-default",
	rose: "bg-status-rose-text text-background-primary-default"
};
function Re({ color: e, high: t, ...n }) {
	return t ? /* @__PURE__ */ (0, Y.jsx)("span", {
		...n,
		className: re("inline-flex items-center justify-center rounded-md px-1.5 py-1 whitespace-nowrap text-caption-1-medium", Le[e])
	}) : /* @__PURE__ */ (0, Y.jsx)(i, {
		variant: "caption",
		color: e,
		...n
	});
}
// src/react/activity/demosaic-panel.tsx
var ze = 0x280000000, Be = q((e) => e?.status === "running" ? C : w), Ve = (e) => U(e === "fast" ? "manage:demosaicPanel.presetFast" : "manage:demosaicPanel.presetStandard");
function He(e, t, n) {
	return t.state === "sampling" ? U("manage:taskResources.sampling") : t.state !== "ready" || n === null ? U("manage:taskResources.unavailable") : n === 0 ? U("manage:taskResources.idle") : e === "bytes" ? I(n) : `${n.toLocaleString(z, { maximumFractionDigits: 1 })}%`;
}
function X({ dataKey: e, name: n, color: r, kind: i, metric: a, value: o }) {
	let s = a.state === "ready" && o !== null, c = s && a.high, l = He(i, a, o), u = [a.reason ? ee(a, "reason") : "", c ? U("manage:taskResources.highUsage") : ""].filter(Boolean).join("\n");
	return /* @__PURE__ */ (0, Y.jsx)(Re, {
		color: r,
		high: c,
		tabIndex: u ? 0 : void 0,
		title: u || void 0,
		"data-demosaic-resource": e,
		"data-resource-state": a.state,
		"data-resource-high": c || void 0,
		"data-resource-idle": s && o === 0 || void 0,
		children: /* @__PURE__ */ (0, Y.jsxs)("span", {
			className: "inline-flex items-baseline gap-1",
			children: [
				/* @__PURE__ */ (0, Y.jsx)("span", { children: n }),
				" ",
				s && o !== 0 ? /* @__PURE__ */ (0, Y.jsx)(t, { value: l }) : /* @__PURE__ */ (0, Y.jsx)("span", { children: l })
			]
		})
	});
}
function Ue({ disk: e }) {
	let t = e.total_bytes > 0 && e.free_bytes < ze, n = U("manage:demosaicPanel.tempDisk", {
		used: I(e.used_bytes),
		free: I(e.free_bytes)
	});
	return /* @__PURE__ */ (0, Y.jsx)("span", {
		"data-demosaic-temp-disk": "",
		"data-low-space": t || void 0,
		title: e.path || void 0,
		className: "inline-flex items-center",
		children: /* @__PURE__ */ (0, Y.jsx)(i, {
			variant: "caption",
			color: t ? "yellow" : "neutral",
			children: n
		})
	});
}
function We({ resources: e }) {
	return e.cpu || e.gpu || e.vram || e.memory || e.temp_disk ? /* @__PURE__ */ (0, Y.jsxs)("div", {
		"data-demosaic-telemetry": "",
		className: "flex min-w-0 flex-wrap items-center gap-2",
		children: [
			e.cpu ? /* @__PURE__ */ (0, Y.jsx)(X, {
				dataKey: "cpu",
				name: "CPU",
				color: "blue",
				kind: "percent",
				metric: e.cpu,
				value: e.cpu.percent
			}) : null,
			e.gpu ? /* @__PURE__ */ (0, Y.jsx)(X, {
				dataKey: "gpu",
				name: "GPU",
				color: "purple",
				kind: "percent",
				metric: e.gpu,
				value: e.gpu.percent
			}) : null,
			e.vram ? /* @__PURE__ */ (0, Y.jsx)(X, {
				dataKey: "vram",
				name: "VRAM",
				color: "yellow",
				kind: "bytes",
				metric: e.vram,
				value: e.vram.bytes
			}) : null,
			e.memory ? /* @__PURE__ */ (0, Y.jsx)(X, {
				dataKey: "memory",
				name: "RAM",
				color: "lime",
				kind: "bytes",
				metric: e.memory,
				value: e.memory.bytes
			}) : null,
			e.temp_disk ? /* @__PURE__ */ (0, Y.jsx)(Ue, { disk: e.temp_disk }) : null
		]
	}) : null;
}
function Ge() {
	let e = (0, J.useId)(), t = Me(), n = Ae(), a = K({
		queryKey: o,
		queryFn: ({ signal: e }) => oe(e),
		refetchInterval: Be
	}).data;
	if (!a) return null;
	let c = a.status === "running" && !!a.current, l = a.queue || [], u = a.recent || [];
	if (!c && l.length === 0 && u.length === 0) return null;
	let d = (e) => {
		t.setQueryData(o, e);
	}, p = () => {
		n.run("clear", (e) => N(s, { action: "clear" }, "POST", e), d);
	}, m = (e) => {
		n.run(`remove:${e}`, (t) => N(s, {
			action: "remove",
			asset_id: e
		}, "POST", t), d);
	}, h = a.current, g = [
		a.stage || a.stage_code ? Ce(a) : "",
		h?.speed_fps != null && Number.isFinite(h.speed_fps) ? U("manage:demosaicPanel.speedFps", { fps: h.speed_fps.toLocaleString(z, { maximumFractionDigits: 1 }) }) : "",
		h?.remaining ? U("manage:demosaicPanel.eta", { remaining: h.remaining }) : ""
	].filter(Boolean).join(" · "), _ = !!(a.resources?.temp_disk && a.resources.temp_disk.total_bytes > 0 && a.resources.temp_disk.free_bytes < ze);
	return /* @__PURE__ */ (0, Y.jsxs)("section", {
		id: "demosaicJobs",
		"data-demosaic-panel": "",
		"aria-labelledby": e,
		className: "flex min-w-0 flex-col gap-3",
		children: [
			/* @__PURE__ */ (0, Y.jsxs)("div", {
				className: "flex min-w-0 flex-wrap items-center gap-3",
				children: [/* @__PURE__ */ (0, Y.jsx)("h3", {
					id: e,
					className: "text-title-2-medium text-text-primary",
					children: U("manage:demosaicPanel.title")
				}), l.length > 0 ? /* @__PURE__ */ (0, Y.jsx)(r, {
					variant: "secondary",
					size: "small",
					disabled: !!n.busy,
					...P(n.busy === "clear"),
					onClick: p,
					children: U("manage:demosaicPanel.clearQueue")
				}) : null]
			}),
			n.error ? /* @__PURE__ */ (0, Y.jsx)(f, { children: n.error }) : null,
			_ && a.resources?.temp_disk ? /* @__PURE__ */ (0, Y.jsx)(y, {
				tone: "warning",
				children: U("manage:demosaicPanel.lowTempDisk", { free: I(a.resources.temp_disk.free_bytes) })
			}) : null,
			c && h ? /* @__PURE__ */ (0, Y.jsxs)("div", {
				"data-demosaic-current": h.asset_id,
				className: F({
					padding: "none",
					className: "flex flex-col gap-2 px-5 py-4"
				}),
				children: [
					/* @__PURE__ */ (0, Y.jsxs)("div", {
						className: "flex min-w-0 flex-wrap items-center gap-2",
						children: [
							/* @__PURE__ */ (0, Y.jsx)(v, {
								href: `/assets/${h.asset_id}`,
								className: "min-w-0 truncate text-title-3-medium text-text-primary",
								title: h.name,
								children: h.code ? `${h.code} · ${h.name}` : h.name
							}),
							/* @__PURE__ */ (0, Y.jsx)(i, {
								variant: "caption",
								color: "neutral",
								children: Ve(h.preset)
							}),
							/* @__PURE__ */ (0, Y.jsx)(i, {
								color: "blue",
								children: U("manage:taskStatus.running")
							})
						]
					}),
					/* @__PURE__ */ (0, Y.jsx)(O, {
						embedded: !0,
						kind: j("video-demosaic", a.stage_code),
						value: Math.min(100, Math.max(0, h.percent)),
						total: 100,
						label: g ? `${g} · ${h.percent}%` : `${h.percent}%`
					}),
					a.resources ? /* @__PURE__ */ (0, Y.jsx)(We, { resources: a.resources }) : null
				]
			}) : null,
			l.length > 0 ? /* @__PURE__ */ (0, Y.jsxs)("div", {
				className: "flex min-w-0 flex-col gap-2",
				children: [/* @__PURE__ */ (0, Y.jsx)("h4", {
					className: "text-body-medium text-text-secondary",
					children: U("manage:demosaicPanel.queueTitle", { count: l.length })
				}), /* @__PURE__ */ (0, Y.jsx)("ul", {
					"data-demosaic-queue": "",
					className: "flex min-w-0 flex-col gap-2",
					children: l.map((e) => /* @__PURE__ */ (0, Y.jsxs)("li", {
						"data-demosaic-queue-item": e.asset_id,
						className: F({
							padding: "none",
							className: "flex min-w-0 flex-wrap items-center justify-between gap-3 px-4 py-3"
						}),
						children: [/* @__PURE__ */ (0, Y.jsxs)("div", {
							className: "flex min-w-0 flex-1 flex-wrap items-center gap-2",
							children: [/* @__PURE__ */ (0, Y.jsx)(v, {
								href: `/assets/${e.asset_id}`,
								className: "min-w-0 truncate text-body-regular text-text-primary",
								title: e.name,
								children: e.code ? `${e.code} · ${e.name}` : e.name
							}), /* @__PURE__ */ (0, Y.jsx)(i, {
								variant: "caption",
								color: "neutral",
								children: Ve(e.preset)
							})]
						}), /* @__PURE__ */ (0, Y.jsx)(r, {
							variant: "secondary",
							size: "small",
							disabled: !!n.busy,
							...P(n.busy === `remove:${e.asset_id}`),
							onClick: () => m(e.asset_id),
							children: U("manage:demosaicPanel.remove")
						})]
					}, e.asset_id))
				})]
			}) : null,
			u.length > 0 ? /* @__PURE__ */ (0, Y.jsxs)("div", {
				className: "flex min-w-0 flex-col gap-2",
				children: [/* @__PURE__ */ (0, Y.jsx)("h4", {
					className: "text-body-medium text-text-secondary",
					children: U("manage:demosaicPanel.recentTitle")
				}), /* @__PURE__ */ (0, Y.jsx)("ul", {
					"data-demosaic-recent": "",
					className: "flex min-w-0 flex-col gap-2",
					children: u.map((e, t) => /* @__PURE__ */ (0, Y.jsxs)("li", {
						"data-demosaic-recent-item": e.asset_id,
						className: F({
							padding: "none",
							bordered: e.status === "failed" ? "error" : void 0,
							className: "flex min-w-0 flex-col gap-1 px-4 py-3"
						}),
						children: [/* @__PURE__ */ (0, Y.jsxs)("div", {
							className: "flex min-w-0 flex-wrap items-center justify-between gap-2",
							children: [/* @__PURE__ */ (0, Y.jsx)("span", {
								className: "min-w-0 flex-1 truncate text-body-regular text-text-primary",
								title: e.output_name || e.name,
								children: e.output_asset_id ? /* @__PURE__ */ (0, Y.jsx)(v, {
									href: `/assets/${e.output_asset_id}`,
									className: "truncate",
									children: e.output_name || e.name
								}) : e.output_name || e.name
							}), /* @__PURE__ */ (0, Y.jsx)(i, {
								variant: "caption",
								color: e.status === "succeeded" ? "lime" : "rose",
								children: e.status === "succeeded" ? U("manage:taskStatus.completed") : U("manage:shared.failed")
							})]
						}), e.error ? /* @__PURE__ */ (0, Y.jsx)("p", {
							className: "text-caption-1-regular text-text-secondary wrap-anywhere",
							children: e.error
						}) : null]
					}, `${e.asset_id}-${t}`))
				})]
			}) : null
		]
	});
}
// src/react/activity/task-controls.tsx
var Z = ["task-control"], Ke = {
	pause: b,
	resume: p,
	cancel: m
}, qe = {
	pause: U("manage:shared.pause"),
	resume: U("manage:shared.resume"),
	cancel: U("manage:taskControls.cancelTask")
}, Je = {
	pause: U("manage:taskControls.pauseFollowups"),
	resume: U("manage:taskControls.resumeFollowups"),
	cancel: U("manage:taskControls.cancelFollowups")
}, Ye = (0, J.createContext)(null);
function Xe({ command: e, error: t, className: n }) {
	let r = (e.followups ? Je : qe)[e.action];
	return /* @__PURE__ */ (0, Y.jsx)(y, {
		tone: "error",
		className: n,
		title: U("manage:taskControls.actionFailed", {
			task: e.label,
			action: r
		}),
		children: ae(t)
	});
}
function Ze({ children: e }) {
	let [t, n] = (0, J.useState)(() => /* @__PURE__ */ new Set()), r = (0, J.useCallback)((e) => (n((t) => new Set(t).add(e)), () => n((t) => {
		let n = new Set(t);
		return n.delete(e), n;
	})), []), i = je({
		filters: { mutationKey: Z },
		select: (e) => ({
			id: e.mutationId,
			command: e.state.variables,
			status: e.state.status,
			error: e.state.error
		})
	}), a = /* @__PURE__ */ new Map();
	for (let e of i) {
		let t = e.command;
		if (!t) continue;
		let n = a.get(t.id);
		(!n || n.id < e.id) && a.set(t.id, {
			...e,
			command: t
		});
	}
	let o = new Map([...a].filter(([, e]) => e.status === "error")), s = [...o.values()].filter(({ command: e }) => e.action === "cancel" || !t.has(e.id));
	return /* @__PURE__ */ (0, Y.jsxs)(Ye.Provider, {
		value: {
			failed: o,
			registerInline: r
		},
		children: [s.length ? /* @__PURE__ */ (0, Y.jsx)("div", {
			"data-task-control-feedback": "",
			className: "flex min-w-0 flex-col gap-2",
			children: s.map((e) => /* @__PURE__ */ (0, Y.jsx)(Xe, { ...e }, e.command.id))
		}) : null, e]
	});
}
function Qe({ run: t, runs: n = [t], visible: i = !0 }) {
	let a = (0, J.useContext)(Ye), o = Me(), s = (0, J.useRef)({
		change: !1,
		cancel: !1,
		confirmation: !1
	}), c = () => {
		o.invalidateQueries({ queryKey: T });
	}, l = async (e) => {
		let t = null;
		for (let r of n) try {
			await ne(r.id, e.action);
		} catch (e) {
			t ??= e;
		}
		if (t !== null) throw t;
	}, u = G({
		mutationKey: [
			...Z,
			t.id,
			"change"
		],
		mutationFn: l,
		onSettled: () => {
			s.current.change = !1, c();
		}
	}), d = G({
		mutationKey: [
			...Z,
			t.id,
			"cancel"
		],
		mutationFn: l,
		onSettled: () => {
			s.current.cancel = !1, c();
		}
	}), f = G({
		mutationFn: async (e) => {
			let t = (await Promise.allSettled(n.map((t) => Se(t.id, e)))).find((e) => e.status === "rejected");
			if (t?.status === "rejected") throw t.reason;
		},
		onSettled: c
	}), p = (t.control?.actions || []).filter((e) => e !== "set_speed"), m = !!(t.control?.actions.includes("set_speed") && t.control.speed_mode), h = !B(t), g = d.isPending || d.isSuccess, _ = !!p.length || m, v = a?.failed.get(t.id), b = i && _, S = a?.registerInline;
	if ((0, J.useLayoutEffect)(() => {
		if (b) return S?.(t.id);
	}, [
		b,
		S,
		t.id
	]), !_) return null;
	let C = (e) => {
		let r = {
			id: t.id,
			label: W(t),
			action: e,
			followups: h
		};
		if (e === "cancel") {
			if (s.current.cancel || s.current.confirmation || d.isSuccess) return;
			s.current.confirmation = !0, te({
				title: U(h ? "manage:taskControls.cancelFollowupsTitle" : "manage:taskControls.cancelTaskTitle", { task: W(t) }),
				body: h ? n.length > 1 ? U("manage:taskControls.cancelBatchFollowupsBody", { count: n.length }) : U("manage:taskControls.cancelFollowupsBody") : U("manage:taskControls.cancelTaskBody"),
				confirmLabel: U(h ? "manage:taskControls.cancelFollowups" : "manage:shared.cancelTask"),
				danger: !0,
				onConfirm: async () => (s.current.cancel = !0, await d.mutateAsync(r))
			}).finally(() => {
				s.current.confirmation = !1;
			});
		} else {
			if (s.current.change || s.current.cancel || g) return;
			s.current.change = !0, u.mutate(r);
		}
	};
	return /* @__PURE__ */ (0, Y.jsxs)("div", {
		className: "ml-auto min-w-0",
		"data-task-controls": t.id,
		children: [
			/* @__PURE__ */ (0, Y.jsxs)("div", {
				role: "group",
				"aria-label": U(h ? "manage:taskControls.followupsGroupLabel" : "manage:taskControls.groupLabel", { task: W(t) }),
				className: "flex flex-wrap items-center justify-end gap-2",
				children: [m ? /* @__PURE__ */ (0, Y.jsx)(x, {
					value: t.control.speed_mode,
					busy: f.isPending || g,
					animate: t.control?.state === "running",
					onChange: (e) => f.mutate(e)
				}) : null, p.map((t) => {
					let n = (h ? Je : qe)[t], i = t === "cancel" ? d.isPending : u.isPending && u.variables?.action === t, a = t === "cancel" ? g : u.isPending || g;
					return /* @__PURE__ */ (0, Y.jsx)(r, {
						type: "button",
						variant: "secondary",
						size: "small",
						leadingIcon: i ? e : Ke[t],
						"aria-label": n,
						title: n,
						...P(i),
						"aria-disabled": a || void 0,
						onClick: () => C(t),
						children: /* @__PURE__ */ (0, Y.jsx)("span", {
							"data-copy-key": `tasks.control.action.${h ? "followups." : ""}${t}`,
							children: n
						})
					}, t);
				})]
			}),
			b && v && v.command.action !== "cancel" ? /* @__PURE__ */ (0, Y.jsx)(Xe, {
				...v,
				className: "mt-2"
			}) : null,
			f.error ? /* @__PURE__ */ (0, Y.jsx)(y, {
				tone: "error",
				children: ae(f.error)
			}) : null
		]
	});
}
// src/react/activity/task-resources.tsx
var $e = {
	cpu: {
		name: "CPU",
		color: "blue"
	},
	gpu: {
		name: "GPU",
		color: "purple"
	},
	vram: {
		name: "VRAM",
		color: "yellow"
	},
	memory: {
		name: "RAM",
		color: "lime"
	},
	network: {
		name: U("manage:taskResources.network"),
		color: "cyan"
	}
};
function et(e) {
	return e.state === "sampling" ? U("manage:taskResources.sampling") : e.via === "cloud" ? U("manage:taskResources.viaCloudDrive") : U("manage:taskResources.unavailable");
}
function tt(e, t) {
	return t === 0 ? U("manage:taskResources.idle") : e === "network" ? `${I(t)}/s` : e === "vram" || e === "memory" ? I(t) : `${t.toLocaleString(z, { maximumFractionDigits: 1 })}%`;
}
function nt(e, t) {
	return t ? e === "video-demosaic" || t.state === "ready" && (t.bytes ?? 0) > 0 : !1;
}
function Q({ metricKey: e, metric: n, value: r }) {
	let i = $e[e], a = n.state === "ready" && r !== null, o = a && n.high, s = a ? tt(e, r) : et(n), c = [n.reason ? ee(n, "reason") : "", o ? U("manage:taskResources.highUsage") : ""].filter(Boolean).join("\n");
	return /* @__PURE__ */ (0, Y.jsx)(Re, {
		color: i.color,
		high: o,
		tabIndex: c ? 0 : void 0,
		title: c || void 0,
		"data-task-resource": e,
		"data-resource-state": n.state,
		"data-resource-via": n.via,
		"data-resource-high": o || void 0,
		"data-resource-idle": a && r === 0 || void 0,
		"data-copy-ignore": "",
		children: /* @__PURE__ */ (0, Y.jsxs)("span", {
			className: "inline-flex items-baseline gap-1",
			children: [
				/* @__PURE__ */ (0, Y.jsx)("span", { children: i.name }),
				" ",
				a && r !== 0 ? /* @__PURE__ */ (0, Y.jsx)(t, { value: s }) : /* @__PURE__ */ (0, Y.jsx)("span", { children: s })
			]
		})
	});
}
function rt({ run: e, active: t = B(e) || !!e.control }) {
	if (!t || !e.resources) return null;
	let n = e.resources, r = nt(e.task_key, n.vram), i = nt(e.task_key, n.memory);
	return /* @__PURE__ */ (0, Y.jsxs)("div", {
		"data-task-resources": e.id,
		className: "flex min-w-0 flex-wrap items-center gap-2",
		children: [
			/* @__PURE__ */ (0, Y.jsx)(Q, {
				metricKey: "cpu",
				metric: n.cpu,
				value: n.cpu.percent
			}),
			/* @__PURE__ */ (0, Y.jsx)(Q, {
				metricKey: "gpu",
				metric: n.gpu,
				value: n.gpu.percent
			}),
			r ? /* @__PURE__ */ (0, Y.jsx)(Q, {
				metricKey: "vram",
				metric: n.vram,
				value: n.vram.bytes
			}) : null,
			i ? /* @__PURE__ */ (0, Y.jsx)(Q, {
				metricKey: "memory",
				metric: n.memory,
				value: n.memory.bytes
			}) : null,
			/* @__PURE__ */ (0, Y.jsx)(Q, {
				metricKey: "network",
				metric: n.network,
				value: n.network.bytes_per_second
			})
		]
	});
}
// src/react/activity/activity-page.tsx
var it = q(he), at = (e) => q(() => e ? C : !1), ot = /* @__PURE__ */ new Set(["upgrade-repairs"]), st = /* @__PURE__ */ new Set(["asset_id", "name"]), ct = {
	succeeded: "lime",
	failed: "rose",
	cancelled: "rose",
	interrupted: "yellow",
	running: "blue",
	pending: "neutral"
}, lt = {
	running: U("manage:taskStatus.running"),
	pausing: U("manage:taskStatus.pausing"),
	paused: U("manage:taskStatus.paused"),
	cancelling: U("manage:taskStatus.canceling")
};
function ut({ run: e }) {
	let t = e.control?.state;
	if (t && (t !== "running" || !B(e))) return /* @__PURE__ */ (0, Y.jsx)(i, {
		color: t === "running" ? "blue" : "neutral",
		children: /* @__PURE__ */ (0, Y.jsx)("span", {
			"data-copy-key": `tasks.control.state.${t}`,
			children: lt[t]
		})
	});
	let n = e.status === "failed" && e.task_key === "library-processing" && e.result_summary?.outcome === "partial", r = n || e.status === "succeeded" && R(e);
	return /* @__PURE__ */ (0, Y.jsx)(i, {
		color: r ? "yellow" : ct[e.status] ?? "neutral",
		children: n ? U("manage:taskStatus.partial") : r ? U("manage:taskStatus.issuesFound") : we(e.status)
	});
}
function dt({ rows: e, visible: t }) {
	let [n, r] = (0, J.useState)({
		pageIndex: 0,
		pageSize: 20
	}), { pageSize: i } = n, o = Math.min(n.pageIndex, Math.max(0, Math.ceil(e.length / i) - 1));
	return /* @__PURE__ */ (0, Y.jsxs)(Y.Fragment, { children: [/* @__PURE__ */ (0, Y.jsx)("ul", {
		className: "-mr-5 flex min-w-0 flex-col",
		children: e.slice(o * i, (o + 1) * i).map((e) => {
			let n = ue(e);
			return /* @__PURE__ */ (0, Y.jsxs)("li", {
				"data-status": e.status,
				"data-followup-key": e.followup_key,
				className: "flex min-w-0 flex-col gap-1 border-t border-separator-border py-2.5 pr-10 pl-5",
				children: [
					/* @__PURE__ */ (0, Y.jsxs)("div", {
						className: "flex min-w-0 flex-wrap items-start justify-between gap-3",
						children: [/* @__PURE__ */ (0, Y.jsxs)("div", {
							className: "flex min-w-0 flex-1 basis-40 flex-wrap items-center gap-x-2 gap-y-1",
							children: [
								/* @__PURE__ */ (0, Y.jsx)(D, {
									taskKey: e.task_key,
									className: "size-4 shrink-0 text-text-secondary"
								}),
								/* @__PURE__ */ (0, Y.jsx)("span", {
									className: "min-w-0 break-words text-caption-1-regular text-text-primary",
									children: W(e)
								}),
								/* @__PURE__ */ (0, Y.jsx)(ut, { run: e }),
								n ? /* @__PURE__ */ (0, Y.jsx)("span", {
									className: "min-w-0 break-words text-caption-1-regular text-text-secondary",
									children: n
								}) : null
							]
						}), /* @__PURE__ */ (0, Y.jsx)(Qe, {
							run: e,
							visible: t
						})]
					}),
					/* @__PURE__ */ (0, Y.jsx)(rt, { run: e }),
					Object.keys(e.result_summary || {}).length ? /* @__PURE__ */ (0, Y.jsx)("div", {
						className: "w-full min-w-0",
						children: /* @__PURE__ */ (0, Y.jsx)(l, {
							findable: !0,
							summary: U("manage:taskCenter.technicalDetails"),
							contentClassName: "pb-2.5",
							children: /* @__PURE__ */ (0, Y.jsx)(a, {
								code: JSON.stringify(e.result_summary, null, 2),
								language: "json",
								label: U("manage:taskCenter.taskTechnicalDetails", { task: W(e) })
							})
						})
					}) : null
				]
			}, e.id);
		})
	}), /* @__PURE__ */ (0, Y.jsx)(c, {
		label: U("manage:taskCenter.taskDetails"),
		total: e.length,
		pagination: {
			...n,
			pageIndex: o
		},
		onChange: r
	})] });
}
var ft = (e) => `run-${e.id}-followups`;
function pt({ run: e, meta: t, progress: n, children: r, error: i, issues: o, followups: s, followupTotal: c = 0, badge: u, resourceActive: d, controlled: f, detailOpen: p, onDetailOpenChange: m }) {
	let [h, g] = (0, J.useState)(!!s?.some(B)), _ = p ?? h, y = m ?? g, b = (f || [e]).map((e) => e.id), x = c > (s?.length || 0), C = K({
		queryKey: [
			...T,
			"followups",
			b
		],
		enabled: _ && x,
		queryFn: async ({ signal: e }) => (await Promise.all(b.map((t) => M(`/api/tasks/${t}`, e)))).flatMap((e) => e.followups),
		refetchInterval: at(d)
	}), w = (e) => e.status === "running" ? 3 : e.status === "pending" ? 2 : +(e.status === "failed" || e.status === "interrupted"), E = [...(x ? C.data : void 0) || s || []].sort((e, t) => w(t) - w(e) || t.id - e.id), O = E.length, k = Math.max(s?.length || 0, c), A = Oe(e), j = String(i || "").trim(), N = ye(j);
	return /* @__PURE__ */ (0, Y.jsxs)("li", {
		id: `run-${e.id}`,
		"data-status": e.status,
		"data-task-key": e.task_key,
		"data-run-id": e.id,
		className: F({
			padding: "none",
			bordered: e.status === "failed" ? "error" : void 0,
			className: "flex flex-col"
		}),
		children: [
			/* @__PURE__ */ (0, Y.jsxs)("div", {
				className: "flex flex-col gap-2 px-5 py-4",
				children: [
					/* @__PURE__ */ (0, Y.jsxs)("div", {
						className: "flex min-w-0 flex-wrap items-start justify-between gap-3",
						children: [/* @__PURE__ */ (0, Y.jsxs)("div", {
							className: "flex min-w-0 flex-1 basis-48 flex-wrap items-center gap-2",
							children: [
								/* @__PURE__ */ (0, Y.jsx)(D, {
									taskKey: e.task_key,
									className: "size-5 shrink-0 text-text-secondary"
								}),
								/* @__PURE__ */ (0, Y.jsx)("strong", {
									className: "min-w-0 break-words text-title-3-medium text-text-primary",
									children: W(e)
								}),
								u ?? /* @__PURE__ */ (0, Y.jsx)(ut, { run: e })
							]
						}), /* @__PURE__ */ (0, Y.jsx)(Qe, {
							run: e,
							runs: f
						})]
					}),
					n,
					/* @__PURE__ */ (0, Y.jsx)("p", {
						className: "text-caption-1-regular text-text-secondary",
						children: t
					}),
					/* @__PURE__ */ (0, Y.jsx)(rt, {
						run: e,
						active: d
					}),
					A ? /* @__PURE__ */ (0, Y.jsx)(v, {
						href: A.href,
						"data-task-subject": e.id,
						title: A.label,
						className: "min-w-0 max-w-full self-start truncate text-text-primary",
						children: A.label
					}) : null,
					N ? /* @__PURE__ */ (0, Y.jsx)("p", {
						"data-task-error": "",
						className: "text-caption-1-regular text-text-secondary wrap-anywhere",
						children: N
					}) : null,
					r
				]
			}),
			o ? /* @__PURE__ */ (0, Y.jsx)("div", {
				className: "border-t border-separator-border",
				children: o
			}) : null,
			N && j !== N ? /* @__PURE__ */ (0, Y.jsx)("div", {
				className: "border-t border-separator-border",
				children: /* @__PURE__ */ (0, Y.jsx)(l, {
					row: !0,
					findable: !0,
					summary: U("manage:taskCenter.errorDetails"),
					contentClassName: "pb-5",
					children: /* @__PURE__ */ (0, Y.jsx)(Fe, {
						label: U("manage:taskCenter.taskErrorDetails", { task: W(e) }),
						children: j
					})
				})
			}) : null,
			k ? /* @__PURE__ */ (0, Y.jsx)("div", {
				className: "border-t border-separator-border",
				children: /* @__PURE__ */ (0, Y.jsx)(l, {
					row: !0,
					summary: U("manage:taskCenter.taskDetailsCount", { count: k }),
					contentClassName: "pb-5",
					isOpen: _,
					onOpenChange: y,
					children: /* @__PURE__ */ (0, Y.jsxs)("div", {
						id: ft(e),
						tabIndex: -1,
						className: "flex flex-col gap-2 scroll-mt-20 outline-none",
						children: [
							C.error ? /* @__PURE__ */ (0, Y.jsx)(S, {
								titleKey: "manage:taskCenter.detailLoadFailed",
								query: C
							}) : null,
							O < k ? /* @__PURE__ */ (0, Y.jsx)("p", {
								className: "text-caption-1-regular text-text-secondary",
								children: U("manage:taskCenter.showingCount", { count: O })
							}) : null,
							/* @__PURE__ */ (0, Y.jsx)(dt, {
								rows: E,
								visible: _
							})
						]
					})
				})
			}) : null,
			Object.keys(e.result_summary || {}).some((e) => !(A && st.has(e))) ? /* @__PURE__ */ (0, Y.jsx)("div", {
				className: "border-t border-separator-border",
				children: /* @__PURE__ */ (0, Y.jsx)(l, {
					row: !0,
					findable: !0,
					summary: U("manage:taskCenter.technicalDetails"),
					contentClassName: "pb-5",
					children: /* @__PURE__ */ (0, Y.jsx)(a, {
						code: JSON.stringify(e.result_summary, null, 2),
						language: "json",
						label: U("manage:taskCenter.taskTechnicalDetails", { task: W(e) })
					})
				})
			}) : null
		]
	});
}
function mt({ run: e, followups: n, followupTotal: r }) {
	let i = e.progress_total || 0, a = e.progress_current || 0, o = e.control?.state, s = o && o !== "running", c = s ? lt[o] : _e(e) || U("manage:taskCenter.inProgress"), l = i > 0 ? U("manage:taskCenter.progressItems", { progress: ve(a, i) }) : "", u = `${o || e.status}:${e.progress_params?.stage || e.progress_code || ""}`, d = /* @__PURE__ */ (0, Y.jsx)(k, {
		phase: u,
		children: c
	}), f = ie(e.elapsed_seconds), p = [E[e.trigger] || e.trigger, f && U("manage:taskCenter.runningFor", { elapsed: f })].filter(Boolean).join(" · ");
	return /* @__PURE__ */ (0, Y.jsx)(pt, {
		run: e,
		meta: p,
		followups: n,
		followupTotal: r,
		progress: s && !(i > 0) ? /* @__PURE__ */ (0, Y.jsx)("p", {
			"data-copy-key": `tasks.control.state.${o}`,
			className: "text-caption-1-regular text-text-secondary",
			children: c
		}) : /* @__PURE__ */ (0, Y.jsx)(O, {
			embedded: !0,
			kind: j(e.task_key, String(e.progress_params?.stage || "") || null),
			label: l ? `${c} · ${l}` : c,
			labelContent: l ? /* @__PURE__ */ (0, Y.jsxs)(Y.Fragment, { children: [
				d,
				" · ",
				/* @__PURE__ */ (0, Y.jsx)(t, { value: l })
			] }) : d,
			value: Math.min(a, i),
			total: i
		})
	});
}
function ht({ run: e, followups: t, runs: n, latest: r, followupTotal: a, followupFailed: o = 0, followupCancelled: s = 0 }) {
	let [c, u] = (0, J.useState)(!!t?.some(B)), d = () => {
		u(!0), requestAnimationFrame(() => {
			let t = document.getElementById(ft(e));
			if (!t) return;
			let n = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
			t.scrollIntoView({
				behavior: n ? "auto" : "smooth",
				block: "start"
			}), t.focus({ preventScroll: !0 });
		});
	}, f = !!(n && n.length > 1 && a), p = f ? [U("manage:taskCenter.processedTotal", { count: a }), o ? /* @__PURE__ */ (0, Y.jsx)(Pe, {
		onPress: d,
		label: U("manage:taskCenter.showFailedDetails", { count: o }),
		children: U("manage:taskCenter.failedCount", { count: o })
	}) : ""].filter(Boolean) : Te(Oe(e) ? {
		...e.result_summary,
		name: ""
	} : e.result_summary).filter((t) => t !== H(e) && t !== ye(H(e))), m = Ee(e), h = ge(e, r), v = ie(e.elapsed_seconds), y = n && n.length > 1 ? n[n.length - 1] : void 0, b = (y ? [
		E[e.trigger] || e.trigger,
		U("manage:taskCenter.lastRuns", { count: n.length }),
		`${V(y.finished_at)} – ${V(e.finished_at)}`
	] : [
		E[e.trigger] || e.trigger,
		V(e.finished_at),
		v && U("manage:taskCenter.took", { elapsed: v })
	]).filter(Boolean).join(" · ");
	return /* @__PURE__ */ (0, Y.jsxs)(pt, {
		run: e,
		meta: b,
		error: H(e),
		followups: t,
		followupTotal: a,
		controlled: n,
		detailOpen: c,
		onDetailOpenChange: u,
		issues: m.length ? /* @__PURE__ */ (0, Y.jsx)(l, {
			row: !0,
			findable: !0,
			summary: U("manage:taskCenter.issueDetailsCount", { count: m.length }),
			contentClassName: "pb-5",
			children: /* @__PURE__ */ (0, Y.jsx)(Fe, {
				label: U("manage:taskCenter.issueDetails"),
				children: /* @__PURE__ */ (0, Y.jsx)("ul", {
					className: "flex min-w-0 flex-col whitespace-normal",
					"data-task-issues": "",
					children: m.map((e, t) => /* @__PURE__ */ (0, Y.jsx)(g, {
						title: /* @__PURE__ */ (0, Y.jsxs)(Y.Fragment, { children: [e.label, e.provider || e.kind ? /* @__PURE__ */ (0, Y.jsxs)("span", {
							className: "text-body-2-regular text-text-secondary",
							children: [" · ", [e.provider, e.kind].filter(Boolean).join(" · ")]
						}) : null] }),
						children: /* @__PURE__ */ (0, Y.jsx)(Ie, {
							text: e.error,
							className: "text-caption-1-regular text-text-secondary"
						})
					}, `${e.source}-${t}`))
				})
			})
		}) : void 0,
		badge: s && e.status === "succeeded" ? /* @__PURE__ */ (0, Y.jsx)(i, {
			color: "rose",
			children: /* @__PURE__ */ (0, Y.jsx)("span", {
				"data-copy-key": `tasks.followups.cancelled.${s === a ? "all" : "partial"}`,
				children: U(s === a ? "manage:taskCenter.followupsCanceled" : "manage:taskCenter.someFollowupsCanceled")
			})
		}) : f && o ? /* @__PURE__ */ (0, Y.jsx)(i, {
			color: "yellow",
			children: U("manage:taskStatus.issuesFound")
		}) : void 0,
		children: [
			s ? /* @__PURE__ */ (0, Y.jsx)("p", {
				className: "text-caption-1-regular text-text-secondary",
				children: U("manage:taskCenter.followupsCanceledCount", { count: s })
			}) : null,
			p.length === 1 ? /* @__PURE__ */ (0, Y.jsx)("p", {
				className: "text-caption-1-regular text-text-secondary wrap-anywhere",
				children: p[0]
			}) : p.length ? /* @__PURE__ */ (0, Y.jsx)("ul", {
				className: "flex list-disc flex-col gap-1 pl-5 text-caption-1-regular text-text-secondary wrap-anywhere",
				children: p.map((e, t) => /* @__PURE__ */ (0, Y.jsx)("li", { children: e }, t))
			}) : null,
			!m.length && R(e) && ["follow-check", "feed-check"].includes(e.task_key) ? /* @__PURE__ */ (0, Y.jsx)("p", {
				className: "text-body-2-regular text-text-secondary",
				children: U("manage:taskCenter.noIssueDetails")
			}) : null,
			h ? /* @__PURE__ */ (0, Y.jsx)(_, {
				href: h.href,
				size: "small",
				trailingIcon: fe,
				className: "self-start",
				children: h.label
			}) : null
		]
	});
}
function gt({ runs: e, followups: n, counts: r }) {
	let a = e[0], o = e[e.length - 1], s = L(r, e), c = Math.max(s.total, n.length), l = s.total ? s.settled : n.filter((e) => !B(e)).length, u = s.total ? s.failed : n.filter((e) => e.status === "failed" || e.status === "interrupted").length, d = U("manage:taskCenter.processedProgress", { progress: ve(l, c) }), f = u ? U("manage:taskCenter.failedSuffix", { count: u }) : "", p = [
		E[a.trigger] || a.trigger,
		e.length > 1 ? U("manage:taskCenter.batches", { count: e.length }) : "",
		U("manage:taskCenter.startedAt", { time: V(o.started_at || o.finished_at) })
	].filter(Boolean).join(" · ");
	return /* @__PURE__ */ (0, Y.jsx)(pt, {
		run: a,
		meta: p,
		followups: n,
		followupTotal: c,
		resourceActive: !0,
		controlled: e,
		badge: a.control ? /* @__PURE__ */ (0, Y.jsx)(ut, { run: a }) : /* @__PURE__ */ (0, Y.jsx)(i, {
			color: "blue",
			children: U("manage:taskStatus.running")
		}),
		progress: /* @__PURE__ */ (0, Y.jsx)(O, {
			embedded: !0,
			kind: j(a.task_key),
			value: l,
			total: c,
			label: d + f,
			labelContent: /* @__PURE__ */ (0, Y.jsxs)(Y.Fragment, { children: [/* @__PURE__ */ (0, Y.jsx)(t, { value: d }), f] })
		})
	});
}
function _t({ title: e, action: t, children: n }) {
	let r = (0, J.useId)();
	return /* @__PURE__ */ (0, Y.jsxs)("section", {
		"aria-labelledby": r,
		className: "flex min-w-0 flex-col gap-3",
		children: [t ? /* @__PURE__ */ (0, Y.jsxs)("div", {
			className: "flex min-w-0 flex-wrap items-center gap-3",
			children: [/* @__PURE__ */ (0, Y.jsx)("h3", {
				id: r,
				className: "text-title-2-medium text-text-primary",
				children: e
			}), t]
		}) : /* @__PURE__ */ (0, Y.jsx)("h3", {
			id: r,
			className: "text-title-2-medium text-text-primary",
			children: e
		}), n]
	});
}
function $({ live: e = !1, paginate: t = !0, children: n }) {
	let [r, i] = (0, J.useState)({
		pageIndex: 0,
		pageSize: 20
	}), a = J.Children.toArray(n), { pageSize: o } = r, s = Math.min(r.pageIndex, Math.max(0, Math.ceil(a.length / o) - 1));
	return /* @__PURE__ */ (0, Y.jsxs)(Y.Fragment, { children: [/* @__PURE__ */ (0, Y.jsx)("ul", {
		"aria-live": e ? "polite" : void 0,
		className: "flex min-w-0 flex-col gap-3",
		children: t ? a.slice(s * o, (s + 1) * o) : a
	}), t ? /* @__PURE__ */ (0, Y.jsx)(c, {
		label: U("manage:taskCenter.taskList"),
		total: a.length,
		pagination: {
			...r,
			pageIndex: s
		},
		onChange: i
	}) : null] });
}
function vt() {
	return /* @__PURE__ */ (0, Y.jsx)(Ne, { children: /* @__PURE__ */ (0, Y.jsxs)(Ze, { children: [
		/* @__PURE__ */ (0, Y.jsx)(n, {}),
		/* @__PURE__ */ (0, Y.jsx)(yt, {}),
		/* @__PURE__ */ (0, Y.jsx)(Ge, {}),
		/* @__PURE__ */ (0, Y.jsx)(u, {})
	] }) });
}
function yt() {
	let [e, t] = (0, J.useState)(1), [n, r] = (0, J.useState)(20), [i, a] = (0, J.useState)(""), o = K({
		queryKey: e === 1 && n === 20 && !i ? T : [
			...T,
			"page",
			e,
			n,
			i
		],
		queryFn: ({ signal: t }) => se(t, e, n, i),
		refetchInterval: it,
		placeholderData: (e) => e
	}), [s, l] = (0, J.useState)(o.data);
	o.data && o.data !== s && l(o.data);
	let u = o.data || s;
	if (!u) return o.error ? /* @__PURE__ */ (0, Y.jsx)(S, {
		titleKey: "manage:taskCenter.loadFailed",
		query: o
	}) : /* @__PURE__ */ (0, Y.jsx)("div", {
		role: "status",
		"aria-label": U("manage:manageSkeleton.loadingPage"),
		"data-skeleton": "",
		children: /* @__PURE__ */ (0, Y.jsx)("div", {
			className: "flex flex-col gap-8",
			inert: !0,
			"aria-hidden": "true",
			dangerouslySetInnerHTML: { __html: De() }
		})
	});
	let f = u.finished || [], p = u.working_parents || [], m = [
		...u.running || [],
		...u.skipped || [],
		...f,
		...p
	], g = de(m), _ = new Set(m.map((e) => e.id)), v = (e) => e.filter((e) => !(e.followup_key && e.parent_run_id != null && _.has(e.parent_run_id))), b = v(f), x = u.followup_counts || {}, C = (e) => e.flatMap((e) => g.get(e.id) || []), w = [...b, ...v(p)].filter((e) => L(x, [e]).active > 0 || g.get(e.id)?.some(B)).sort((e, t) => t.id - e.id), E = v(u.running || []), D = v(u.skipped || []), O = b.filter((e) => !w.includes(e) && !D.some((t) => t.id === e.id)), k = (e) => (g.get(e.id) || []).every((e) => e.status === "succeeded" && !R(e)) && L(x, [e]).failed === 0, A = le(O, (e) => pe(e) && (k(e) || ot.has(e.task_key))), j = ce(w, (e) => e.control?.state || "").sort((e, t) => t.run.id - e.run.id), M = me(m), N = !E.length && !w.length && !D.length && !O.length && !i;
	return /* @__PURE__ */ (0, Y.jsxs)(Y.Fragment, { children: [
		o.error ? /* @__PURE__ */ (0, Y.jsx)(S, {
			titleKey: "manage:taskCenter.loadFailed",
			query: o
		}) : null,
		u.available === !1 ? /* @__PURE__ */ (0, Y.jsx)(y, {
			tone: "warning",
			children: u.message || U("manage:taskCenter.tableNotReady")
		}) : null,
		N ? /* @__PURE__ */ (0, Y.jsx)(d, {
			icon: ke,
			title: U("manage:taskCenter.emptyTitle"),
			children: U("manage:taskCenter.emptyText")
		}) : /* @__PURE__ */ (0, Y.jsxs)(Y.Fragment, { children: [
			/* @__PURE__ */ (0, Y.jsx)(_t, {
				title: U("manage:taskCenter.inProgress"),
				children: E.length || w.length ? /* @__PURE__ */ (0, Y.jsxs)($, {
					live: !0,
					children: [E.map((e) => /* @__PURE__ */ (0, Y.jsx)(mt, {
						run: e,
						followups: g.get(e.id),
						followupTotal: L(x, [e]).total
					}, e.id)), j.map(({ run: e, runs: t }) => /* @__PURE__ */ (0, Y.jsx)(gt, {
						runs: t,
						followups: C(t),
						counts: x
					}, e.id))]
				}) : /* @__PURE__ */ (0, Y.jsx)(y, {
					tone: "neutral",
					children: U("manage:taskCenter.noneRunning")
				})
			}),
			D.length ? /* @__PURE__ */ (0, Y.jsx)(_t, {
				title: U("manage:taskCenter.skipped"),
				children: /* @__PURE__ */ (0, Y.jsx)($, { children: D.map((e) => /* @__PURE__ */ (0, Y.jsx)(ht, {
					run: e,
					latest: M.has(e.id),
					followups: g.get(e.id)
				}, e.id)) })
			}) : null,
			O.length || u.finished_total || i ? /* @__PURE__ */ (0, Y.jsxs)(_t, {
				title: U("manage:taskCenter.recentlyCompleted"),
				action: /* @__PURE__ */ (0, Y.jsx)(h, {
					label: U("manage:taskCenter.search"),
					value: i,
					onQuery: (e) => {
						a(e), t(1);
					}
				}),
				children: [
					i && !u.finished_total ? /* @__PURE__ */ (0, Y.jsx)(y, {
						tone: "neutral",
						children: U("manage:taskCenter.noMatches")
					}) : null,
					O.length ? /* @__PURE__ */ (0, Y.jsx)($, {
						paginate: !1,
						children: A.map(({ run: e, runs: t }) => {
							let n = L(x, t);
							return /* @__PURE__ */ (0, Y.jsx)(ht, {
								run: e,
								runs: t,
								latest: M.has(e.id),
								followups: C(t),
								followupTotal: n.total,
								followupFailed: n.failed,
								followupCancelled: n.cancelled
							}, e.id);
						})
					}) : null,
					/* @__PURE__ */ (0, Y.jsx)(c, {
						label: U("manage:taskCenter.recentlyCompleted"),
						total: u.finished_total ?? b.length,
						unit: U("manage:taskCenter.footerUnit"),
						pageUnit: U("manage:taskCenter.footerPageUnit"),
						pagination: {
							pageIndex: (u.finished_page || e) - 1,
							pageSize: n
						},
						onChange: (i) => {
							i.pageIndex + 1 === e && i.pageSize === n ? o.refetch() : (t(i.pageIndex + 1), r(i.pageSize));
						}
					})
				]
			}) : null
		] })
	] });
}
export { vt as ActivityPage };

//# debugId=546dbfa5-adcc-494b-ac93-4bd82e6ee744