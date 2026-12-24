"""Second labelling round: one file per person with examples, practice and the sheet. Rules: results/flood/labels/SCORING_RULES.md (second round).
Usage: make_round2.py --out-dir labelling
"""
import argparse
import csv
import json
import random
from concurrent.futures import ThreadPoolExecutor

from make_page import HTML, small

B = "datasets_used/03_flood_maps/"
EX = [("C027", "flood", "Fields in the dry season, smooth dark blue on the flood date. Same place, now under water."),
      ("C016", "flood", "Pale pink sand in the dry season, now covered by the river. Muddy water looks teal, not black."),
      ("C069", "always", "Dark blue on both dates. This is a lake, so it is not flood."),
      ("C002", "always", "The colour changed from dark blue to teal, but the cross is on the river on both dates. Not flood."),
      ("C053", "wet_veg", "Dry fields before. Now a very dark green, right next to open water. Plants are standing in water."),
      ("C058", "dry", "Bright green or yellow-green with no dark blue. Green fields in the rainy season are normal, not flood."),
      ("C057", "unsure", "A trap. The dark patch is the shadow of the white cloud beside it, not water. If the cross is in a cloud shadow, pick Can't tell."),
      ("C036", "unsure", "Cloud covers the cross on the flood date.")]
PR = [("C013", "flood", "Fields in the dry season, open dark blue water now."), ("C060", "flood", "Farm plots before, dark blue water around the raised roads now."), ("C068", "flood", "Orange-brown fields before, dark blue now."),
      ("C019", "flood", "Pink sand before, river water now."), ("C085", "flood", "The cross was on a sandbank. The river now covers it."),
      ("C028", "always", "The same pond is there on both dates."), ("C082", "always", "Fish ponds with straight edges, full on both dates."), ("C014", "always", "The cross is on water in the dry season too, even though the land around it is newly flooded."),
      ("C048", "always", "In the main river on both dates."), ("C052", "always", "Look closely at the dry picture: the cross is already on the lake there."),
      ("C031", "wet_veg", "Dry fields before. Now very dark green beside black open water."), ("C005", "wet_veg", "Brown fields before. Now dark green, running into dark blue water."), ("C088", "wet_veg", "Pale dry ground before. Now almost black with a green tint."),
      ("C054", "dry", "There is flooding nearby, but the cross is on the bright green trees and houses."), ("C049", "dry", "Bright green and orange-brown fields, no dark blue."), ("C083", "dry", "Water is close by on the left, but the cross is on houses and trees."),
      ("C062", "dry", "Crops and bare soil. The dark ponds are below the cross, not under it."), ("C029", "dry", "On the edge of a plant-covered island. The water is to the left of the cross."),
      ("C001", "unsure", "Cloud covers the cross."), ("C072", "unsure", "The cross is in shadow between clouds.")]
CHANGES = [
    ("</style>", ".exs{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px}.exs figure{margin:0;background:#fff;border:1px solid var(--line);border-radius:8px;padding:10px}.exs .two{display:grid;grid-template-columns:1fr 1fr;gap:4px}.exs canvas{width:100%;display:block}"
     "#ans button:disabled{opacity:.45;cursor:default}#fb{background:#fff;border:2px solid var(--acc);border-radius:8px;padding:10px 12px;margin:0 0 10px}</style>"),
    ("<title>Flood labelling sheet</title>", "<title>Flood labelling, second round</title>"), ("<h1>Flood labelling sheet</h1>", "<h1>__TITLE__</h1>"),
    ("You get 400 points. You can stop", "You get __N__ points.__NOTE__ You can stop"),
    ("<h2>Three rules</h2>", "<h2>How to decide, in three looks</h2><ol><li><b>Infrared picture, flood date.</b> Is the cross on dark blue, teal, black or very dark green? If it is bright green, yellow-green, orange or pink, it is not water.</li>"
     "<li><b>Infrared picture, dry season.</b> If there was water under the cross then too, it is a river, lake or pond. If it was land, it is flood.</li>"
     "<li><b>Wider view.</b> Is there a white cloud close by? A dark patch near it is probably its shadow. If the cross is in cloud or shadow, pick Can't tell.</li></ol>"
     "<h2>Examples</h2><p class=\"mute\">Both pictures are infrared, 1 km wide. Left is the flood date, right is the dry season.</p><div class=\"exs\" id=\"exs\"></div><h2>Three rules</h2>"),
    ("If you really can't decide after about 20 seconds", "Take about 10 seconds for each point. The answers open after 5 seconds. If you really can't decide after about 20 seconds"),
    ("Person 1: repeat round (100 points, one week later)", "Person 1: repeat round (100 points, a week after you finish)"),
    ("const PTS=__PTS__", "const EX=__EX__,PR=__PR__,ROADS=__ROADS__,PTS=__PTS__"), ('"floodlabels_v1_"', '"floodlabels_v2_"'),
    ('<button class="main" data-w="${ME}">Start as person ${ME}</button>', '${ROADS?"":`<button class="main" data-w="0">1. Practice (20 points)</button>`}<button ${ROADS?\'class="main" \':""}data-w="${ME}">${ROADS?"":"2. "}Start as person ${ME}</button>'),
    (" who=+b.dataset.w;list=who==4?", " const w=+b.dataset.w;if(!ROADS&&w&&!passed()){$(\"msg\").textContent=\"Please do the practice first. You need 16 of 20 right to open the sheet.\";return}\n who=w;if(!who){list=PR;L={};right=0;$(\"start\").hidden=true;$(\"work\").hidden=false;pos=0;show();return}\n list=who==4?"),
    ("function pick(v){L[list[pos].id]={v,t:new Date().toISOString()};", """let right=0,shown=0,timer=0;const passed=()=>{try{return +(localStorage.floodlabels_v2_practice||0)>=16}catch(e){return true}};
const same=(a,b)=>a==b||[a,b].every(x=>x=="flood"||x=="wet_veg"),name=v=>OPT.find(o=>o[0]==v)[1];
function lock(){clearTimeout(timer);const b=document.querySelectorAll("#ans button"),open=()=>b.forEach(e=>e.disabled=false);if(L[list[pos].id]){open();return}b.forEach(e=>e.disabled=true);timer=setTimeout(open,5000)}
function practise(v){const p=list[pos],ok=same(v,p.a);L[p.id]={v};right+=ok;document.querySelectorAll("#ans button").forEach(e=>e.disabled=true);
 const last=pos==list.length-1,f=$("fb");f.hidden=false;f.innerHTML=`<b>${ok?"Right":"Not quite"}: ${name(p.a)}</b><br>${p.t}<br>`+(last?`<b>You got ${right} of ${list.length} right. ${right>=16?"The sheet is now open.":"You need 16. Read the examples again, then repeat the practice."}</b><br>`:"")+`<button class="main" id="on">${last?"Back to the start page":"Next point"}</button>`;
 if(last&&right>=16)try{localStorage.floodlabels_v2_practice=right}catch(e){}
 $("on").onclick=()=>{f.hidden=true;if(last){$("work").hidden=true;$("start").hidden=false;scrollTo(0,0)}else{pos++;show()}};$("on").focus()}
EX.forEach(e=>{const f=document.createElement("figure");f.innerHTML=`<div class="two"><canvas width="420" height="420" role="img" aria-label="Flood date"></canvas><canvas width="420" height="420" role="img" aria-label="Dry season"></canvas></div><b>${name(e.a)}</b><br>${e.t}`;$("exs").append(f);
 const m=new Image(),c=f.querySelectorAll("canvas");m.onload=()=>{c[0].getContext("2d").drawImage(m,424,0,420,420,0,0,420,420);c[1].getContext("2d").drawImage(m,424,424,420,420,0,0,420,420)};m.src="data:image/avif;base64,"+e.i});
function pick(v){const was=L[list[pos].id];if(!was&&Date.now()-shown<5000)return;if(!who){if(!was)practise(v);return}
 L[list[pos].id]={v,t:new Date().toISOString(),s:was?was.s:Math.round((Date.now()-shown)/1000)};"""),
    ('<div><div class="ans" id="ans"></div>', '<div><div id="fb" hidden role="status"></div><div class="ans" id="ans"></div>'),
    ("function show(){const p=list[pos],n=done();", "function show(){const p=list[pos],n=done();shown=Date.now();lock();$(\"csv\").hidden=$(\"next\").hidden=$(\"back\").hidden=$(\"fwd\").hidden=!who;$(\"fb\").hidden=true;"),
    ("const go=k=>{", "const go=k=>{if(!who)return;"),
    ('"id,person,name,label,time\\n"', '"id,person,name,label,time,seconds\\n"'), ("L[p.id].v,L[p.id].t].join", 'L[p.id].v,L[p.id].t,L[p.id].s??""].join'),
    ("`flood_labels_person${", "`flood_labels_round2_person${"),
]
ap = argparse.ArgumentParser(); ap.add_argument("--out-dir", required=True); a = ap.parse_args()
for old, new in CHANGES:
    if HTML.count(old) != 1:
        raise SystemExit(f"found {HTML.count(old)} times: {old[:60]}")
    HTML = HTML.replace(old, new)


def load(d, key=None):
    rows = list(csv.DictReader(open(f"{d}/points_key.csv")))
    with ThreadPoolExecutor(6) as ex:
        pic = dict(zip([r["id"] for r in rows if key is None or r["id"] in key], ex.map(small, [f"{d}/img2/{r['id']}.webp" for r in rows if key is None or r["id"] in key])))
    return [dict(id=r["id"], d=r["s2_date"], x=r["lon"], y=r["lat"], i=pic[r["id"]]) for r in rows if r["id"] in pic]


P = {p["id"]: p for p in load(B + "labelling_practice", {i for i, *_ in EX + PR})}
ex = [dict(P[i], a=v, t=t) for i, v, t in EX]; pr = [dict(P[i], a=v, t=t) for i, v, t in PR]; random.Random(7).shuffle(pr); pr = [p | dict(id=f"Practice {n + 1}") for n, p in enumerate(pr)]
J = lambda x: json.dumps(x, separators=(",", ":")).replace("</", "<\\/")  # noqa: E731
for roads, d in ((0, B + "labelling"), (1, B + "labelling_roads")):
    pts = [p | dict(w=[20 * roads + n for n in ((1, 2), (2, 3), (1, 3))[i % 3]]) for i, p in enumerate(load(d))]; mine = [p["id"] for p in pts if 1 in p["w"]]; rep = random.Random(0).sample(mine, min(100, len(mine)))
    for n in (1, 2, 3):
        me = 20 * roads + n; part = [p for p in pts if me in p["w"]]; random.Random(100 + me).shuffle(part)
        h = HTML
        for k, v in (("__TITLE__", "Flood labelling: extra points on roads" if roads else "Flood labelling: second round"), ("__N__", str(len(part))), ("__NOTE__", " These points are on roads. Pick a water answer only if water covers the spot under the cross. Do this sheet after your main sheet." if roads else ""),
                     ("__ME__", str(me)), ("__REPEAT__", J(rep if me == 1 else [])), ("__EX__", J(ex)), ("__PR__", J([] if roads else pr)), ("__ROADS__", str(roads)), ("__PTS__", J(part))):
            h = h.replace(k, v)
        out = f"{a.out_dir}/round2_{'roads_' if roads else ''}person{n}.html"; open(out, "w").write(h); print(out, len(part), "points", round(len(h) / 2**20, 1), "MiB")
