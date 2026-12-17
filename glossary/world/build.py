"""Rebuild the GBF topical glossary. Standard library only. Never writes to BLHXFY."""
import argparse
import csv
import html
import json
import re
import subprocess
import unicodedata
from collections import Counter, defaultdict
from itertools import chain
from pathlib import Path

HERE = Path(__file__).resolve().parent
UPSTREAM = "https://github.com/BLHXFY-Group/BLHXFY"
LICENSE = "https://creativecommons.org/licenses/by-nc-sa/4.0/"


def read(path):
    return path.read_text(encoding="utf-8-sig")


def load(path):
    return json.loads(read(path))


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8", newline="\n")


def table(path):
    with path.open(encoding="utf-8-sig", newline="", errors="strict" if path.suffix==".tsv" else "replace") as src:
        yield from csv.reader(src, delimiter="\t" if path.suffix==".tsv" else ",")


def parts(s):
    return [x.strip() for x in s.split("、") if x.strip()]


def unique(words):
    return list(dict.fromkeys(words))


def tsv(path, columns, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            clean = [re.sub(r"[\t\r\n]", " ", str(x)) for x in row]
            writer.writerow(["'"+x if x.lstrip().startswith(("=", "+", "-", "@")) else x for x in clean])


def norm(text):
    return unicodedata.normalize("NFKC", text).replace("·", "・").replace(" ", "").lower()


def catalog(prior, sources):
    old = load(prior/"glossary.json")
    core = load(prior/"gbf_terms_expanded.json")
    ep = load(prior/"episode_overrides.json")
    byname = defaultdict(list)
    for x in old["entries"]:
        if x["ja"] and x["cat"] not in ("章节标题","职业技能","角色奥义","角色技能","角色被动"):
            byname[x["ja"]].append(x)
    entries = {}
    for line, row in enumerate(table(HERE/"catalog.tsv"), 1):
        if line == 1:
            continue
        cat, group, j, override, mode, ja_alias, zh_alias, note, docs = row+[""]*(9-len(row))
        if not j or j in entries or mode not in ("语境","提示"):
            raise ValueError(f"第 {line} 行编号、日文或模式错误 {j}")
        choices = byname[j]
        original = core.get(j)
        values = unique([x["zh"] for x in choices])
        z = override or original or (values[0] if len(values)==1 else None)
        if not z or (original and z != original):
            raise ValueError(f"{line} {j} 缺少唯一译名或与原有提示冲突")
        for key in parts(docs):
            if key not in sources:
                raise KeyError(key)
        refs, variants, urls = [], [], []
        for x in choices:
            variants.extend([x["zh"], *x.get("variants", []), *x.get("other", [])])
            if x.get("url"):
                urls.append(x["url"])
            for ev in x.get("evidence", []):
                for ref in ev["refs"][:2]:
                    rec = dict(kind=ev["source"], ref=ref, translation=ev["zh"])
                    if rec not in refs:
                        refs.append(rec)
        # Episode-specific preferences are separate from both headwords and synonyms.
        entries[j] = dict(ja=j, zh=z, category=cat, topics=group.split("｜"), mode=mode,
            aliases=parts(ja_alias), nicknames=parts(zh_alias), note=note, sources=parts(docs),
            variants=unique(w for w in variants if w and w != z and w not in parts(zh_alias)),
            old_hint=bool(original), old_url=unique(urls), episode=ep.get(j, {}),
            source_line=line, references=refs[:10], related=[])
    return entries, core, ep, old["meta"]["commit"]


def relationships(entries):
    links = []
    for group, actor, other, element, card in [row+[""]*(5-len(row)) for row in list(table(HERE/"links.tsv"))[1:]]:
        if group not in entries[actor]["topics"]:
            raise ValueError(actor)
        assoc = dict(group=group, actor=actor, actor_zh=entries[actor]["zh"], related=other,
                     related_zh=entries[other]["zh"] if other else "", label=element, card=card)
        links.append(assoc)
        if other:
            entries[other]["related"].append(actor)
            entries[actor]["related"].append(other)
    if len({x["actor"] for x in links}) != 38:
        raise ValueError("检查专题人物关联")
    return links


def clean(text):
    return norm(re.sub(r"<[^<>]*>|\\n|\s", "", html.unescape(text)))


def enrich(entries, root):
    stats = Counter()
    table_by_key = {norm(j):r for j,r in entries.items()}
    pattern = re.compile("|".join(re.escape(k) for k in sorted(table_by_key,key=len,reverse=True)
                                  if len(k) >= 2))
    zh = {j: norm(r["zh"]) for j,r in entries.items()}
    # Only compare Japanese and Chinese cells on the same row. Never export any dialogue.
    counts = Counter()
    seen = defaultdict(set)
    examples = defaultdict(list)
    for p in sorted((root/"scenario").rglob("*.csv")):
        it = table(p)
        first = next(it, [])
        start = 2
        if first and "chapter_name" in first[0]:
            it, start = chain([first],it), 1
        elif len(first)!=4 or first[2].strip() not in ("text","jp") or not first[3].startswith("trans"):
            continue
        stats["scene_files"] += 1
        name = p.relative_to(root).as_posix()
        for n, row in enumerate(it, start):
            if len(row)!=4 or "chapter_name" in row[0] or not row[2].strip() or not row[3].strip():
                continue
            if "�" in row[2] or "�" in row[3]:
                stats["skipped_encoding"] += 1
                continue
            stats["paired_lines"] += 1
            left = clean(row[2])
            if not (keys := set(pattern.findall(left))):
                continue
            right = clean(row[3])
            for key in keys:
                j = table_by_key[key]["ja"]
                if zh[j] not in right:
                    continue
                counts[j]+=1
                if name not in seen[j] and len(examples[j])<3:
                    examples[j].append(f"{name}:{n}")
                seen[j].add(name)
    for j,r in entries.items():
        r["cooccurrence"] = dict(rows=counts[j], files=len(seen[j]), refs=examples[j])
        r["other_refs"] = []
    # Secondary mentions are stored apart from exact glossary mappings.
    for rel,jp,cn in [("etc/common-html.csv",1,2),("etc/lang-msg.csv",1,3),("phrase.csv",0,1),
                      ("etc/buff.csv",0,1),("etc/debuff.csv",0,1),("etc/common-skill.csv",0,1),
                      ("etc/archive.csv",0,1),("battle/battle-note.csv",0,1),
                      ("etc/login-bonus.csv",0,1),("arcarum.csv",0,1)]:
        for n,row in enumerate(table(root/rel),1):
            if len(row)<=max(jp,cn) or n==1:
                continue
            orig,trans=clean(row[jp]),clean(row[cn])
            for k in set(pattern.findall(orig)):
                r=table_by_key[k]
                if zh[r["ja"]] in trans and len(r["other_refs"])<3 and orig!=k:
                    r["other_refs"].append(f"{rel}:{n}")
    for file in ("arcarum.csv","etc/archive.csv","battle/boss-name.csv","npc-name-jp.csv","phrase.csv"):
        for n,x in enumerate(table(root/file),1):
            if len(x)>=2 and (r:=table_by_key.get(norm(x[0]))) and norm(x[1])==norm(r["zh"]):
                if not any(k["ref"]==f"{file}:{n}" for k in r["references"]):
                    r["references"].append(dict(ref=f"{file}:{n}",kind="对照表",translation=x[1]))
    return stats


def classify(r):
    if r["old_hint"]:
        return "沿用旧提示"
    if any(x["translation"]==r["zh"] for x in r["references"]):
        return "汉化对照"
    if r["cooccurrence"]["rows"]:
        return "剧情同句"
    if r["other_refs"]:
        return "界面同句"
    if r["sources"]:
        return "资料辅助"
    return "编辑建议"


def build(a):
    sources = load(HERE/"sources.json")
    entries, core, ep, commit = catalog(a.prior, sources)
    version = subprocess.check_output(["git","-C",str(a.repo),"rev-parse","HEAD"], text=True).strip()
    if version!=commit:
        raise ValueError("BLHXFY 版本与原词库不一致，请先用同一版本重建原词库")
    if subprocess.check_output(["git","-C",str(a.repo),"status","--porcelain","--","data"]):
        raise ValueError("源库 data 下有本地改动，不能将其标为提交版本")
    links = relationships(entries)
    stats = enrich(entries, a.repo/"data")
    for r in entries.values():
        r["basis"]=classify(r)
        # Uncorroborated editorial terms stay out of automatic suggestions.
        if r["basis"]=="编辑建议":
            r["mode"]="语境"
    users = list(entries.values())
    hints = {r["ja"]:r["zh"] for r in users if r["mode"]=="提示"}
    merged = {**core, **hints}
    assert all(merged[k]==v for k,v in core.items())
    stats.update(headwords=len(users), hint_count=len(hints), contextual=len(users)-len(hints),
        original_hints=len(core), new_hints=len(merged)-len(core), merged_hints=len(merged),
        new_to_hints=len(set(entries)-set(core)), with_alternates=sum(bool(x["variants"]) for x in users),
        with_local_refs=sum(bool(x["references"] or x["cooccurrence"]["rows"] or x["other_refs"]) for x in users))
    parent = load(a.prior/"glossary.json")["entries"]
    old_names={r["ja"] for r in parent if r["ja"]}
    stats["new_headwords"]=len(set(entries)-old_names)
    for r in users:
        r["new_headword"]=r["ja"] not in old_names
    stats["shared_context"]=sum(x["mode"]=="语境" and x["old_hint"] for x in users)
    meta = dict(title="GBF 世界观与游戏专名",source=UPSTREAM,commit=commit,license=LICENSE,
                stats=dict(stats),categories=dict(Counter(x["category"] for x in users)),
                basis=dict(Counter(x["basis"] for x in users)))
    doc=dict(meta=meta, sources=sources, relationships=links, entries=users)
    out=a.out
    out.mkdir(parents=True,exist_ok=False)
    write(out/"gbf_world.json", doc)
    write(out/"new_hints.json",{k:v for k,v in hints.items() if k not in core})
    write(out/"summary.json", meta)
    for name,items in [("world_hints",hints),("gbtv_merged",merged)]:
        write(out/(name+".json"), dict(sorted(items.items(),key=lambda x:(-len(x[0]),x[0]))))
    write(out/"episode_overrides.json",ep)
    tsv(out/"专题对照.tsv",["专题","人物日文","人物中文","关联日文","关联中文","属性或生肖或武器类型","牌面"],
        [x.values() for x in links])
    tsv(out/"专名与异译.tsv", ["日文","中文建议","分类","专题","模式","主要依据","日文别名","中文别称","来源异译",
        "本期约定","用法","关联词","汉化出处","剧情同句例","参考资料"],
        ([r["ja"],r["zh"],r["category"]," / ".join(r["topics"]),r["mode"],r["basis"],
        " / ".join(r["aliases"])," / ".join(r["nicknames"])," / ".join(r["variants"]),
        " / ".join(k+" "+v for k,v in r["episode"].items()),r["note"]," / ".join(r["related"]),
        " | ".join([x["ref"] for x in r["references"]]+r["other_refs"])," | ".join(r["cooccurrence"]["refs"]),
        " | ".join(sources[k][1] for k in r["sources"])] for r in users))
    payload=json.dumps(doc,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
    if not a.data_only:
        page=read(HERE/"browser.template").replace("/*DATA*/",payload)
        (out/"世界观与专名检索.html").write_text(page,encoding="utf-8",newline="\n")
    print(json.dumps(meta,ensure_ascii=False,indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("repo", type=Path,help="BLHXFY 本地仓库")
    parser.add_argument("--prior",type=Path,required=True,help="BLHXFY 扩展版成品目录")
    parser.add_argument("--out",type=Path,required=True,help="指定不存在的新目录")
    parser.add_argument("--data-only",action="store_true",help="跳过网页")
    build(parser.parse_args())
