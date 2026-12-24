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
