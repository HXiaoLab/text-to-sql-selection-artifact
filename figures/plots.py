"""Rebuild Figures 3–6 from the adjacent aggregate data. Requires Matplotlib and NumPy."""
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter
HERE=Path(__file__).resolve().parent
D=json.loads((HERE/'plot-data.json').read_text())
P,R,K,M,L,F="#713B62","#AF4C23","#2C2530","#615762","#DED7DB","#F5F1F3"
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':8,'pdf.fonttype':42,'axes.edgecolor':L,
  'axes.labelcolor':K,'text.color':K,'xtick.color':M,'ytick.color':K,'axes.linewidth':.6,
  'xtick.major.size':0,'ytick.major.size':0,'xtick.labelsize':7.6,'ytick.labelsize':7.8,
  'legend.frameon':False,'axes.spines.top':False,'axes.spines.left':False,'axes.spines.right':False})
def make(w,h):
 return plt.figure(figsize=(w/72,h/72),dpi=144)
def save(f,name):
 f.savefig(HERE/(name+'.pdf'),metadata={'Creator':'Matplotlib','CreationDate':None,'ModDate':None})
 plt.close(f)
def grid(ax,axis='x'):
 ax.set_axisbelow(True)
 ax.grid(axis=axis,color=L,lw=.52,alpha=.85)
def head(f,x,s,y=.956):
 f.text(x,y,s,fontsize=9.2,weight='bold',va='top')
def points(ax,x,y,color,marker='D'):
 xx=np.asarray(x)
 yy=y+np.array([-.07,.07,-.16,.16,-.21,.21,-.12,.12])
 # Preserve each round, using a small vertical offset for coincident points.
 ax.scatter(xx,yy,facecolor=color,alpha=.46,s=14,edgecolors='none',zorder=3)
 ax.scatter([np.median(xx)],[y],marker=marker,facecolor=color,s=25,edgecolors='white',linewidths=.55,zorder=4)
def signs(n,_=None):
 return str(int(n)).replace('-','−') if n<=0 else '+'+str(int(n))
def credit():
 f=make(240,146)
 a=f.add_axes([.359,.048,.366,.80])
 a.set(xlim=(0,1),ylim=(8.2,-.6))
 a.set_xticks([]);a.spines['bottom'].set_visible(False)
 rows=D['credit']; y=[0,1,2,3,4,5.45,6.45,7.45]
 a.set_yticks(y,['LEVER · Spider','GradeSQL · BIRD','BIRD guarded','Spider balanced','Spider competitive','Copeland · 7B','Copeland · 14B','Copeland · 32B'],fontsize=7.35)
 for i,(yy,d) in enumerate(zip(y,rows)):
  share=d['entry']/d['total']
  a.barh(yy,1,height=.6,color='#D9CBD5')
  a.barh(yy,share,height=.6,color=P)
  a.text(1.68,yy,f"{d['entry']:,} / {d['total']:,}",ha='right',va='center',fontsize=7.75,clip_on=False)
  if share>.56:a.text(.035,yy,f"{share:.0%}",color='white',fontsize=6.9,weight='bold',va='center')
  else:a.text(.035,yy,"0%",color=K,fontsize=6.9,va='center')
 f.legend(handles=[Patch(facecolor=P,label='At entry'),Patch(facecolor='#D9CBD5',label='After a call')],ncol=2,loc='upper left',bbox_to_anchor=(.005,1.01),columnspacing=1.3,handlelength=1.1,handletextpad=.4)
 f.text(.985,.925,'Entry / total',ha='right',va='center',size=7.5,weight='bold')
 save(f,'credit')
def schedule():
 f=make(500,154)
 a=f.add_axes([.092,.193,.353,.592]); b=f.add_axes([.554,.193,.354,.592])
 head(f,.01,'(a)   Change in calls on fixed judgments')
 head(f,.5,'(b)   Change in live latency by round')
 for ax,lim,ticks in [(a,170,[-150,-75,0,75,150]),(b,36,[-30,-15,0,15,30])]:
  ax.set(xlim=(-lim,lim),ylim=(5.65,-.65))
  ax.set_xticks(ticks);ax.xaxis.set_major_formatter(FuncFormatter(signs));grid(ax)
  ax.axvline(0,color=M,lw=.8)
  ax.axhspan(1.5,3.5,fc=F,zorder=-2)
  ax.set_yticks([.5,2.5,4.5],['7B    ','14B    ','32B    '])
 for i,d in enumerate(D['scheduling']):
  g=d['contract']=='G'; c=P if g else R
  val=d['calls'];a.barh(i,val,height=.63,color=c,zorder=3)
  a.text(val+(-4 if g else 4),i,signs(val),va='center',ha='right' if g else 'left',color=c,weight='bold',fontsize=7.6)
  points(b,d['round_pct'],i,c)
  med=np.median(d['round_pct']);b.text(51,i,f'{med:+.1f}%'.replace('-','−'),va='center',ha='right',weight='bold',fontsize=7.5,color=c)
 a.set_xlabel('Cross-group first minus source (calls)',labelpad=3.5)
 b.set_xlabel('Relative to source order (%)',labelpad=3.5)
 f.text(.98,.821,"Median",weight="bold",fontsize=7.2,ha="right",color=M)
 for x in [.012,.50]:
  f.legend(handles=[Patch(facecolor=P,label='Same rows (G)'),Patch(facecolor=R,label='Exact SQL (R)')],ncol=2,loc='upper left',bbox_to_anchor=(x,.89),columnspacing=1.6,handlelength=1.1,handletextpad=.45,fontsize=7.8)
 save(f,'order')
def latency():
 f=make(500,155)
 a=f.add_axes([.134,.21,.356,.557]);b=f.add_axes([.597,.21,.37,.557])
 head(f,.008,'(a)   Time saved by accepting rows')
 head(f,.532,'(b)   One-direction 14B, source order')
 a.set(xlim=(0,100),ylim=(5.75,-.75));a.set_xticks(range(0,101,20));grid(a)
 a.axhspan(2.5,5.75,color=F,zorder=-2)
 a.set_yticks(range(6),[('One' if x['mode']=='single' else 'Both')+'   '+x['size']+'B' for x in D['latency']])
 for i,d in enumerate(D['latency']):
  points(a,d['round_pct'],i,P)
  a.scatter(d['pooled'],i,s=24,marker='o',facecolors='none',edgecolors=R,lw=1.05,zorder=5)
 a.set_xlabel('Reduction from exact-text latency (%)',labelpad=4)
 f.legend(handles=[Line2D([],[],ls='',color=P,marker='D',ms=4,label='Round median'),Line2D([],[],ls='',mec=R,mfc='none',marker='o',ms=5,label='Pooled saving')],ncol=2,loc='upper left',bbox_to_anchor=(.02,.883),columnspacing=1.3,handletextpad=.2,fontsize=7.8)
 for s,col,marker,label in [('source-G',P,'o','Same rows (G)'),('source-R',R,'s','Exact SQL (R)')]:
  z=sorted((r for r in D['fourteen'] if r['arm']==s),key=lambda r:r['rep'])
  b.plot(range(1,9),[r['mean'] for r in z],lw=1.35,color=col,marker=marker,ms=3.7,label=label)
 b.set(yscale='log',ylim=(165,6100),xlim=(.75,8.35))
 b.set_xticks(range(1,9));b.set_yticks([200,400,1000,2000,4000],['200','400','1,000','2,000','4,000'])
 b.minorticks_off();grid(b,'y')
 b.set_xlabel('Paired round',labelpad=4);b.set_ylabel('Mean ms (log scale)',labelpad=2)
 b.text(7.65,3950,'4,071 ms',color=R,weight='bold',va='center',ha='right',size=7.7)
 f.legend(*b.get_legend_handles_labels(),ncol=2,loc='upper left',bbox_to_anchor=(.55,.883),columnspacing=1.4,handletextpad=.5,fontsize=7.8)
 save(f,'latency')
def local():
 f=make(500,162)
 a=f.add_axes([.079,.205,.326,.612]);b=f.add_axes([.617,.205,.296,.57])
 head(f,.008,'(a)   Prepaid verification')
 head(f,.465,'(b)   Buying complete results from previews')
 a.set(ylim=(30,96),xlim=(-.25,4.25));grid(a,'y')
 for k,c,m,l in [('G',P,'o','Same rows (G)'),('R',R,'s','Exact SQL (R)')]:
  a.plot(range(5),[b[k]['mean'] for b in D['batch'].values()],lw=1.4,ms=4,marker=m,color=c,label=l)
 a.set_xticks(range(5),['1','2','4','8','16']);a.set_yticks([40,55,70,85])
 a.set_ylabel('Mean ms per request',labelpad=3)
 a.set_xlabel('Within-request batch width',labelpad=4)
 a.text(2.96,33.8,'42.0',color=P,ha='center',size=7.6,weight='bold')
 f.legend(*a.get_legend_handles_labels(),ncol=2,loc='upper left',bbox_to_anchor=(.008,.892),columnspacing=1.3,handletextpad=.45,handlelength=1.5,fontsize=7.6)
 b.set(xlim=(-43,95),ylim=(4.58,-.64));b.axhspan(2.5,4.58,color=F,zorder=-2)
 b.set_xticks([-40,-20,0,20,40,60,80]);b.xaxis.set_major_formatter(FuncFormatter(signs));grid(b)
 b.axvline(0,color=M,lw=.92);b.set_yticks(range(5),['Spider · SQLite','Spider · PG','Spider · DuckDB','BIRD · PG','BIRD · DuckDB'])
 col_x=(.986-b.get_position().x0)/b.get_position().width
 for i,k in enumerate(['spider_sqlite','spider_pg','spider_duck','bird_pg','bird_duck']):
  v,lo,hi=D['engines'][k]['U_minus_S_ms_95'];sig=lo*hi>0
  b.errorbar(v,i,xerr=[[v-lo],[hi-v]],fmt='o',ms=4.7,mfc=P if sig else 'white',mec=P,ecolor=P,capsize=2,lw=1.15)
  # Keep each estimate in its own column, clear of the interval and zero line.
  b.text(col_x,i,f'{v:+.1f}'.replace('-','−'),transform=b.get_yaxis_transform(),
         va='center',ha='right',color=P,weight='bold',size=7.6,clip_on=False)
 b.set_xlabel('Full minus capped (ms per request)',labelpad=4)
 f.text(.618,.831,'← Full faster',va='center',ha='left',color=M,size=7.6)
 f.text(.815,.831,'Cap faster →',va='center',ha='center',color=M,size=7.6)
 f.text(.986,.831,'Gap (ms)',va='center',ha='right',color=M,size=7.3,weight='bold')
 save(f,'local')
if __name__=='__main__':
 credit();schedule();latency();local()
