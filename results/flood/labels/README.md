# Hand-labelled accuracy points (plan L3.2)
600 points on the 7 passes with a clear Sentinel-2 scene within 2 days; per pass 30 ours only, 18 GFM only,
18 both, 19-20 neither. **Labellers must not open `points_key.csv`**: it says which map marked each point.
`stratum_px` = pixels in that stratum, for area-weighted accuracy.
Pages: `labelling/flood_labelling_person{1,2,3}.html` (18 MB each, not in git), rebuilt by `tools/labelling/make_points.py`, `make_pictures.py` and
`make_page.py`. Persons 1/2/3 label 400 each, every point gets two blind labels; the third person settles
disagreements; person 1 repeats 100 points a week later. Returned files: `flood_labels_person*.csv`, put here.
Labels: flood, wet_veg (flooded, plants showing), always (river, lake, pond), dry, unsure.
Limits: points come only from cloud-free ground; the optical picture is up to 2 days from the radar pass.
v2 (21 Dec, same points and ids): pictures at native Sentinel-2 pixels over 1 km / 3 km, plus Esri World Imagery
photos loaded online (not from the flood date; only to show what the place normally is).
