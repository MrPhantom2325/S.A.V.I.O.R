"""Build the labelling pages, one file per person (under 20 MB each), from make_points.py output. Nothing in the page says which map marked a point.

Three people; point i goes to people (1,2), (2,3) or (1,3), so each labels 400 of 600 and every point gets two
independent labels. Person 1 also gets a 100-point repeat round. Labels stay in the browser and leave as a CSV.

Usage: python make_page.py (needs make_points.py, then make_pictures.py) --dir datasets_used/03_flood_maps/labelling --out-dir labelling
"""
import argparse
import base64
import csv
import io
import json
import os
import random
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Flood labelling sheet</title>
<style>
:root{color-scheme:light;--ink:#17252b;--mute:#55676e;--line:#d3dcdf;--bg:#f5f8f8;--acc:#0b6572}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main{max-width:1500px;margin:0 auto;padding:20px 16px 48px}h1{font-size:24px;margin:0 0 8px}h2{font-size:17px;margin:22px 0 6px}
button{font:inherit;border:1px solid var(--line);background:#fff;color:var(--ink);border-radius:8px;padding:11px 14px;cursor:pointer;text-align:left}
button:hover{border-color:var(--acc)}button:focus-visible{outline:3px solid #0b657255;outline-offset:1px}
button.on{background:var(--acc);border-color:var(--acc);color:#fff}button.main{background:var(--acc);color:#fff;border-color:var(--acc)}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}.mute{color:var(--mute);font-size:14px}
.work{display:grid;grid-template-columns:minmax(0,1fr) 290px;gap:20px;margin-top:12px}
.pics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px 8px}.pics figure{margin:0}
.pics canvas,.pics .hr{width:100%;display:block;border-radius:4px;background:#ccd;cursor:zoom-in}
.hr{position:relative;aspect-ratio:1;overflow:hidden}.hr img{width:100%;height:100%;display:block}
.hr svg{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
dialog{border:0;padding:0;background:#111;max-width:none;max-height:none}dialog::backdrop{background:#000b}
dialog>*{width:min(92vw,92vh)!important;height:min(92vw,92vh)!important;display:block;cursor:zoom-out}
#start{max-width:900px}.pics figcaption{font-size:13px;color:var(--mute);margin-top:3px}
.grp{grid-column:1/-1;font-weight:600;font-size:15px}
.ans{display:grid;gap:8px;align-content:start}.ans small{display:block;opacity:.8}
.bar{height:6px;background:var(--line);border-radius:3px;overflow:hidden;margin:8px 0}.bar i{display:block;height:100%;background:var(--acc)}
table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid var(--line);padding:7px 10px 7px 0;text-align:left;vertical-align:top}
input{font:inherit;padding:9px;border:1px solid var(--line);border-radius:8px}[hidden]{display:none!important}
@media(max-width:800px){.work{grid-template-columns:1fr}}
</style></head><body><main>
<section id="start">
<h1>Flood labelling sheet</h1>
<p>For each point, look at the satellite pictures and say what is at the <b>exact centre of the yellow cross</b> on the flood date. You get 400 points. You can stop at any time and carry on later in the same browser.</p>
<h2>What the colours mean</h2>
<table><tr><th>Picture</th><th>Water</th><th>Not water</th></tr>
<tr><td>Infrared (best for water)</td><td>dark blue to black; muddy water is brighter blue or teal</td><td>green = plants and trees, orange or pink = bare dry soil, dark brown-green = wet soil</td></tr>
<tr><td>Normal colour</td><td>brown, grey or dark, and smooth</td><td>green fields, pale soil, roofs, roads</td></tr></table>
<p class="mute">White or pale fluffy patches are clouds, and the soft black patches near them are cloud shadows, not water. The normal colour picture can look odd, so trust the infrared one more. Click any picture to enlarge it.</p>
<p class="mute">The flood-date pictures come from a satellite with 10 m pixels, so they stay a little soft. The sharp photos (Esri World Imagery) show what the place normally is, such as a field, pond or house. Never use them to decide if it was flooded.</p>
<h2>Which answer to pick</h2>
<table id="help"></table>
<h2>Three rules</h2>
<p>Judge only the centre of the cross, not the area around it. Do it alone and don't compare answers with the others until everyone has finished. If you really can't decide after about 20 seconds, pick "Can't tell".</p>
<h2>Start</h2>
<div class="row"><label>Your name <input id="name" autocomplete="off"></label></div>
<p class="mute">This file is for person __ME__ only. The other two people have their own files.</p>
<div class="row" id="who"></div>
<p class="mute" id="msg" role="alert"></p>
</section>
<section id="work" hidden>
<div class="row"><b id="pos"></b><span class="mute" id="pid"></span><span style="flex:1"></span>
<button id="next">Next unanswered</button><button id="csv" class="main">Download my answers</button><button id="home">Instructions</button></div>
<div class="bar"><i id="fill"></i></div>
<div class="work"><div class="pics" id="pics"></div>
<div><div class="ans" id="ans"></div>
<p class="row"><button id="back">Back</button><button id="fwd">Forward</button></p>
<p class="mute">Keys: 1 to 5 to answer, left and right arrows to move.</p>
<p><a id="map" target="_blank" rel="noopener">Open this spot in Google Maps satellite</a><br><span class="mute">Not from the flood date.</span><br><span class="mute">Sharp photos: Esri, Maxar, Earthstar Geographics, and the GIS User Community. Flood-date pictures: Copernicus Sentinel-2.</span></p></div></div>
</section>
<dialog id="big"></dialog>
<script>
const PTS=__PTS__,REPEAT=__REPEAT__,ME=__ME__;
const OPT=[["flood","Flood water","Open water here on the flood date, but land in the dry season"],
["wet_veg","Flooded, with plants showing","Water with rice, grass or bushes standing in it"],
["always","River, lake or pond","Water in the dry season too"],
["dry","Not water","Dry or damp land, plants, trees, roofs, roads"],
["unsure","Can't tell","Cloud, shadow, or really unclear"]];
const $=i=>document.getElementById(i),T=420,G=4;let who=0,list=[],pos=0,L={};
const key=()=>"floodlabels_v1_"+who;
$("help").innerHTML=OPT.map((o,i)=>`<tr><td><b>${i+1}. ${o[1]}</b></td><td>${o[2]}</td></tr>`).join("");
$("ans").innerHTML=OPT.map((o,i)=>`<button data-v="${o[0]}"><b>${i+1}. ${o[1]}</b><small>${o[2]}</small></button>`).join("");
$("who").innerHTML=`<button class="main" data-w="${ME}">Start as person ${ME}</button>`+(ME!=1?"":`<button data-w="4">Person 1: repeat round (100 points, one week later)</button>`);
try{$("name").value=localStorage.floodlabels_name||""}catch(e){}
document.querySelectorAll("[data-w]").forEach(b=>b.onclick=()=>{
 if(!$("name").value.trim()){$("msg").textContent="Type your name first.";$("name").focus();return}
 who=+b.dataset.w;list=who==4?REPEAT.map(i=>PTS.find(p=>p.id==i)):PTS.filter(p=>p.w.includes(who));
 try{localStorage.floodlabels_name=$("name").value.trim();L=JSON.parse(localStorage[key()]||"{}");$("msg").textContent=""}
 catch(e){L={};alert("This browser can't save your progress. Use Chrome or Edge, or download your answers before closing.")}
 $("start").hidden=true;$("work").hidden=false;pos=Math.max(0,list.findIndex(p=>!L[p.id]));show()});
document.querySelectorAll("[data-v]").forEach(b=>b.onclick=()=>pick(b.dataset.v));
function pick(v){L[list[pos].id]={v,t:new Date().toISOString()};try{localStorage[key()]=JSON.stringify(L)}catch(e){}
 if(pos<list.length-1)pos++;show();if(done()==list.length&&!pick.told){pick.told=1;alert("All done. Press \"Download my answers\" and send the file to Varun.")}}
const done=()=>list.filter(p=>L[p.id]).length;
const CAP=[["Normal colour, 1 km",0,0],["Infrared, 1 km",1,0],["Infrared, wider view (3 km). The box is the 1 km area",2,0],["Normal colour, 1 km",0,1],["Infrared, 1 km",1,1],["Infrared, wider view (3 km)",2,1]];
const X='<svg viewBox="0 0 100 100" aria-hidden="true"><path d="M50 40v7M50 53v7M40 50h7M53 50h7" stroke="#000" stroke-width="1.4"/><path d="M50 40v7M50 53v7M40 50h7M53 50h7" stroke="#ffe600" stroke-width=".7"/></svg>';
function hires(p,h,n){const y=+p.y,x=+p.x,a=h/110900,b=h/(111320*Math.cos(y*Math.PI/180));
 return `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export?bbox=${x-b},${y-a},${x+b},${y+a}&bboxSR=4326&imageSR=3857&size=${n},${n}&format=jpg&f=image`}
const zoom=e=>{const d=$("big"),n=e.cloneNode(true);if(e.tagName=="CANVAS")n.getContext("2d").drawImage(e,0,0);d.replaceChildren(n);d.showModal()};
function show(){const p=list[pos],n=done();$("pos").textContent=`Point ${pos+1} of ${list.length}`;$("pid").textContent=`${p.id}, ${n} answered`;
 $("fill").style.width=100*n/list.length+"%";
 $("pics").innerHTML=`<div class="grp">On the flood date (${p.d})</div>`+CAP.map((c,i)=>(i==3?'<div class="grp">Same place in the dry season</div>':"")+`<figure><canvas width="${T}" height="${T}" role="img" aria-label="${c[0]}"></canvas><figcaption>${c[0]}</figcaption></figure>`).join("")+
 `<div class="grp">Sharp photo of the same place on a normal day (not the flood date, needs internet)</div>`+[["1 km",505,800],["400 m",200,560]].map(h=>`<figure><div class="hr"><img alt="High-resolution photo, ${h[0]}" src="${hires(p,h[1],h[2])}" onerror="this.parentNode.nextElementSibling.textContent='Could not load. You can still answer from the pictures above.'">${X}</div><figcaption>Sharp photo, ${h[0]}</figcaption></figure>`).join("");
 document.querySelectorAll("#pics canvas,#pics .hr").forEach(e=>e.onclick=()=>zoom(e));
 const im=new Image(),cs=[...document.querySelectorAll("#pics canvas")];
 im.onload=()=>cs.forEach((c,i)=>c.getContext("2d").drawImage(im,CAP[i][1]*(T+G),CAP[i][2]*(T+G),T,T,0,0,T,T));im.src="data:image/avif;base64,"+p.i;
 document.querySelectorAll("[data-v]").forEach(b=>b.classList.toggle("on",!!L[p.id]&&L[p.id].v==b.dataset.v));
 const nx=list[pos+1];if(nx)[[505,800],[200,560]].forEach(h=>{new Image().src=hires(nx,h[0],h[1])});
 $("map").href=`https://www.google.com/maps/@?api=1&map_action=map&center=${p.y},${p.x}&zoom=17&basemap=satellite`}
const go=k=>{pos=Math.min(list.length-1,Math.max(0,pos+k));show()};
$("big").onclick=()=>$("big").close();$("back").onclick=()=>go(-1);$("fwd").onclick=()=>go(1);$("home").onclick=()=>{$("work").hidden=true;$("start").hidden=false};
$("next").onclick=()=>{const i=list.findIndex(p=>!L[p.id]);if(i>=0){pos=i;show()}};
$("csv").onclick=()=>{const nm=$("name").value.trim(),q=s=>'"'+String(s).replace(/"/g,'""')+'"';
 const t="id,person,name,label,time\n"+list.filter(p=>L[p.id]).map(p=>[p.id,who==4?"1_repeat":who,q(nm),L[p.id].v,L[p.id].t].join(",")).join("\n")+"\n";
 const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([t],{type:"text/csv"}));a.download=`flood_labels_person${who==4?"1_repeat":who}.csv`;a.click()};
document.addEventListener("keydown",e=>{if($("work").hidden||$("big").open||e.repeat||e.metaKey||e.ctrlKey||e.altKey)return;if(e.key>="1"&&e.key<="5")pick(OPT[e.key-1][0]);else if(e.key=="ArrowLeft")go(-1);else if(e.key=="ArrowRight")go(1)});
</script></main></body></html>
"""


def small(f):
    b = io.BytesIO()
    Image.open(f).save(b, "AVIF", quality=27, speed=8, max_threads=1)
    return base64.b64encode(b.getvalue()).decode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--settle", help="settle.json from score_labels.py: one page per person with only the points they must settle (person number + 10)")
    ap.add_argument("--roads", action="store_true", help="the extra points on roads (make_road_points.py): persons 21-23, settling round 31-33")
    a = ap.parse_args(); base = 20 if a.roads else 0
    todo = json.load(open(a.settle)) if a.settle else None
    pts = []
    for i, r in enumerate(csv.DictReader(open(a.dir + "/points_key.csv"))):
        if todo is not None and r["id"] not in todo:
            continue
        f = f"{a.dir}/img2/{r['id']}.webp"
        if not os.path.exists(f):
            print("no picture, left out:", r["id"])
            continue
        pts.append({"id": r["id"], "d": r["s2_date"], "x": r["lon"], "y": r["lat"], "w": [base + n for n in ([1, 2], [2, 3], [1, 3])[i % 3]] if todo is None else [base + 10 + todo[r["id"]]],
                    "i": f})
    with ThreadPoolExecutor(6) as ex:
        for p, b in zip(pts, ex.map(small, [p["i"] for p in pts])):
            p["i"] = b
    mine = [i for i, p in enumerate(pts) if 1 in p["w"]]
    rep = [pts[i]["id"] for i in random.Random(0).sample(mine, min(100, len(mine)))]
    for me in [base + n for n in ((1, 2, 3) if todo is None else (11, 12, 13))]:
        part = [p for p in pts if me in p["w"]]
        html = (HTML.replace("__PTS__", json.dumps(part, separators=(",", ":"))).replace("__ME__", str(me))
                .replace("__REPEAT__", json.dumps(rep if me == 1 else [])))
        if me != 1 and me not in (2, 3):   # extra rounds: the real number of points, and the road note
            html = html.replace("You get 400 points.", f"You get {len(part)} points." + (" These points are on roads. Pick a water answer only if water covers the spot under the cross." if a.roads else ""))
        out = f"{a.out_dir}/flood_labelling_{'roads_' if a.roads else ''}person{me}.html"
        open(out, "w").write(html)
        print(out, len(part), "points,", round(len(html) / 2**20, 1), "MiB")


if __name__ == "__main__":
    main()
