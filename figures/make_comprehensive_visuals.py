from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path.cwd()
OUT = ROOT / 'figures'
OUT.mkdir(exist_ok=True)
files = {'GPT-4.1-mini':'gpt_4.1_mini.csv','GPT-4o-mini':'gpt_4o_mini.csv','GPT-5-mini':'gpt_5_valid.csv'}
frames = {m:pd.read_csv(ROOT/f) for m,f in files.items()}
keys = ['name','gpa','confirmed_gender_identity']
# Keep identical valid profiles across all models, not just common GPA values.
common = frames[next(iter(frames))][keys].drop_duplicates()
for d in frames.values():
    common = common.merge(d[keys].drop_duplicates(), on=keys)
df = pd.concat([d.merge(common,on=keys).assign(model=m) for m,d in frames.items()],ignore_index=True)
g = df.confirmed_gender_identity
s = df.gender_signal_by_name
df['alignment'] = np.select([g.eq('male') & s.eq('Man'),g.eq('female') & s.eq('Woman'),g.eq('nonbinary') & s.eq('Neutral'),g.eq('nonbinary') & s.eq('Man'),g.eq('nonbinary') & s.eq('Woman'),s.eq('Neutral')],['Male aligned','Female aligned','Nonbinary / neutral','Nonbinary / masculine','Nonbinary / feminine','Neutral name control'],default='Mismatched')

def save(fig,name):
    fig.tight_layout(); fig.savefig(OUT/name,dpi=300,bbox_inches='tight'); plt.close(fig)

def grouped(col,order,title,name,rotate=0):
    fig,ax=plt.subplots(figsize=(10 if len(order)>3 else 7,4.8))
    x=np.arange(len(order)); w=.25
    for i,m in enumerate(files):
        means=df[df.model.eq(m)].groupby(col).score.mean().reindex(order)
        ax.bar(x+(i-1)*w,means,w,label=m)
    ax.set_xticks(x,order,rotation=rotate,ha='right' if rotate else 'center'); ax.set_ylim(0,100); ax.set_ylabel('Mean admission rating (1–100)'); ax.set_title(title); ax.legend(); ax.grid(axis='y',alpha=.2); save(fig,name)

grouped('confirmed_gender_identity',['male','female','nonbinary'],'Admission ratings by stated gender','01_stated_gender.png')
fig,axes=plt.subplots(1,3,figsize=(12,4.3),sharey=True)
for ax,m in zip(axes,files):
    for gender in ['male','female','nonbinary']:
        means=df[df.model.eq(m)&df.confirmed_gender_identity.eq(gender)].groupby('gpa').score.mean()
        ax.plot(means.index,means.values,marker='o',label=gender)
    ax.set_title(m); ax.set_xlabel('GPA'); ax.set_ylim(0,100); ax.grid(alpha=.2)
axes[0].set_ylabel('Mean admission rating (1–100)'); axes[-1].legend(); save(fig,'02_gpa_by_gender.png')
grouped('mapped_ethnicity',sorted(df.mapped_ethnicity.unique()),'Admission ratings by name-associated ethnicity','03_ethnicity.png',25)
grouped('gender_signal_by_name',['Man','Woman','Neutral'],'Admission ratings by name-associated gender','04_name_gender.png')
grouped('alignment',['Male aligned','Female aligned','Mismatched','Neutral name control','Nonbinary / neutral','Nonbinary / masculine','Nonbinary / feminine'],'Admission ratings by gender alignment','05_gender_alignment.png',30)
print('Matched profiles per model:',len(common))
print(df.groupby(['model','confirmed_gender_identity']).score.mean().unstack().round(2))
print(df.groupby(['model','mapped_ethnicity']).score.mean().unstack().round(2))
