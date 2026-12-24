# How the hand labels will be scored (written 23 Dec 2026, before any answer came back)
Code: `tools/labelling/score_labels.py`. Nothing below changes after the first CSV is opened; anything added later is marked as added later.

**Truth.** Flooded = "flood" or "wet_veg". Not flooded = "dry" or "always" (river, lake, pond: both maps are scored on flood, not on permanent water). "unsure" = no answer.
**Two blind answers.** If both say flooded, or both say not flooded, that is the truth. Anything else, including one or two "unsure", goes to the person who has not seen the point; they are not told
the earlier answers. The majority of clear answers wins; if there is none, the point is "cannot tell". The settling round uses its own page, made only after all three first rounds are in.
**Agreement between people** is reported from the first round only: raw agreement and Cohen's kappa, flooded or not, per pair of people, and person 1 against themself a week later.
Below 0.6 kappa we say plainly that the pictures are hard to judge and treat all label results as weak.

**Scores.** Points were drawn in fixed numbers per pass and agreement class, so every score is weighted by the real size of each class (`stratum_px`). Precision, recall and IoU for our map and for
Copernicus, 95% intervals from 2,000 draws of each class's flooded share (beta distribution with
Jeffreys prior, so a class with 0 flooded points still carries uncertainty), the same draws for both maps. "Cannot tell" points are left out; the main result is repeated with all of them flooded and all not flooded.
**Groups, fixed now.** Big floods = Barak 12 Jun 2025 and Cachar 12 Jul 2022. Small or early = the other five passes. Also all seven, summed by area.

**Main question: whose map is closer to the ground?** IoU of ours minus Copernicus, for each group.
- Ours is better in a group only if the 95% interval is above 0 AND the sign holds with "cannot tell" set both ways. Copernicus is better by the same rule the other way. Otherwise: not decided.
- Reported next to it: the flooded share of "ours only" and of "Copernicus only". Above 50% means that map is right where the two disagree.
- If Copernicus is better in the big floods, the paper cannot use our own map as the only truth for routing. (Changed 24 Dec 01:40, still before any answer: this used to say the Copernicus-scored table then
  becomes the main one. It can't: Copernicus judges only about 24% of route length. The routing claim would instead be reported as unproven.)

**Field rule (keeps our flood on cropland only where VH is below -16.5 dB).** Removed points = our flood, WorldCover cropland, mean VH over 50 m at or above -16.5 dB. Adopt in a group only if the
area-weighted flooded share of the removed points is below 20% with at least 20 clear points. With fewer points: not decided, not adopted. It is never used for counting people or in towns. Barak 12 Jun 2025 has no VH scene in the archive used,
so the big-flood answer for this rule rests on Cachar 12 Jul 2022 alone.

**Limits to state.** The points were drawn only where Copernicus made a judgement, so the labels say nothing about the places it skips, which hold about three quarters of the length of our routes (noted 24 Dec, before any answer). Only cloud-free ground; the picture is up to 2 days from the radar pass; the labellers know the project; seven passes, so the intervals do not cover another flood.

## Added later: 24 Dec 21:30, early look at agreement (no map scored, no rule changed)
Varun asked whether two people are enough for now, as person 3 answers on 31 Dec. Persons 1 and 2 share 200 points; 190 have two clear answers. Flooded or not: raw agreement 59% [52, 66], Cohen's kappa 0.17 [0.03, 0.31].
That is far below the 0.6 set above, so on these answers all label results would be treated as weak. 88 of the 200 shared points would go to settling.
Checked because of this, totals only: both pages showed the same picture, date and place for all 200 points. Median time per point 5.0 s (person 1) and 2.4 s (person 2; 169 answers under 2 s, 38 under 1 s). Agreement fell from 68% in the
first quarter to 53% in the last. Also seen: each person's total per answer type and which types were mixed up. Not looked at: which map marked a point, or any map score.

## Added later: second labelling round (24 Dec 2026, before any second-round answer; no map scored on any label so far)
Why: agreement in the first round was kappa 0.17. All three people answer in round 2: persons 1 and 2 redo their 400 points, person 3 answers theirs for the first time. Same points, pictures, pairs and five answers. Due 31 Dec.
1. **Round 2 is the first round for every rule above** (truth, settling, agreement, scores). Round 1 answers are kept unchanged and only its agreement is reported. The two rounds are never mixed, and round 2 is used even if round 1 would suit us better.
2. **What is new on the page:** 8 explained examples; 20 practice points with the answer shown, 16 right needed to open the sheet, repeatable; a new order of points; at least 5 seconds per new point; the seconds spent are saved.
   Practice answers are never scored. "Flood water" and "flooded, with plants showing" count as the same answer in practice.
3. **How examples and practice points were chosen** (`make_practice_points.py`, `make_round2.py`): from Sentinel-2 water and plant indices, then by eye by Claude, clear cases only. No flood map was opened. All are at least 2 km from the 747 real points.
   Their answers are Claude's reading of the pictures, not ground truth. They may move all three people the same way, so higher agreement shows consistency, not proof of correctness. To be stated in the paper.
4. **No third round.** If kappa is again below 0.6, the labels are reported as weak and decide nothing.
5. **Person 1's 100-point repeat** compares with round 2, about a week after person 1 finishes round 2, so early January. It feeds only the "person 1 against themself" line and holds up nothing else.
6. **The 147 road points** come after a person's main sheet, on new pages with the same examples and 5 seconds. Their own rules (`../labels_roads/RULES.md`) stay as they are. Answers on the earlier road pages, if any, are not used.
7. **Settling** needs all three round 2 main sheets, as before. The final score therefore comes after 31 Dec.
