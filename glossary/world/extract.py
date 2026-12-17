"""Extract non-destructive GBTV glossary suggestions from UTF-8 LRC, SRT, TXT or cues.json."""
import argparse
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

HERE=Path(__file__).resolve().parent/"成品"


def normalize(s):
    return unicodedata.normalize("NFKC",s).replace("·","・").lower().strip()


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def lines(path):
    if path.suffix.lower()==".json":
        for n,row in enumerate(load(path),1):
            yield row.get("id",n), row.get("start"), row.get("ja") or row.get("japanese","")
        return
    srt = path.suffix.lower()==".srt"
    start = None
    for n,s in enumerate(path.read_text(encoding="utf-8-sig").splitlines(),1):
        if srt:
            if not s.strip():
                start=None
                continue
            if "-->" in s:
                start=s.split("-->")[0].strip()
                continue
            if start is None and s.strip().isdigit():
                continue
        lyric=re.match(r"^\s*\[(\d+:\d+(?:\.\d+)?)\]",s)
        if lyric:
            start=lyric[1]
            s=s[lyric.end():]
        yield n,start,s


def compile_index(folder=HERE, merged=False):
    doc=load(folder/"gbf_world.json")
    entries={x["ja"]:x for x in doc["entries"]}
    if merged:
        for j,z in load(folder/"gbtv_merged.json").items():
            entries.setdefault(j,dict(ja=j,zh=z,aliases=[],category="旧提示",mode="提示"))
    lookup={normalize(j):(r,False) for j,r in entries.items()}
    for r in entries.values():
        for alt in r["aliases"]:
            lookup.setdefault(normalize(alt),(r,True))
    regex=re.compile("|".join(map(re.escape,sorted(lookup,key=len,reverse=True))))
    return regex, lookup, load(folder/"episode_overrides.json")


def valid_boundary(s,match):
    word=match[0]
    left=s[match.start()-1] if match.start() else ""
    right=s[match.end():match.end()+1]
    def contiguous(a,b):
        return any(re.fullmatch(rx,a) and re.fullmatch(rx,b)
                   for rx in ("[ァ-ヺー]","[a-z0-9]") )
    if contiguous(left,word[0]) or contiguous(word[-1],right):
        return False
    if len(word)==1 and re.search("[一-鿿]",left+right):
        return False
    return True


def extract(records,episode="",index=None):
    rx,lookup,ep=index or compile_index()
    hints, review, seen = {}, [], Counter()
    for lineno,start,raw in records:
        text=normalize(raw)
        for m in rx.finditer(text):
            if not valid_boundary(text,m):
                continue
            r,alias=lookup[m[0]]
            j=r["ja"]
            z=ep.get(j,{}).get(str(episode),r["zh"])
            # Aliases may be nicknames, ASR errors or sound-alikes. Only suggest canonical text.
            use=r["mode"]=="提示" and not alias
            if use:
                hints[j]=z
            seen[j]+=1
            review.append(dict(line=lineno,start=start,word=m[0],ja=j,zh=z,
                kind="提示" if use else ("别名待核" if alias else "语境待核"),
                sentence=raw,note=r.get("note",""),variants=r.get("variants",[])))
    return dict(episode=str(episode),hints=hints,counts=dict(seen),matches=review)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("--episode",default="",help="期号，仅对有单期约定的词生效")
    p.add_argument("--merged",action="store_true",help="也匹配旧提示词库，重名词按本专题的分级处理")
    p.add_argument("--folder",type=Path,default=HERE)
    p.add_argument("-o","--out",type=Path,required=True,help="新建输出目录")
    a=p.parse_args()
    result=extract(lines(a.source),a.episode,compile_index(a.folder,a.merged))
    a.out.mkdir(parents=True,exist_ok=False)
    for name,item in [("terms",result["hints"]),("review",result)]:
        (a.out/(name+".json")).write_text(json.dumps(item,ensure_ascii=False,indent=2),encoding="utf-8")
    print("命中",len(result["counts"]),"个词，进入初译提示",len(result["hints"]),"个。详见 review.json。")


if __name__=="__main__":
    main()
