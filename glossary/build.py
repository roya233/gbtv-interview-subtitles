"""Build a local, provenance-aware GBTV glossary. Python 3.10+, standard library."""
import argparse
import csv
import json
import re
import subprocess
import unicodedata
from collections import Counter, defaultdict
from itertools import chain
from pathlib import Path

HERE = Path(__file__).resolve().parent
JP = re.compile('[ぁ-ゖァ-ヺ一-鿿々]')
KANA = re.compile('[ぁ-ゖァ-ヺ]')
HAN = re.compile('[一-鿿]')
MARK = re.compile(r"""<span\s+class=['"]scene-font-(place|spword)['"]>([^<>]+)</span>""")
KANA_NAME = re.compile(r'[ァ-ヺー・＝=･\-]{3,20}')
# Only high-specificity, unambiguous candidates enter the portable hint list.
EXCLUDE = set("モンスター ヒーロー スタッフ エキストラ アナウンス ナレーション マスター チーム リーダー ドクター シスター ファン オイラ わたし キャプテン ドラゴン オヤジ ママ パパ ガール ボーイ ゾンビ オバサン コンビ アイツ シャドウ スライム モブ アイドル ミス キミ サンタ アニキ ディレクター メイド スペア うちゅう".split())
KEYWORDS=set("十天衆 天星器 一伐槍 二王弓 三寅斧 四天刃 五神杖 六崩拳 七星剣 八命切 九界琴 十狼雷 四大天司 星の民 星の島 空図の欠片 星の島イスタルシア 特異点 堕天司 天司長 天司 奥義ゲージ アビリティ 奥義 上限解放 フェイトエピソード 召喚石".split())
POLICY = {
    "ハーヴィン": ("哈文族","种族"), "エルーン": ("艾伦族","种族"), "ドラフ": ("多拉夫族","种族"),
    "アーカルムの転世": ("阿卡姆的转世","玩法"), "アーカルム召喚石": ("阿卡姆召唤石","玩法"),
    "アーカルムポイント": ("阿卡姆点数","玩法"), "アウギュステ列島": ("奥古斯提列岛","地点"),
    "アウギュステ大瀑布": ("奥古斯提大瀑布","地点"),
}
EPISODES = {"シェロカルテ": {"393": "谢落科特", "394": "谢落科特"},
            "陰の者会議":{"393":"阴角聚会"}, "背水":{"393":"背水"},
            "トナカイデス":{"394":"驯鹿Death"},"サラーサ":{"394":"莎拉萨"}}
LOCAL_ALIAS = {"ラガッツォ":"拉加佐"}
GROUPS = {j:group for group,names in [
    ("十天众","ウーノ ソーン サラーサ カトル フュンフ シス シエテ オクトー ニオ エッセル"),
    ("十贤者","アラナン カイム カッツェリーラ フラウ ガイゼンボーガ ハーゼリーラ ロベリア マリア・テレサ ニーア エスタリオラ")
] for j in names.split()}


def clean(s):
    return re.sub(r'\s+', ' ', s.replace('\ufeff', '').replace('<br>', '')).strip()


def key(s):
    return unicodedata.normalize('NFKC', s).casefold().strip()


def valid(j, z, lim=32):
    return (1 < len(j) <= lim and 0 < len(z) <= lim+8 and JP.search(j) and
            not KANA.search(z) and not re.search(r'[<>$%{}\\\[\]|=]|姬塔|�|^#', j) and
            not re.search(r'[<>$%{}\\\[\]|�]|^(?:待翻|未翻|暂无|待定|备注|翻译[:：])',z) and
            (HAN.search(z) or re.search('[a-zA-Z]',z)))


def store(folder, name, value, compact=False):
    (folder / name).write_text(json.dumps(value, ensure_ascii=False, indent=None if compact else 2,
        separators=(',', ':') if compact else None)+'\n', encoding='utf-8')


def build(repo, out, seed):
    root = repo / 'data'
    out.mkdir(parents=True, exist_ok=False)
    version = subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'], text=True).strip()
    stats, skips = Counter(), Counter()
    errors = []
    # (category, original, translation, scope) -> occurrences and sample citations
    evidence = {}
    namecount = Counter()
    namesources = defaultdict(set)
    english = defaultdict(set)
    prior = {}
    aux = []

    def read(path):
        path = Path(path)
        with (root/path).open(encoding='utf-8-sig',newline='', errors='replace') as f:
            rd = csv.reader(f)
            try:
                for n,r in enumerate(rd,1):
                    if r and any(x.strip() for x in r):
                        yield n, r
            except csv.Error as e:
                errors.append([path.as_posix(),rd.line_num,str(e)])

    def add(cat, j, z, ref, ctx='', en='', count=1):
        j,z=clean(j),clean(z)
        if not valid(j,z,54 if cat=='章节标题' else 32):
            skips[cat]+=1
            return
        k=(cat,j,z,ctx)
        a=evidence.setdefault(k,[0,[],set()])
        a[0]+=count
        if len(a[1])<3 and ref not in a[1]:
            a[1].append(ref)
        if en and len(en)<65 and '<' not in en and '$' not in en:
            a[2].add(clean(en))

    if seed:
        base=json.loads((seed/'gbf_terms.json').read_text(encoding='utf-8-sig'))
        old=json.loads((seed/'gbf_wiki_glossary.json').read_text(encoding='utf-8-sig'))['entries']
    else:
        old=json.loads((HERE/'seed.json').read_text(encoding='utf-8-sig'))
        base={x['japanese']:x['chinese'] for x in old}
    for x in old:
        j,z=x['japanese'],x['chinese']
        assert base[j]==z
        prior[j]=(z,x['category'],x['status'],x.get('source_url',''))
    assert set(prior)==set(base)
    for n,(z,c) in POLICY.items():
        prior.setdefault(n,(z,c,'项目补充' if c=='种族' else '按原用词整理',''))

    for n,r in read('npc-name-en.csv'):
        if n>1 and len(r)>=2 and r[1].strip() and len(r[0])<=48:
            english[clean(r[1])].add(clean(r[0]))
    for n,r in read('npc-name-jp.csv'):
        if n>1 and len(r)==2:
            j,z=map(clean,r)
            if not re.search('[?？]',j):
                add('人物称呼',j,z,f'npc-name-jp.csv:{n}')
    for n,r in read('job-skill.csv'):
        if n>1 and len(r)>=4 and r[0].isdigit():
            add('职业技能',r[1],r[3],f'job-skill.csv:{n}','ID '+r[0],r[2])
    for n,r in read('etc/island-info.csv'):
        if r[0]=='skydom':
            add('空域',r[1],r[2],f'etc/island-info.csv:{n}')
    for n,r in read('arcarum.csv'):
        if r[0].startswith('#'):
            section=r[0]
        elif n>1 and section in ('#名词','#怪物名') and len(r)==2:
            add('阿卡姆魔物' if section=='#怪物名' else '阿卡姆道具',*r,f'arcarum.csv:{n}')
    for p,cat,x,y in [('battle/boss-name.csv','首领',0,1),('etc/archive.csv','世界设定',0,1),
            ('etc/common-skill.csv','战斗术语',0,1),('battle/battle-note.csv','战斗术语',0,1),
            ('etc/lang-msg.csv','界面用语',1,3),('etc/common-html.csv','界面用语',1,2),
            ('phrase.csv','界面用语',0,1)]:
        for n,r in read(p):
            if n==1 or len(r)<=y:continue
            j,z=map(clean,(r[x],r[y]))
            if cat in ('界面用语','战斗术语','世界设定'):
                if (len(j)>16 or len(z)>20 or
                    re.search(r'[\n。，、!?！？…：:／/]|です|ます|ください|^(?:あと|こちら)|[のにはがをへとでやもく]$|(?:する|戻る|できる|ません)$',j)
                    or re.search(r'^[ぁ-ん]行$',j) or re.search(r'^[\d.]+$',z)):
                    continue
            add(cat,j,z,f'{p}:{n}',en=r[2] if p=='etc/lang-msg.csv' else '')

    for f in sorted((root/'skill').rglob('*.csv')):
        stats['角色技能文件']+=1
        rel=f.relative_to(root).as_posix()
        rows=list(read(rel))
        npc=next((r for n,r in rows if len(r)>=3 and r[0]=='npc'),None)
        if not npc:continue
        role=clean(npc[1])
        label=f.stem.removesuffix('-SSR')
        for n,r in rows:
            if len(r)<2:continue
            code,z=r[0].strip(),clean(r[1])
            if not z or code=='skill-lb' or z in ('LB技能','无','-') or '<' in z or len(z)>42 or KANA.search(z):
                continue
            kind=code.split('-')[0].rstrip('+')
            typ={'skill':'技能','special':'奥义','support':'被动'}.get(kind)
            if not typ:continue
            suffix=code.partition('-')[2].strip()
            ref=f'{rel}:{n}'
            if JP.search(suffix) and valid(suffix,z):
                add('角色'+typ,suffix,z,ref,label)
            else:
                aux.append({'cat':'中文技能索引','ja':'','zh':z,'ctx':label+' · '+typ+' · '+code,
                            'owner':role,'npc_id':npc[2],'refs':[ref]})

    for f in sorted((root/'scenario').rglob('*.csv')):
        stats['剧情文件扫描']+=1
        rel=f.relative_to(root).as_posix()
        it=read(rel)
        n,hd=next(it,(0,[]))
        if hd and 'chapter_name' in hd[0]:
            it=chain([(n,hd)],it)
        elif len(hd)!=4 or hd[2].strip() not in ('text','jp') or not hd[3].startswith('trans'):
            stats['非剧情对照表']+=1
            continue
        stats['剧情文件解析']+=1
        for n,r in it:
            if len(r)!=4:
                stats['非四列记录']+=1
                continue
            idx,name,t,z=r
            stats['剧情记录']+=1
            if name and len(name)<72 and '<' not in name and not re.search('[?？]',name):
                j=clean(name.split('/')[0])
                if JP.search(j) and '姬塔' not in j:
                    namecount[j]+=1
                    namesources[j].add(rel)
                    if name.count('/')==1:
                        _,zh=name.split('/')
                        if HAN.search(zh) or zh.strip() in ('Death','World','Tower'):
                            if j!=zh.strip():
                                add('剧情署名',j,zh,f'{rel}:{n}')
            if not z.strip() or not t.strip():continue
            if 'chapter_name' in idx:
                if clean(t) not in ('エンディング','オープニング','プロローグ','エピローグ') and not re.fullmatch(r'第[0-9０-９]+[話章]',clean(t)):
                    add('章节标题',t,z,f'{rel}:{n}',f.parent.name)
            if 'scene-font-place' not in t and 'scene-font-spword' not in t:continue
            left,right=MARK.findall(t),MARK.findall(z)
            if not left or [k for k,_ in left]!=[k for k,_ in right]:
                stats['标记不对应的行']+=1
                continue
            for (k,a),(_,b) in zip(left,right):
                a,b=[clean(s).strip('「」『』【】“”‘’') for s in (a,b)]
                if (len(a)<=20 and not re.search('[、。！？…「」『』，]|は傍に|取るか|[にをがは]$',a+b)
                    and not re.search('^(?:来到|进入|在|到达|好久|我们|那里|这里|这个|我|为了|作为)|的$',b)
                    and not re.search('[にをがは]$',a)):
                    add('剧情地点' if k=='place' else '剧情专名',a,b,f'{rel}:{n}')

    # Keep unrelated domains separate. A title or a skill is not a global name mapping.
    by=defaultdict(list)
    for (c,j,z,ctx),(num,refs,en) in evidence.items():
        if c in ('剧情地点','剧情专名') and num<2:
            skips['仅单次的剧情高亮对应']+=1
            continue
        group='人物称呼' if c=='剧情署名' else c
        by[(group,j,ctx)].append(dict(zh=z,source=c,count=num,refs=refs,en=sorted(en)))
    priority={'人物称呼':0,'剧情署名':1,'剧情地点':2,'剧情专名':3}
    used=set()
    results=[]
    for (cat,j,ctx),ev in sorted(by.items()):
        ev.sort(key=lambda x:(priority.get(x['source'],4),-x['count'],x['zh']))
        z=ev[0]['zh']
        variants=list(dict.fromkeys(x['zh'] for x in ev))
        if j in prior and cat not in ('章节标题','职业技能','角色技能','角色奥义','角色被动'):
            z=prior[j][0]
            used.add(j)
        aliases=[s for s in variants if s!=z]
        row=dict(ja=j,zh=z,cat=cat,ctx=ctx,variants=aliases,
                 en=sorted({w for x in ev for w in x['en']}),evidence=ev,
                 refs=list(dict.fromkeys(ref for x in ev for ref in x['refs']))[:6])
        if cat=='人物称呼':
            row['lines']=namecount[j]
            row['files']=len(namesources[j])
            row['en']=sorted({w for s in variants+[z] for w in english.get(s,[])})
            if ev[0]['source']=='剧情署名':row['cat']='剧情署名'
        results.append(row)
    for j,(z,typ,status,url) in prior.items():
        if j not in used:
            results.append(dict(ja=j,zh=z,cat=typ,ctx='',variants=[],en=[],refs=[],evidence=[]))
    alternatives=defaultdict(set)
    for row in results:
        if row['cat']!='章节标题':alternatives[row['ja']].update([row['zh']]+row['variants'])
    core=dict(base)
    for j,(z,typ) in POLICY.items():
        core.setdefault(j,z)
    for row in results:
        j,z,c=row['ja'],row['zh'],row['cat']
        if c=='人物称呼' and j in GROUPS:
            row['ctx']=GROUPS[j]
        if c=='人物称呼' and j in EPISODES:
            row['episode']=EPISODES[j]
        if j in LOCAL_ALIAS and c=='人物称呼':
            row['local_alias']=LOCAL_ALIAS[j]
        if j in prior and z==prior[j][0] and c not in ('章节标题','职业技能','角色技能','角色奥义','角色被动'):
            row['kind']=prior[j][1]
            row['status']=prior[j][2]
            row['url']=prior[j][3]
            row['tier']='原词库' if j in base else '项目补充'
            if j in EPISODES:row['episode']=EPISODES[j]
        elif c=='章节标题':
            row['tier']='章节'
        elif len(alternatives[j])>1:
            row['tier']='异译待核'
            row['other']=sorted(alternatives[j]-{z}-set(row['variants']))
        elif c=='人物称呼' and (KANA_NAME.fullmatch(j) or j in GROUPS) and 2<=len(z)<=12 and HAN.search(z) and j not in EXCLUDE and j not in LOCAL_ALIAS and row['files']>=2 and row['lines']>=6:
            row['tier']='人物候选'
            core[j]=z
        elif (c in ('剧情地点','剧情专名') and len(j)>=3 and row['evidence'][0]['count']>=3 and len(row['refs'])>=2 and j!=z and j not in EXCLUDE and j!='ビオン' and not re.search(r'^(?:お前|あなた)|[、。！？!?]',j)) or (j in KEYWORDS and c!='章节标题'):
            row['tier']='专名候选'
            core[j]=z
        else:
            row['tier']='按语境查'
    for j,periods in EPISODES.items():
        if not any(x['ja']==j and x.get('episode') for x in results):
            results.append(dict(ja=j,zh=next(iter(periods.values())),cat='单期术语',ctx='GBTV '+', '.join(periods),
                                episode=periods,variants=[],en=[],refs=[],tier='单期限定',evidence=[]))
    for item in aux:
        item['tier']='只查中文'
        item['variants']=[]
        item['en']=[]
    order=['原词库','项目补充','人物候选','专名候选','异译待核','单期限定','按语境查','章节','只查中文']
    results.extend(aux)
    results.sort(key=lambda r:(order.index(r['tier']),-r.get('lines',0),r['cat'],r['ja'],r['ctx']))
    # Make an offline reverse index: speaker aliases lead to their Chinese-only skill entries.
    roles=defaultdict(set)
    for row in results:
        if row['cat'] in ('人物称呼','剧情署名') or row.get('kind') in ('角色','剧情角色'):
            labels=[row['zh']]+row['variants']+([row['local_alias']] if row.get('local_alias') else [])
            for alias in labels:
                roles[alias].update([row['ja']]+labels+row['en'])
    for row in results:
        if row.get('owner'):row['also']=sorted(roles.get(row['owner'],[]))
    stats.update({'日中记录':sum(bool(x['ja']) for x in results),'不同日文词形':len({x['ja'] for x in results if x['ja']}),
        '原词库':len(base),'提示词典':len(core),'中文技能索引':len(aux),
        '异译词形':len({r['ja'] for r in results if r['variants'] or r.get('other')}),
        '有剧情出处的地点与专名':sum(x['cat'] in ('剧情专名','剧情地点') for x in results)})
    meta=dict(commit=version,source='https://github.com/BLHXFY-Group/BLHXFY',stats=stats,
              categories=Counter(r['cat'] for r in results),tiers=Counter(r['tier'] for r in results),
              errors=errors,filtered=skips,license='BLHXFY contributors · CC BY-NC-SA 4.0')
    assert all(core[j]==z for j,z in base.items())
    store(out,'glossary.json',dict(meta=meta,entries=results),True)
    store(out,'summary.json',meta)
    store(out,'gbf_terms_expanded.json',dict(sorted(core.items(),key=lambda p:(-len(p[0]),p[0]))))
    store(out,'episode_overrides.json',EPISODES)
    with (out/'异译核对.tsv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream,delimiter='\t')
        writer.writerow(['日文','显示译名','另见','用途','分类','语境','出处'])
        for r in results:
            alt=r['variants']+r.get('other',[])+[v for v in dict.fromkeys(r.get('episode',{}).values()) if v!=r['zh']]
            if r.get('local_alias'):alt.append(r['local_alias'])
            if alt:writer.writerow([r['ja'],r['zh'],' / '.join(alt),r['tier'],r['cat'],r['ctx'],' | '.join(r['refs'])])
    template=(HERE/'browser.template').read_text(encoding='utf8')
    packed=json.dumps(dict(meta=meta,entries=results),ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    (out/'术语检索.html').write_text(template.replace('/*DATA*/',packed),encoding='utf8')
    print(json.dumps(meta,ensure_ascii=False,indent=1))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('repo',type=Path,help='BLHXFY checkout')
    p.add_argument('--out',type=Path,required=True,help='新建输出目录，避免覆盖已校对的词库')
    p.add_argument('--seed',type=Path,help='另指定包含两份原词典的目录，默认使用随附的精简快照')
    a=p.parse_args()
    build(a.repo,a.out,a.seed)
