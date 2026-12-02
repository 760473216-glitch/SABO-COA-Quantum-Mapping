"""Plotting definitions selected from the archived analysis. See docs/FIGURES.md."""
import math
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import FuncFormatter, NullFormatter
import numpy as np
import pandas as pd

PAIR = ["circuit_id", "topology", "run_id", "seed"]


METHODS = {
    "exp2": ("SABO-COA", "Ref-Greedy", "A*", "SABRE"),
    "exp3": ("SABO-COA", "A*", "SABRE"),
    "exp4": ("Full SABO-COA", "Perm-only", "Perm+Schedule", "SABO-COA w/o key"),
}


COLORS = {"SABO-COA": "#176963", "Full SABO-COA": "#176963", "SABRE": "#586E99",
          "A*": "#A66038", "Ref-Greedy": "#73777D", "Perm-only": "#777F8B",
          "Perm+Schedule": "#A66038", "SABO-COA w/o key": "#586E99"}


SOURCES = {"controlled": "#176963", "mqt": "#586E99", "qasmbench": "#A66038", "queko": "#865A80"}


MARKERS = ("o", "s", "^", "D")


def style():
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "axes.titlesize": 12,
                         "axes.labelsize": 11, "legend.fontsize": 11, "xtick.labelsize": 11,
                         "ytick.labelsize": 11, "axes.spines.top": False, "axes.spines.right": False,
                         "legend.frameon": False, "pdf.fonttype": 42, "savefig.facecolor": "white"})


class Figures:
    def __init__(self, folder):
        self.folder = folder
        self.folder.mkdir(parents=True, exist_ok=True)
        self.records = []

    def save(self, fig, name, caption, source):
        for extension in ("pdf", "png"):
            fig.savefig(self.folder / f"{name}.{extension}", dpi=300, bbox_inches="tight", pad_inches=0.12)
        plt.close(fig)
        self.records.append(dict(figure=name, legend=caption, source=source))


def workflow(art):
    fig, ax = plt.subplots(figsize=(8, 7))
    fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    ax.set(xlim=(0, 10), ylim=(0, 10))
    ax.axis("off")
    def box(x, y, width, label, color="#F1F3F4"):
        patch = FancyBboxPatch((x, y), width, 1.1, boxstyle="round,pad=0.055,rounding_size=0.12",
                               facecolor=color, edgecolor="#697778", linewidth=0.9)
        ax.add_patch(patch)
        ax.text(x+width/2, y+0.55, label, ha="center", va="center", linespacing=1.45)
    def arrow(x0, y0, x1, y1):
        ax.annotate("", (x1,y1), (x0,y0), arrowprops=dict(arrowstyle="-|>", color="#526369", lw=1.2))
    box(1.7, 8.55, 6.6, "Input circuit and device graph\nBind once · freeze gate angles and causal DAG")
    box(0.35, 6.55, 4.35, "Placement keys · one per site\nStable sort → initial layout", "#E0F1ED")
    box(5.3, 6.55, 4.35, "Schedule keys · one per CX\nPriority among ready CX gates", "#E7EDF7")
    arrow(3.45,8.55,2.6,7.73)
    arrow(6.55,8.55,7.4,7.73)
    box(1.05, 4.6, 7.9, "SABO exploration ⇄ COA refinement\nIndependent layer updates · bounded elite polish and restart")
    arrow(2.65,6.55,3.35,5.82)
    arrow(7.35,6.55,6.65,5.82)
    box(1.05, 2.62, 7.9, "Drain ready 1Q gates · route the CX front\nFour look-ahead layers · emit native CX and direction corrections")
    arrow(5,4.6,5,3.82)
    box(1.05, 0.65, 7.9, "Pareto archive over gates, depth, proxy and CX\nSelect by the same loss used in search · verify the mapped circuit", "#E0F1ED")
    arrow(5,2.62,5,1.85)
    art.save(fig,"fig01_two_layer_mapper","冻结角度后，布局键与双比特门优先级进入独立更新的两层编码。图中展示一次候选产生、路由与选择的流程。","results/protocol_summary.json")


def continuous(art, data):
    alg = ["PSO", "DE", "SABO", "COA", "SABO-COA"]
    order = [f"F{i}" for i in range(1, 11)]
    ranks = data.pivot(index="function_id", columns="method", values="rank").reindex(index=order, columns=alg)
    if ranks.isna().any().any():
        raise ValueError("missing F1–F10 rank for one or more optimizers")
    fig, (ax, side) = plt.subplots(1, 2, figsize=(8.8, 5), layout="constrained",
                                   gridspec_kw={"width_ratios":[1.7,1]})
    x_edges=np.arange(len(alg)+1)-0.5
    y_edges=np.arange(len(order)+1)-0.5
    ax.pcolormesh(x_edges,y_edges,ranks.to_numpy(),cmap="Blues_r",vmin=1,vmax=6,
                  shading="flat",edgecolors="none",rasterized=False)
    ax.set(xlim=(x_edges[0],x_edges[-1]),ylim=(y_edges[-1],y_edges[0]))
    ax.set_xticks(range(5), alg, rotation=28, ha="right")
    ax.set_yticks(range(10), order)
    for i, j in np.ndindex(*ranks.shape):
        rank = ranks.iat[i, j]
        ax.text(j, i, f"{rank:g}", ha="center", va="center", color="white" if rank<3 else "#19303D")
    means = ranks.mean().sort_values()
    side.scatter(means, range(5), c=["#176963" if m=="SABO-COA" else "#788495" for m in means.index], s=60)
    side.set_yticks(range(5), means.index)
    side.invert_yaxis()
    side.set(xlabel="Mean rank", xlim=(0.8, 5.2))
    ax.set_title("a   Function ranks", loc="left")
    side.set_title("b   Across functions", loc="left")
    art.save(fig,"fig02_continuous_ranks","每个函数的名次来自 30 个独立种子下的终点目标均值，名次越低越好。右图等权平均十个函数的名次。","exp1/function_summary.csv")


def _benefit(data, comparator, focal, metrics=("mapped_cx", "mapped_depth")):
    target = data[data.method == focal].set_index(PAIR)
    reference = data[data.method == comparator].set_index(PAIR).reindex(target.index)
    out = reference[list(metrics)] - target[list(metrics)]
    return out.reset_index()


def _source(cid):
    return cid.split(".", 1)[0].lower()


def _short_cid(cid):
    return re.sub(r"^(controlled\.|mqt\.alg\.|qasmbench\.qasm2\.|queko\.bntf\.|synthetic\.)", "", cid)


def primary(art, data):
    focal, *baseline = METHODS["exp2"]
    devices = sorted(data.topology.unique())
    fig, axes = plt.subplots(len(devices), 2, figsize=(8.8, 2.2*len(devices)+0.6), layout="constrained", squeeze=False)
    for col, (metric,label) in enumerate([("mapped_cx","CX"), ("mapped_depth","depth")]):
        for j, comp in enumerate(baseline):
            contrasts = _benefit(data, comp, focal).groupby(["topology","circuit_id"])[metric].mean()
            for row, device in enumerate(devices):
                ax = axes[row,col]
                values = contrasts.loc[device].sort_index()
                offsets = np.linspace(-0.17, 0.17, len(values))
                for (cid, val), offset in zip(values.items(), offsets):
                    source = _source(cid)
                    ax.scatter(val, j+offset, color=SOURCES.get(source, "#666666"),
                               marker=MARKERS[list(SOURCES).index(source)] if source in SOURCES else "o",
                               s=14, alpha=0.75)
                ax.plot(np.median(values), j, marker="|", ms=17, mew=2, color="black")
                ax.axvline(0, color="#B9C0C2", lw=.7, zorder=0)
                ax.set_yticks(range(3), baseline if col==0 else [""]*3)
                ax.set_title(f"{device} · {label}", loc="left")
                if row == len(devices)-1:
                    ax.set_xlabel(f"Comparator − SABO-COA ({label})")
    fig.legend(handles=[Line2D([], [], marker=m, color=c, ls="", label=s) for (s,c),m in zip(SOURCES.items(),MARKERS)],
               loc="outside upper center", ncols=4)
    art.save(fig,"fig03_primary_sources_devices","每点为一条线路在同一拓扑上 10 个配对种子的平均差；正值表示 SABO-COA 使用更少 CX 或较浅深度。黑色短线为线路中位数。","tables/exp2_structure_raw.csv")
    contrasts = _benefit(data, "SABRE", focal)
    for topology, group in contrasts.groupby("topology"):
        ids = sorted(group.circuit_id.unique())
        tag = re.sub("[^a-z0-9]+","_",topology.lower()).strip("_")
        for part in range(math.ceil(len(ids)/10)):
            selected = ids[part*10:(part+1)*10]
            fig, axes = plt.subplots(1,2,figsize=(10.4, max(2.6,.44*len(selected)+1.4)),layout="constrained")
            for i,(metric,label) in enumerate([("mapped_cx","CX"),("mapped_depth","depth")]):
                ax=axes[i]
                arrays = [group.loc[group.circuit_id==cid,metric].to_numpy() for cid in selected]
                ax.boxplot(arrays, orientation="horizontal", positions=range(len(selected)), widths=.50,
                           whis=(0,100), patch_artist=True, boxprops={"facecolor":"#C8DFDA"},
                           medianprops={"color":"#194840","linewidth":1.5})
                ax.axvline(0, c="#A9B3B3", ls=":", lw=1)
                ax.set_yticks(range(len(selected)), [_short_cid(x) for x in selected] if i==0 else [""]*len(selected))
                ax.invert_yaxis()
                ax.set_xlabel(f"SABRE − SABO-COA ({label})")
            fig.suptitle(topology)
            art.save(fig,f"fig04_circuit_{tag}_{part+1}", "逐线路显示 10 个配对种子的差值。箱体为四分位距，线为中位数，须为最小值与最大值。","tables/exp2_structure_raw.csv")


def _ribbon(ax, groups, metric, method):
    q = groups.groupby("n_qubits")[metric].quantile([.25,.5,.75]).unstack()
    color = COLORS[method]
    marker = {"SABO-COA":"o", "A*":"s", "SABRE":"^"}[method]
    ax.fill_between(q.index, q[.25], q[.75], color=color, alpha=.14, linewidth=0)
    ax.plot(q.index, q[.5], label=method, color=color, marker=marker, lw=1.6)
    ax.set_xticks(q.index)
    ax.set_xlabel("Logical qubits")


def _log_labels(axis):
    # Render each numerical tick at the full 11 pt. MathText superscripts on a
    # log axis default to 70% of that size in the actual PDF font instructions.
    def label(value, _):
        if 0.001 <= value <= 1000:
            return f"{value:g}"
        mantissa, exponent = f"{value:.0e}".split("e")
        return f"{mantissa}e{int(exponent)}".replace("-", "−")
    axis.set_major_formatter(FuncFormatter(label))
    axis.set_minor_formatter(NullFormatter())


def scalability(art, data):
    keys = ["circuit_id","topology","n_qubits","topology_family","method"]
    means = data.groupby(keys)[["mapped_cx","mapped_depth","mapping_seconds"]].mean().reset_index()
    families = ["grid","heavy-hex"]
    fig, axes = plt.subplots(2,2,figsize=(8.4,6.8),layout="constrained")
    for col, family in enumerate(families):
        group = means[means.topology_family==family].set_index(["n_qubits","circuit_id"])
        focal = group[group.method=="SABO-COA"]
        for row,(metric,label) in enumerate([("mapped_cx","CX"),("mapped_depth","depth")]):
            ax = axes[row,col]
            ax.axhline(0,color="#AAB5B3",lw=1)
            for comp in ("A*","SABRE"):
                reference = group[group.method==comp][metric]
                benefit = 100 * (reference-focal[metric]) / reference
                _ribbon(ax,benefit.rename("benefit").reset_index(),"benefit",comp)
            ax.set_title(f"{family.capitalize()} · {label}", loc="left")
            if col==0:
                ax.set_ylabel(f"{label} reduction (%)")
    axes[0,0].legend(title="Comparator")
    art.save(fig,"fig05_scalability_structure","每个宽度包含 5 种双比特密度。先对每条线路的 10 个种子取均值，再计算相对基线的百分比降幅；曲线及阴影为五种密度间的中位数和四分位距。","tables/exp3_structure_raw.csv; exp3/manifest.json")
    fig, axes = plt.subplots(1,2,figsize=(8.8,3.6),layout="constrained")
    for ax,family in zip(axes,families):
        for method in METHODS["exp3"]:
            _ribbon(ax,means[(means.method==method)&(means.topology_family==family)],"mapping_seconds",method)
        ax.set_yscale("log")
        _log_labels(ax.yaxis)
        ax.set_title(family.capitalize(),loc="left")
    axes[0].set_ylabel("Mapping time (s, log scale)")
    axes[1].legend()
    art.save(fig,"fig06_scalability_time","独立显示映射方法的墙钟耗时。每点为五种密度的种子均值之中位数，阴影为其四分位距。","tables/exp3_timing_raw.csv; exp3/manifest.json")


def ablation(art, data):
    methods = ["Perm-only","Perm+Schedule","SABO-COA w/o key","Full SABO-COA"]
    labels = ["Perm\nonly", "Perm +\nschedule", "Without\nkey qubits", "Full"]
    fig, axes = plt.subplots(1,2,figsize=(9.4,4.2),layout="constrained")
    for ax,(metric,label,orig) in zip(axes,[("mapped_cx","CX","orig_cx"),("mapped_depth","Depth","orig_depth")]):
        values = data.assign(ratio=data[metric]/data[orig]).groupby(["circuit_id","method"]).ratio.mean().unstack()[methods]
        for _, row in values.iterrows():
            ax.plot(range(4),row,color="#B3BFBE",lw=.75,alpha=.70)
        ax.boxplot([values[m] for m in methods],positions=range(4),widths=.35,whis=(0,100),
                   patch_artist=True,boxprops={"facecolor":"#D6E8E2","alpha":.65},medianprops={"color":"#163E38"})
        for j,m in enumerate(methods):
            ax.scatter(np.full(len(values),j),values[m],c=COLORS[m],s=11,zorder=3)
        ax.set_xticks(range(4),labels)
        ax.set_ylabel(f"{label} / input {label.lower()}")
    art.save(fig,"fig07_ablation_circuit_pairs","每条灰线连接同一条 QAOA 线路的四种配置，每个点为 30 个种子的均值，以该线路的公共 IR 计数或深度归一化。箱体覆盖十条线路的四分位距，须为极值。","tables/exp4_structure_raw.csv; exp4/runs.jsonl")


def _circuit_panel(ax, operations, width, title):
    levels = [0]*width
    marks = []
    for op in operations:
        wires = tuple(op["qubits"])
        layer = 1+max(levels[q] for q in wires)
        for q in wires:
            levels[q] = layer
        marks.append((layer,wires))
    end = max(levels)
    for q in range(width):
        ax.hlines(q,0,end+1,color="#CDD4D6",lw=.65)
    for x,wires in marks:
        if len(wires)==1:
            ax.plot(x,wires[0],"s",color="#929DA5",ms=3.9)
        else:
            c,t = wires
            ax.plot([x,x],[c,t],c="#225F5C",lw=.85)
            ax.plot(x,c,"o",ms=3.8,color="#225F5C")
            ax.plot(x,t,"o",ms=5.8,mfc="white",mec="#225F5C")
            ax.plot(x,t,"+",ms=5.0,color="#225F5C",mew=.8)
    ax.set(xlim=(0,end+1),ylim=(width-.5,-.5),xlabel="ASAP layer",ylabel="Wire")
    ax.set_yticks(range(width))
    ax.set_title(f"{title}   ·   {len(operations)} gates, depth {end}",loc="left")


def representative(art, data):
    examples = data[data.figure_example.notna()]
    if len(examples)!=1:
        raise ValueError("expected one predeclared representative native trace")
    row = examples.iloc[0]
    trace = row.figure_example
    fig,axes=plt.subplots(2,1,figsize=(9.3,6.4),layout="constrained")
    _circuit_panel(axes[0],trace["original"],int(row.n_qubits),"a   Logical IR")
    _circuit_panel(axes[1],trace["mapped"],int(row.n_qubits),"b   Physical grid")
    initial=tuple(trace["initial_layout"])
    final=tuple(trace["final_layout"])
    art.save(fig,"fig08_representative_structure",
             f"8Q 网格、目标密度 0.50、种子 42。每行按独立 ASAP 层级标注。方块为单比特门，实心点和 ⊕ 分别为 CX 控制和目标。初始与最终逻辑→物理布局为 {initial} 和 {final}。","exp3/runs.jsonl (figure_example)")


def sensitivity(art, table):
    fig,axes=plt.subplots(2,2,figsize=(8.6,6.4),layout="constrained")
    for col,(axis,xcol,label) in enumerate([("switch","switch_after","SABO stagnation threshold"),
                                            ("restart","restart_after","COA restart threshold")]):
        group=table[table.axis.isin([axis,"shared_center"])]
        for i,(metric,ylabel) in enumerate([("mapped_cx","CX difference"),("mapped_depth","Depth difference")]):
            ax=axes[i,col]
            samples=group.pivot(index=xcol,columns="circuit_id",values=f"paired_delta_{metric}").sort_index()
            ax.axhline(0,color="#ABB6B6",lw=.9)
            for vals in samples.values.T:
                ax.plot(samples.index,vals,color="#A6B4B7",marker=".",lw=.85)
            ax.plot(samples.index,samples.median(axis=1),color="#176963",marker="o",lw=1.8)
            ax.set_xticks(samples.index)
            ax.set_xlabel(label)
            if col==0:
                ax.set_ylabel(ylabel)
    art.save(fig,"fig09_sensitivity","固定另一阈值时，相对共享中心点 (8,5) 的逐线路配对平均变化。灰线为各线路，绿线为线路中位数；中心点在两个面板共用相同的实测记录。","exp5/sensitivity_summary.csv")


def queko(art, data):
    methods=METHODS["exp2"]
    fig,axes=plt.subplots(1,2,figsize=(9.4,4.6),layout="constrained")
    for ax,(metric,label) in zip(axes,[("swap_gap","Additional SWAP gap"),("depth_gap","Depth gap (layers)")]):
        table=data.groupby(["circuit_id","method"])[metric].mean().unstack()[list(methods)]
        for i,m in enumerate(methods):
            ax.scatter(table[m],np.arange(len(table))+(i-1.5)*.14,marker=MARKERS[i],
                       color=COLORS[m],label=m,s=28)
        ax.axvline(0,color="#B6C1C2",lw=.7)
        ax.set_yticks(range(len(table)), [_short_cid(v) for v in table.index] if ax==axes[0] else [""]*len(table))
        ax.set_xlabel(label)
        ax.invert_yaxis()
    fig.legend(*axes[-1].get_legend_handles_labels(),loc="outside upper center",ncols=4)
    art.save(fig,"fig10_queko_gaps","六条 QUEKO 在其参考拓扑上映射，每个点是同一线路、同一方法十个种子的平均差距。SWAP 的参考值均为零；深度分别对照参考深度 5、15 或 45。","exp2/queko_gaps.csv")


def equivalence(art, all_data):
    fig,ax=plt.subplots(figsize=(7.6,3.8),layout="constrained")
    for i,suite in enumerate(("exp2","exp3","exp4")):
        d=all_data[suite]
        eligible=d.loc[d.tier2_applicable.astype(bool),"max_l2"].dropna().sort_values()
        if eligible.empty:
            continue
        xs=np.maximum(1e-18,eligible)
        ax.step(xs,np.arange(1,len(xs)+1)/len(xs),where="post",label=f"{suite.upper()} (n={len(xs)})",
                color=("#176963","#586E99","#A66038")[i],lw=1.5)
    ax.axvline(1e-12,color="black",ls=":",label="Acceptance threshold")
    ax.set(xscale="log",xlabel="Maximum statevector L2 error per mapping",ylabel="Empirical cumulative fraction",ylim=(0,1.03))
    _log_labels(ax.xaxis)
    ax.legend()
    art.save(fig,"fig11_equivalence","每次适用 Tier 2 的映射先取所有核验基态的最大误差，再绘制经验累积分布。小于 10⁻¹⁸ 的误差显示在 10⁻¹⁸；竖线为严格阈值 10⁻¹²。","exp2–exp4/runs.jsonl")
