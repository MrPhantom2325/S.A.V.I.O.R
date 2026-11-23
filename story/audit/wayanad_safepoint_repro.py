# Read-only. Run from Clustering/:  .venv/bin/python ../story/audit/wayanad_safepoint_repro.py
# Read-only: recompute Wayanad safe point with and without the runout guard (mirrors landslides.ingest)
import sys, os, math, gzip, json, numpy as np
sys.path.insert(0, '.')
import roads, sar_scenes, landslides as L
import rasterio.transform
key='ls_wayanad_in_2024'
meta=json.load(gzip.open(f'scenes/{key}.json.gz','rt'))['meta']
bbox=tuple(meta['bbox']); places=[tuple(p) for p in meta['places']]
# make sure no network fetch / no writes: every DEM tile must already be cached
w,s,e,n=bbox
for z in (12,11,10,9):
    x0,y0=sar_scenes._tile(n,w,z); x1,y1=sar_scenes._tile(s,e,z)
    if (x1-x0+1)*(y1-y0+1)<=16: break
missing=[(z,x,y) for x in range(x0,x1+1) for y in range(y0,y1+1) if not os.path.exists(os.path.join(sar_scenes.DEM_DIR,f'dem_{z}_{x}_{y}.tif'))]
print('DEM tiles missing:', missing)
if missing: sys.exit(1)
roads.FETCH_BBOX[key]=(bbox[1],bbox[0],bbox[3],bbox[2])
g=roads.get_graph(key); haz=L.hazard_for(key, places); marks=haz['marks']
lat_c=(bbox[1]+bbox[3])/2; mx=L._M_PER_DEG*math.cos(math.radians(lat_c))
dx,dy=L.DEBRIS_STEP_M/mx, L.DEBRIS_STEP_M/L._M_PER_DEG
shape=(max(1,int((bbox[3]-bbox[1])/dy)), max(1,int((bbox[2]-bbox[0])/dx)))
tr=rasterio.transform.from_origin(bbox[0],bbox[3],dx,dy)
dem=sar_scenes._dem_on_grid(bbox,shape,tr)
demand=marks.loc[marks.exposed if marks.exposed.any() else marks.index,['lon','lat']].to_numpy()
allowed=L._not_in_runout(g,dem,tr,bbox)
print('nodes on runout path:', int((~allowed).sum()), 'of', g.n_nodes)
for label, al in (('WITHOUT guard', None), ('WITH guard', allowed)):
    sp=sar_scenes._safe_points(g,haz['debris_ll'],demand,dem,tr,places,bbox,buffer_m=L.SAFE_CLEAR_M,terrain='flat',max_slope=L.SAFE_MAX_SLOPE,allowed=al)
    print(label, sp)
print('stored in scene:', meta['safe_points'])
print('n_strict',haz['n_polygons'],'n_relaxed',haz['n_polygons_relaxed'],'roads_cut',haz['n_roads_cut'],'blocked_edges',haz['n_blocked_edges'],'slide_km2',haz['slide_km2'])
