"""Reproduce five existing plots from archived rows, changing only presentation."""
import ast,json,re
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter,NullFormatter
import numpy as np,pandas as pd
import argparse
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('evidence_root', type=Path)
parser.add_argument('figure_dir', type=Path)
args=parser.parse_args()
E=args.evidence_root; OUT=args.figure_dir
OUT.mkdir(parents=True, exist_ok=True)
# Only execute the plotting-function definitions and their literal settings, not the experimental pipeline.
a=ast.parse((E/'scripts/make_figures_and_tables.py').read_text()); names={'_short_cid','_ribbon','_log_labels','scalability','ablation','queko','equivalence','sensitivity'}
for n in a.body:
 if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in {'COLORS','MARKERS'} for t in n.targets): exec(compile(ast.Module(body=[n],type_ignores=[]),'<figure settings>','exec'))
 if isinstance(n,ast.FunctionDef) and n.name in names: exec(compile(ast.Module(body=[n],type_ignores=[]),'<archived plot function>','exec'))
METHODS={'exp2':('SABO-COA','Ref-Greedy','A*','SABRE'),'exp3':('SABO-COA','A*','SABRE')}
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':14,'axes.titlesize':15,'axes.labelsize':14,'legend.fontsize':14,'xtick.labelsize':14,'ytick.labelsize':14,'axes.spines.top':False,'axes.spines.right':False,'legend.frameon':False,'pdf.fonttype':42,'savefig.facecolor':'white'})
class Save:
 def save(self,fig,name,*args):
  if name=='fig05_scalability_structure': plt.close(fig); return
  # More room for QUEKO circuit names and legends, and for multi-panel labels.
  if name=='fig10_queko_gaps': fig.set_size_inches(9.4,5.1)
  if name=='fig07_ablation_circuit_pairs':
   fig.set_size_inches(9.4,4.15)
   for ax in fig.axes: ax.set_xticks(range(4), ['Perm','Perm +\nsched.','No key','Full'])
  if name=='fig06_scalability_time':
   fig.set_size_inches(8.8,3.75)
   ax=fig.axes[1]; handles,labels=ax.get_legend_handles_labels(); ax.get_legend().remove(); fig.legend(handles,labels,loc='outside upper center',ncols=3)
  if name=='fig09_sensitivity': fig.set_size_inches(8.6,5.1)
  if name=='fig11_equivalence': fig.set_size_inches(7.6,3.9)
  fig.savefig(OUT/(name+'.pdf'),bbox_inches='tight',pad_inches=.08)
  plt.close(fig)
D={s:pd.read_json(E/f'results/phase2/{s}/runs.jsonl',lines=True) for s in ('exp2','exp3','exp4')}
art=Save(); queko(art,pd.read_csv(E/'results/phase2/exp2/queko_gaps.csv')); scalability(art,D['exp3']); ablation(art,D['exp4']); equivalence(art,D); sensitivity(art,pd.read_csv(E/'results/phase2/exp5/sensitivity_summary.csv'))
print('Five existing figure PDFs regenerated from preserved records; no mapper or experiment executed.')
