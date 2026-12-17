"""从本期日文稿提取 GBTV 翻译提示。只输出命中的词，不修改字幕或工具配置。"""
import argparse
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

HOME=Path(__file__).resolve().parent/'成品'


def norm(s):
    return unicodedata.normalize('NFKC',s).lower().strip()


def matches(text,episode=None):
    terms=json.loads((HOME/'gbf_terms_expanded.json').read_text(encoding='utf8'))
    limits=json.loads((HOME/'episode_overrides.json').read_text(encoding='utf8'))
    for j,local in limits.items():
        if str(episode) in local:
            terms[j]=local[str(episode)]
    table={norm(j):j for j in terms}
    keys=sorted(table,key=len,reverse=True)
    pattern=re.compile('|'.join(map(re.escape,keys)))
    kana=re.compile('[ァ-ヺー]')
    counts=Counter()
    for line in text.splitlines():
        line=norm(line)
        for m in pattern.finditer(line):
            k=m[0]
            if kana.match(k[0]) and m.start() and kana.match(line[m.start()-1]):continue
            if kana.match(k[-1]) and kana.match(line[m.end():m.end()+1]):continue
            counts[table[k]]+=1
    return {j:terms[j] for j in counts},counts


def read_source(source):
    text=source.read_text(encoding='utf-8-sig')
    if source.suffix.lower()=='.json':
        return '\n'.join(r.get('ja') or r.get('japanese','') for r in json.loads(text))
    return text


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('--episode',help='期号，默认不应用单期译法')
    p.add_argument('-o','--output',type=Path,help='写入新 JSON 文件，已有文件不覆盖')
    a=p.parse_args()
    terms,counts=matches(read_source(a.source),a.episode)
    if a.output:
        with a.output.open('x',encoding='utf8') as f:
            json.dump(terms,f,ensure_ascii=False,indent=2)
    for j,n in counts.most_common():
        print(f'{n:4}  {j} → {terms[j]}')
    print(f'命中 {len(terms)} 个词形。仅供翻译参考，未改动原字幕。')


if __name__=='__main__':
    main()
